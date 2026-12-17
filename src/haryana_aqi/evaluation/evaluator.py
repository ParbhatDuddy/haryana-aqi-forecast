"""Phase 5 evaluation engine: CPCB AQI accuracy, seasonal/episode failure, and ablations."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import lightgbm as lgb  # type: ignore[import-untyped]
import numpy as np
from numpy.typing import NDArray

from haryana_aqi.config import CpcbBreakpoint
from haryana_aqi.evaluation.aqi import compute_aqi_category_metrics
from haryana_aqi.models.metrics import compute_quantile_metrics, enforce_non_crossing
from haryana_aqi.models.splits import FINAL_HOLDOUT_SPLIT, PurgedSplit, apply_purged_split
from haryana_aqi.models.trainer import (
    BASE_CALENDAR_FEATURES,
    DEFAULT_LGBM_PARAMS,
    EXPERIMENT_CONFIGS,
    FIRMS_FEATURES,
    PM25_LAG_FEATURES_ALL,
    PM25_ROLLING_FEATURES,
    LoadedDataset,
    build_feature_matrix,
    load_feature_parquet,
    train_predict_quantiles,
)

_lgb: Any = lgb

NO_NEIGHBORS_FEATURES: tuple[str, ...] = (
    *BASE_CALENDAR_FEATURES,
    *PM25_LAG_FEATURES_ALL,
    *PM25_ROLLING_FEATURES,
    *FIRMS_FEATURES,
)


def _predict_saved_quantiles(
    *,
    model_dir: Path,
    model_prefix: str,
    x_eval: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], int]:
    """Load saved q10/q50/q90 LightGBM boosters and predict on x_eval."""
    raw_preds: dict[str, NDArray[np.float64]] = {}
    for qtag in ("q10", "q50", "q90"):
        booster = _lgb.Booster(model_file=str(model_dir / f"{model_prefix}_{qtag}.txt"))
        raw_preds[qtag] = np.asarray(booster.predict(x_eval), dtype=np.float64)
    return enforce_non_crossing(raw_preds["q10"], raw_preds["q50"], raw_preds["q90"])


def _compute_seasonal_breakdown(
    *,
    y_eval: NDArray[np.float64],
    q10: NDArray[np.float64],
    q50: NDArray[np.float64],
    q90: NDArray[np.float64],
    lag0_eval: NDArray[np.float64],
    seasons_eval: NDArray[np.str_],
    breakpoints: Sequence[CpcbBreakpoint],
) -> dict[str, Any]:
    """Compute quantile and CPCB AQI metrics grouped by target_season_ist."""
    out: dict[str, Any] = {}
    for sea in sorted(str(s) for s in np.unique(seasons_eval)):
        m = seasons_eval == sea
        qm = compute_quantile_metrics(y_eval[m], q10[m], q50[m], q90[m]).to_dict()
        am = compute_aqi_category_metrics(y_eval[m], q50[m], breakpoints).to_dict()
        pers_m = m & np.isfinite(lag0_eval)
        p_mae = (
            float(np.mean(np.abs(y_eval[pers_m] - lag0_eval[pers_m]))) if np.any(pers_m) else 0.0
        )
        qm["persistence_mae"] = round(p_mae, 4)
        qm["skill_vs_persistence"] = round(1.0 - qm["mae"] / p_mae, 4) if p_mae > 0 else None
        out[sea] = {"quantile_metrics": qm, "aqi_metrics": am}
    return out


def _compute_episode_failures(
    *,
    target_ts_us: NDArray[np.int64],
    locs: NDArray[np.int64],
    horizons: NDArray[np.int64],
    y_eval: NDArray[np.float64],
    q10: NDArray[np.float64],
    q50: NDArray[np.float64],
    q90: NDArray[np.float64],
    lag0: NDArray[np.float64],
    focus_horizon: int = 24,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Identify worst-MAE daily episodes at `focus_horizon` and extract peak window."""
    hm = horizons == focus_horizon
    if not np.any(hm):
        hm = horizons == int(np.min(horizons))
        focus_horizon = int(np.min(horizons))

    t_us = target_ts_us[hm]
    l_arr = locs[hm]
    y_arr = y_eval[hm]
    p10_arr = q10[hm]
    p50_arr = q50[hm]
    p90_arr = q90[hm]
    lg0_arr = lag0[hm]

    ist_offset = timedelta(hours=5, minutes=30)
    buckets: dict[tuple[int, str], list[int]] = {}
    for idx, (loc, tus) in enumerate(zip(l_arr, t_us, strict=True)):
        dt_ist = datetime.fromtimestamp(int(tus) / 1_000_000, tz=UTC) + ist_offset
        d_str = dt_ist.strftime("%Y-%m-%d")
        buckets.setdefault((int(loc), d_str), []).append(idx)

    episodes: list[dict[str, Any]] = []
    for (loc, d_str), idxs in buckets.items():
        if len(idxs) < 6:
            continue
        yi = y_arr[idxs]
        q50i = p50_arr[idxs]
        q10i = p10_arr[idxs]
        q90i = p90_arr[idxs]
        lg0i = lg0_arr[idxs]
        mae = float(np.mean(np.abs(yi - q50i)))
        p_valid = np.isfinite(lg0i)
        p_mae = float(np.mean(np.abs(yi[p_valid] - lg0i[p_valid]))) if np.any(p_valid) else None
        cov = float(np.mean((yi >= q10i) & (yi <= q90i)))
        episodes.append(
            {
                "location_id": loc,
                "date_ist": d_str,
                "horizon_hours": focus_horizon,
                "n_hours": len(idxs),
                "y_true_mean": round(float(np.mean(yi)), 2),
                "y_true_max": round(float(np.max(yi)), 2),
                "q50_mean": round(float(np.mean(q50i)), 2),
                "q10_mean": round(float(np.mean(q10i)), 2),
                "q90_mean": round(float(np.mean(q90i)), 2),
                "mae": round(mae, 2),
                "persistence_mae": round(p_mae, 2) if p_mae is not None else None,
                "coverage_80": round(cov, 3),
            }
        )

    episodes.sort(key=lambda r: r["mae"], reverse=True)
    top_episodes = episodes[:12]

    # Extract continuous 7-day hourly window around the worst episode for plotting
    window_series: list[dict[str, Any]] = []
    if top_episodes:
        worst = top_episodes[0]
        w_loc = int(worst["location_id"])
        center_dt = datetime.strptime(str(worst["date_ist"]), "%Y-%m-%d").replace(tzinfo=UTC)
        w_start = center_dt - timedelta(days=3) - ist_offset
        w_end = center_dt + timedelta(days=4) - ist_offset
        w_start_us = int(w_start.timestamp() * 1_000_000)
        w_end_us = int(w_end.timestamp() * 1_000_000)

        w_mask = (l_arr == w_loc) & (t_us >= w_start_us) & (t_us <= w_end_us)
        order = np.argsort(t_us[w_mask])
        for tus, yv, p10v, p50v, p90v in zip(
            t_us[w_mask][order],
            y_arr[w_mask][order],
            p10_arr[w_mask][order],
            p50_arr[w_mask][order],
            p90_arr[w_mask][order],
            strict=True,
        ):
            dt_ist = datetime.fromtimestamp(int(tus) / 1_000_000, tz=UTC) + ist_offset
            window_series.append(
                {
                    "location_id": w_loc,
                    "horizon_hours": focus_horizon,
                    "timestamp_ist": dt_ist.strftime("%Y-%m-%d %H:%M"),
                    "y_true": round(float(yv), 2),
                    "q10": round(float(p10v), 2),
                    "q50": round(float(p50v), 2),
                    "q90": round(float(p90v), 2),
                }
            )

    return top_episodes, window_series


def run_phase5_evaluation(
    *,
    feature_parquet_path: Path,
    phase4_summary_path: Path,
    model_dir: Path,
    breakpoints: Sequence[CpcbBreakpoint],
    holdout_split: PurgedSplit = FINAL_HOLDOUT_SPLIT,
    lgb_params: dict[str, Any] | None = None,
    run_no_neighbors_ablation: bool = True,
) -> dict[str, Any]:
    """Run comprehensive Phase 5 evaluation reusing Phase 4 artifacts."""
    p4_summary = json.loads(phase4_summary_path.read_text(encoding="utf-8"))
    ds: LoadedDataset = load_feature_parquet(feature_parquet_path)

    issue_us = ds.columns["issue_time_utc"]
    target_us = ds.columns["target_time_utc"]
    y_all = ds.columns["target_pm25_clean"]
    locs_all = ds.columns["location_id"]
    hzs_all = ds.columns["horizon_hours"]
    seasons_all = ds.columns["target_season_ist"]
    lag0_all = ds.columns["pm25_lag_0h"]

    tr_h, ev_h = apply_purged_split(issue_us, target_us, holdout_split)
    y_eval = y_all[ev_h]
    locs_eval = locs_all[ev_h]
    hzs_eval = hzs_all[ev_h]
    seasons_eval = seasons_all[ev_h]
    lag0_eval = lag0_all[ev_h]
    tgt_eval = target_us[ev_h]

    # 1. Inference from saved Phase 4 holdout models (Exp A & Exp B)
    exp_a_spec = EXPERIMENT_CONFIGS["exp_a_core_research"]
    x_ev_a, _ = build_feature_matrix(ds, exp_a_spec.features, ev_h)
    a10, a50, a90, _ = _predict_saved_quantiles(
        model_dir=model_dir, model_prefix="exp_a_core_research", x_eval=x_ev_a
    )

    exp_b_spec = EXPERIMENT_CONFIGS["exp_b_weather_proxy"]
    x_ev_b, _ = build_feature_matrix(ds, exp_b_spec.features, ev_h)
    b10, b50, b90, _ = _predict_saved_quantiles(
        model_dir=model_dir, model_prefix="exp_b_weather_proxy", x_eval=x_ev_b
    )

    # 2. CPCB AQI-category accuracy (overall & per-horizon)
    pers_valid = np.isfinite(lag0_eval)
    aqi_overall = {
        "persistence": compute_aqi_category_metrics(
            y_eval[pers_valid], lag0_eval[pers_valid], breakpoints
        ).to_dict(),
        "exp_a_core_research": compute_aqi_category_metrics(y_eval, a50, breakpoints).to_dict(),
        "exp_b_weather_proxy": compute_aqi_category_metrics(y_eval, b50, breakpoints).to_dict(),
    }

    aqi_by_horizon: dict[str, Any] = {}
    for h in sorted(int(x) for x in np.unique(hzs_eval)):
        hm = hzs_eval == h
        pm = hm & pers_valid
        aqi_by_horizon[str(h)] = {
            "persistence": compute_aqi_category_metrics(
                y_eval[pm], lag0_eval[pm], breakpoints
            ).to_dict(),
            "exp_a_core_research": compute_aqi_category_metrics(
                y_eval[hm], a50[hm], breakpoints
            ).to_dict(),
            "exp_b_weather_proxy": compute_aqi_category_metrics(
                y_eval[hm], b50[hm], breakpoints
            ).to_dict(),
        }

    # 3. Seasonal breakdown on Holdout (Post-Monsoon ON vs early Winter DJF)
    seasonal_holdout = {
        "exp_a_core_research": _compute_seasonal_breakdown(
            y_eval=y_eval,
            q10=a10,
            q50=a50,
            q90=a90,
            lag0_eval=lag0_eval,
            seasons_eval=seasons_eval,
            breakpoints=breakpoints,
        ),
        "exp_b_weather_proxy": _compute_seasonal_breakdown(
            y_eval=y_eval,
            q10=b10,
            q50=b50,
            q90=b90,
            lag0_eval=lag0_eval,
            seasons_eval=seasons_eval,
            breakpoints=breakpoints,
        ),
    }

    # 4. Optional No-Neighbors ablation (paired with Phase 4 No-FIRMS & No-Future-Weather)
    ablation_models: dict[str, Any] = dict(p4_summary["holdout"]["models"])
    if run_no_neighbors_ablation:
        params = dict(lgb_params or p4_summary.get("lgbm_params") or DEFAULT_LGBM_PARAMS)
        x_tr_nn, cat_nn = build_feature_matrix(ds, NO_NEIGHBORS_FEATURES, tr_h)
        x_ev_nn, _ = build_feature_matrix(ds, NO_NEIGHBORS_FEATURES, ev_h)
        nn10, nn50, nn90 = train_predict_quantiles(
            x_train=x_tr_nn,
            y_train=y_all[tr_h],
            x_eval=x_ev_nn,
            cat_indices=cat_nn,
            lgb_params=params,
        )
        nn10_s, nn50_s, nn90_s, nn_cross = enforce_non_crossing(nn10, nn50, nn90)
        nn_ov = compute_quantile_metrics(y_eval, nn10_s, nn50_s, nn90_s).to_dict()
        p_mae = float(p4_summary["holdout"]["baselines"]["persistence"]["overall"]["mae"])
        nn_ov["skill_vs_persistence"] = round(1.0 - nn_ov["mae"] / p_mae, 4) if p_mae > 0 else None
        nn_ov["raw_crossing_count_before_repair"] = nn_cross
        ablation_models["sens_c5_no_neighbors"] = {"overall": nn_ov}

    # 5. Stubble & Diwali episode failure analysis
    top_episodes, worst_window = _compute_episode_failures(
        target_ts_us=tgt_eval,
        locs=locs_eval,
        horizons=hzs_eval,
        y_eval=y_eval,
        q10=a10,
        q50=a50,
        q90=a90,
        lag0=lag0_eval,
        focus_horizon=24,
    )

    return {
        "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "holdout_split": p4_summary["holdout"]["split"],
        "cv_results": p4_summary["cv_results"],
        "holdout_baselines": p4_summary["holdout"]["baselines"],
        "holdout_models": ablation_models,
        "aqi_overall": aqi_overall,
        "aqi_by_horizon": aqi_by_horizon,
        "seasonal_holdout": seasonal_holdout,
        "top_episode_failures_h24": top_episodes,
        "worst_episode_window_h24": worst_window,
    }
