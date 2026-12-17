"""Reproducible LightGBM quantile training and experiment runner for Phase 4."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import lightgbm as lgb  # type: ignore[import-untyped]
import numpy as np
from numpy.typing import NDArray

from haryana_aqi.models.baselines import (
    evaluate_cams_operational_baseline,
    evaluate_climatology_baseline,
    evaluate_persistence_baseline,
    evaluate_same_hour_yesterday_baseline,
)
from haryana_aqi.models.metrics import (
    compute_quantile_metrics,
    enforce_non_crossing,
)
from haryana_aqi.models.splits import (
    DEFAULT_CV_FOLDS,
    FINAL_HOLDOUT_SPLIT,
    PurgedSplit,
    apply_purged_split,
)

_lgb: Any = lgb

SEASON_TO_INT: dict[str, int] = {
    "Winter (DJF)": 0,
    "Summer (MAM)": 1,
    "Monsoon (JJAS)": 2,
    "Post-Monsoon (ON)": 3,
}

BASE_CALENDAR_FEATURES: tuple[str, ...] = (
    "location_id",
    "horizon_hours",
    "target_hour_sin",
    "target_hour_cos",
    "target_dow_ist",
    "target_is_weekend",
    "target_month_ist",
    "target_season_ist",
)

PM25_LAG_FEATURES_ALL: tuple[str, ...] = (
    "pm25_lag_0h",
    "pm25_lag_1h",
    "pm25_lag_2h",
    "pm25_lag_3h",
    "pm25_lag_6h",
    "pm25_lag_12h",
    "pm25_lag_24h",
    "pm25_lag_48h",
    "pm25_lag_168h",
)

PM25_ROLLING_FEATURES: tuple[str, ...] = (
    "pm25_roll_mean_24h",
    "pm25_roll_std_24h",
    "pm25_roll_max_24h",
    "pm25_roll_mean_168h",
    "pm25_usable_frac_24h",
)

SPATIAL_FEATURES_ALL: tuple[str, ...] = (
    "neighbor_mean_pm25_0h",
    "neighbor_usable_count_0h",
    "neighbor_mean_pm25_24h",
    "supporting_8118_pm25_0h",
)

FIRMS_FEATURES: tuple[str, ...] = (
    "firms_n20_active",
    "fire_count_150km_24h",
    "fire_frp_150km_24h",
    "fire_count_300km_24h",
    "fire_frp_300km_24h",
    "fire_count_300km_72h",
    "fire_frp_300km_72h",
    "upwind_fire_count_300km_24h",
    "upwind_fire_frp_300km_24h",
    "upwind_fire_count_300km_72h",
    "upwind_fire_frp_300km_72h",
)

WEATHER_ISSUE_FEATURES: tuple[str, ...] = (
    "issue_temp_2m_c",
    "issue_rh_2m_pct",
    "issue_pressure_hpa",
    "issue_precip_mm",
    "issue_wind_speed_10m_ms",
    "issue_wind_u_10m_ms",
    "issue_wind_v_10m_ms",
    "issue_blh_m",
    "issue_ventilation_m2_s",
)

WEATHER_TARGET_PROXY_FEATURES: tuple[str, ...] = (
    "target_temp_2m_c",
    "target_rh_2m_pct",
    "target_pressure_hpa",
    "target_precip_mm",
    "target_wind_speed_10m_ms",
    "target_wind_u_10m_ms",
    "target_wind_v_10m_ms",
    "target_blh_m",
    "target_ventilation_m2_s",
)


@dataclass(frozen=True)
class ExperimentSpec:
    """Versioned experiment definition."""

    name: str
    description: str
    features: tuple[str, ...]
    uses_future_weather_proxy: bool


EXPERIMENT_CONFIGS: dict[str, ExperimentSpec] = {
    "exp_a_core_research": ExperimentSpec(
        name="exp_a_core_research",
        description=(
            "Core research model: PM2.5 lags/rolling + calendar + spatial (with 0h caveats) "
            "+ FIRMS N20 proxies; excludes ERA5 weather."
        ),
        features=(
            *BASE_CALENDAR_FEATURES,
            *PM25_LAG_FEATURES_ALL,
            *PM25_ROLLING_FEATURES,
            *SPATIAL_FEATURES_ALL,
            *FIRMS_FEATURES,
        ),
        uses_future_weather_proxy=False,
    ),
    "exp_b_weather_proxy": ExperimentSpec(
        name="exp_b_weather_proxy",
        description=(
            "Weather proxy model: Exp A + historical ERA5 issue weather + future ERA5 archive "
            "proxy weather (NOT operationally available future weather)."
        ),
        features=(
            *BASE_CALENDAR_FEATURES,
            *PM25_LAG_FEATURES_ALL,
            *PM25_ROLLING_FEATURES,
            *SPATIAL_FEATURES_ALL,
            *FIRMS_FEATURES,
            *WEATHER_ISSUE_FEATURES,
            *WEATHER_TARGET_PROXY_FEATURES,
        ),
        uses_future_weather_proxy=True,
    ),
    "sens_c1_no_lag_0h": ExperimentSpec(
        name="sens_c1_no_lag_0h",
        description=(
            "Sensitivity: Exp A excluding pm25_lag_0h, rolling (contains 0h), and 0h spatial."
        ),
        features=(
            *BASE_CALENDAR_FEATURES,
            "pm25_lag_1h",
            "pm25_lag_2h",
            "pm25_lag_3h",
            "pm25_lag_6h",
            "pm25_lag_12h",
            "pm25_lag_24h",
            "pm25_lag_48h",
            "pm25_lag_168h",
            "neighbor_mean_pm25_24h",
            *FIRMS_FEATURES,
        ),
        uses_future_weather_proxy=False,
    ),
    "sens_c2_delay_1h": ExperimentSpec(
        name="sens_c2_delay_1h",
        description=(
            "Sensitivity: Simulated 1h telemetry delay (lags >= 1h, no 0h rolling/spatial)."
        ),
        features=(
            *BASE_CALENDAR_FEATURES,
            "pm25_lag_1h",
            "pm25_lag_2h",
            "pm25_lag_3h",
            "pm25_lag_6h",
            "pm25_lag_12h",
            "pm25_lag_24h",
            "pm25_lag_48h",
            "pm25_lag_168h",
            "neighbor_mean_pm25_24h",
            *FIRMS_FEATURES,
        ),
        uses_future_weather_proxy=False,
    ),
    "sens_c2_delay_2h": ExperimentSpec(
        name="sens_c2_delay_2h",
        description=(
            "Sensitivity: Simulated 2h telemetry delay (lags >= 2h, no 0h/1h rolling/spatial)."
        ),
        features=(
            *BASE_CALENDAR_FEATURES,
            "pm25_lag_2h",
            "pm25_lag_3h",
            "pm25_lag_6h",
            "pm25_lag_12h",
            "pm25_lag_24h",
            "pm25_lag_48h",
            "pm25_lag_168h",
            "neighbor_mean_pm25_24h",
            *FIRMS_FEATURES,
        ),
        uses_future_weather_proxy=False,
    ),
    "sens_c3_no_firms": ExperimentSpec(
        name="sens_c3_no_firms",
        description="Sensitivity: Exp A excluding all FIRMS fire features.",
        features=(
            *BASE_CALENDAR_FEATURES,
            *PM25_LAG_FEATURES_ALL,
            *PM25_ROLLING_FEATURES,
            *SPATIAL_FEATURES_ALL,
        ),
        uses_future_weather_proxy=False,
    ),
    "sens_c4_no_future_weather_proxy": ExperimentSpec(
        name="sens_c4_no_future_weather_proxy",
        description=(
            "Sensitivity: Exp B excluding future ERA5 archive proxy weather (issue weather only)."
        ),
        features=(
            *BASE_CALENDAR_FEATURES,
            *PM25_LAG_FEATURES_ALL,
            *PM25_ROLLING_FEATURES,
            *SPATIAL_FEATURES_ALL,
            *FIRMS_FEATURES,
            *WEATHER_ISSUE_FEATURES,
        ),
        uses_future_weather_proxy=False,
    ),
}

DEFAULT_LGBM_PARAMS: dict[str, Any] = {
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_child_samples": 50,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "n_estimators": 300,
    "random_state": 42,
    "deterministic": True,
    "force_col_wise": True,
    "n_jobs": 4,
    "verbose": -1,
}


@dataclass(frozen=True)
class LoadedDataset:
    """Columnar in-memory representation of the Phase 3 Parquet for fast slicing."""

    columns: dict[str, NDArray[Any]]
    n_rows: int


def load_feature_parquet(parquet_path: Path) -> LoadedDataset:
    """Load Phase 3 Parquet into typed NumPy arrays via DuckDB."""
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    try:
        esc = str(parquet_path.resolve()).replace("'", "''")
        needed = sorted(
            {
                "location_id",
                "issue_time_utc",
                "target_time_utc",
                "horizon_hours",
                "target_pm25_clean",
                "target_hour_ist",
                "cams_pm25_at_target",
                "cams_source_mode",
                *[c for cfg in EXPERIMENT_CONFIGS.values() for c in cfg.features],
            }
        )
        select_exprs: list[str] = []
        for col in needed:
            if col in ("issue_time_utc", "target_time_utc"):
                select_exprs.append(f"EPOCH_US({col})::BIGINT AS {col}")
            elif col in ("target_season_ist", "cams_source_mode"):
                select_exprs.append(f"{col}::VARCHAR AS {col}")
            else:
                select_exprs.append(col)
        sql = f"SELECT {', '.join(select_exprs)} FROM read_parquet('{esc}')"
        arrow_tbl: Any = con.sql(sql).to_arrow_table()
        cols: dict[str, NDArray[Any]] = {}
        for name in needed:
            arr: Any = arrow_tbl[name].to_numpy(zero_copy_only=False)
            if name in ("target_season_ist", "cams_source_mode"):
                cols[name] = arr.astype(str)
            elif name in (
                "location_id",
                "horizon_hours",
                "issue_time_utc",
                "target_time_utc",
                "target_hour_ist",
            ):
                cols[name] = arr.astype(np.int64)
            else:
                cols[name] = arr.astype(np.float64)
        return LoadedDataset(columns=cols, n_rows=int(arrow_tbl.num_rows))
    finally:
        con.close()


def _build_feature_matrix(
    ds: LoadedDataset,
    features: tuple[str, ...],
    mask: NDArray[np.bool_],
) -> tuple[NDArray[np.float64], list[int]]:
    """Build float64 feature matrix for LightGBM and return categorical column indices."""
    n = int(np.sum(mask))
    mat = np.empty((n, len(features)), dtype=np.float64)
    cat_indices: list[int] = []
    for j, feat in enumerate(features):
        if feat == "target_season_ist":
            raw_s = ds.columns[feat][mask]
            mat[:, j] = np.array(
                [float(SEASON_TO_INT.get(str(x), -1)) for x in raw_s], dtype=np.float64
            )
            cat_indices.append(j)
        elif feat == "location_id":
            mat[:, j] = ds.columns[feat][mask].astype(np.float64)
            cat_indices.append(j)
        else:
            mat[:, j] = ds.columns[feat][mask].astype(np.float64)
    return mat, cat_indices


build_feature_matrix = _build_feature_matrix


def _train_predict_quantiles(
    *,
    x_train: NDArray[np.float64],
    y_train: NDArray[np.float64],
    x_eval: NDArray[np.float64],
    cat_indices: list[int],
    lgb_params: dict[str, Any],
    model_dir: Path | None = None,
    model_prefix: str = "",
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Fit separate q10, q50, q90 LightGBM models and return predictions."""
    preds: dict[float, NDArray[np.float64]] = {}
    for alpha in (0.1, 0.5, 0.9):
        params = {
            **lgb_params,
            "objective": "quantile",
            "alpha": alpha,
        }
        n_est = int(params.pop("n_estimators"))
        dtrain = _lgb.Dataset(
            x_train,
            label=y_train,
            categorical_feature=cat_indices if cat_indices else "auto",
            free_raw_data=False,
        )
        booster = _lgb.train(params, dtrain, num_boost_round=n_est)
        preds[alpha] = np.asarray(booster.predict(x_eval), dtype=np.float64)
        if model_dir is not None:
            model_dir.mkdir(parents=True, exist_ok=True)
            tag = f"q{int(alpha * 100)}"
            booster.save_model(str(model_dir / f"{model_prefix}_{tag}.txt"))
    return preds[0.1], preds[0.5], preds[0.9]


train_predict_quantiles = _train_predict_quantiles


def _breakdown_metrics(
    *,
    y_eval: NDArray[np.float64],
    q10: NDArray[np.float64],
    q50: NDArray[np.float64],
    q90: NDArray[np.float64],
    eval_locs: NDArray[np.int64],
    eval_horizons: NDArray[np.int64],
    pers_mae_overall: float,
    pers_mae_by_horizon: dict[int, float],
    pers_mae_by_station: dict[int, float],
) -> dict[str, Any]:
    """Compute overall, per-horizon, and per-station metrics + skill vs persistence."""
    overall = compute_quantile_metrics(y_eval, q10, q50, q90).to_dict()
    overall["skill_vs_persistence"] = (
        round(1.0 - overall["mae"] / pers_mae_overall, 4) if pers_mae_overall > 0 else None
    )

    by_horizon: dict[str, Any] = {}
    for h in sorted(int(x) for x in np.unique(eval_horizons)):
        m = eval_horizons == h
        hm = compute_quantile_metrics(y_eval[m], q10[m], q50[m], q90[m]).to_dict()
        pm = pers_mae_by_horizon.get(h, 0.0)
        hm["skill_vs_persistence"] = round(1.0 - hm["mae"] / pm, 4) if pm > 0 else None
        by_horizon[str(h)] = hm

    by_station: dict[str, Any] = {}
    for loc in sorted(int(x) for x in np.unique(eval_locs)):
        m = eval_locs == loc
        sm = compute_quantile_metrics(y_eval[m], q10[m], q50[m], q90[m]).to_dict()
        pm = pers_mae_by_station.get(loc, 0.0)
        sm["skill_vs_persistence"] = round(1.0 - sm["mae"] / pm, 4) if pm > 0 else None
        by_station[str(loc)] = sm

    return {
        "overall": overall,
        "by_horizon": by_horizon,
        "by_station": by_station,
    }


def _evaluate_split_baselines(
    ds: LoadedDataset,
    train_mask: NDArray[np.bool_],
    eval_mask: NDArray[np.bool_],
) -> tuple[dict[str, Any], float, dict[int, float], dict[int, float]]:
    """Evaluate all 4 baselines on `eval_mask` using only `train_mask` for climatology."""
    y_eval = ds.columns["target_pm25_clean"][eval_mask]
    eval_locs = ds.columns["location_id"][eval_mask]
    eval_hzs = ds.columns["horizon_hours"][eval_mask]
    lag0_eval = ds.columns["pm25_lag_0h"][eval_mask]

    _pers_pred, pers_overall = evaluate_persistence_baseline(y_eval, lag0_eval)
    pers_by_h: dict[int, Any] = {}
    pers_mae_h: dict[int, float] = {}
    for h in sorted(int(x) for x in np.unique(eval_hzs)):
        m = eval_hzs == h
        _, hm = evaluate_persistence_baseline(y_eval[m], lag0_eval[m])
        pers_by_h[h] = hm.to_dict()
        pers_mae_h[h] = hm.mae
    pers_by_s: dict[int, Any] = {}
    pers_mae_s: dict[int, float] = {}
    for loc in sorted(int(x) for x in np.unique(eval_locs)):
        m = eval_locs == loc
        _, sm = evaluate_persistence_baseline(y_eval[m], lag0_eval[m])
        pers_by_s[loc] = sm.to_dict()
        pers_mae_s[loc] = sm.mae

    _, shy_overall = evaluate_same_hour_yesterday_baseline(
        location_ids=ds.columns["location_id"],
        issue_ts_us=ds.columns["issue_time_utc"],
        target_ts_us=ds.columns["target_time_utc"],
        horizon_hours=ds.columns["horizon_hours"],
        y_true=ds.columns["target_pm25_clean"],
        pm25_lag_0h=ds.columns["pm25_lag_0h"],
        eval_mask=eval_mask,
    )

    _, _, _, clim_overall = evaluate_climatology_baseline(
        train_locs=ds.columns["location_id"][train_mask],
        train_seasons=ds.columns["target_season_ist"][train_mask],
        train_hours_ist=ds.columns["target_hour_ist"][train_mask],
        train_y=ds.columns["target_pm25_clean"][train_mask],
        eval_locs=eval_locs,
        eval_seasons=ds.columns["target_season_ist"][eval_mask],
        eval_hours_ist=ds.columns["target_hour_ist"][eval_mask],
        eval_y=y_eval,
    )

    cams_overall = evaluate_cams_operational_baseline(
        y_true=y_eval,
        cams_pm25_at_target=ds.columns["cams_pm25_at_target"][eval_mask],
        cams_source_mode=ds.columns["cams_source_mode"][eval_mask],
    )

    baselines = {
        "persistence": {
            "overall": pers_overall.to_dict(),
            "by_horizon": {str(k): v for k, v in pers_by_h.items()},
            "by_station": {str(k): v for k, v in pers_by_s.items()},
        },
        "same_hour_yesterday": {"overall": shy_overall.to_dict()},
        "climatology": {"overall": clim_overall.to_dict()},
        "cams_operational": {"overall": cams_overall.to_dict()},
    }
    return baselines, pers_overall.mae, pers_mae_h, pers_mae_s


def run_phase4_experiments(
    *,
    feature_parquet_path: Path,
    model_output_dir: Path,
    lgb_params: dict[str, Any] | None = None,
    cv_folds: tuple[PurgedSplit, ...] = DEFAULT_CV_FOLDS,
    holdout_split: PurgedSplit = FINAL_HOLDOUT_SPLIT,
) -> dict[str, Any]:
    """Run expanding-window purged CV and untouched final holdout evaluation."""
    params = dict(DEFAULT_LGBM_PARAMS if lgb_params is None else lgb_params)
    ds = load_feature_parquet(feature_parquet_path)

    issue_us = ds.columns["issue_time_utc"]
    target_us = ds.columns["target_time_utc"]
    y_all = ds.columns["target_pm25_clean"]
    locs_all = ds.columns["location_id"]
    hzs_all = ds.columns["horizon_hours"]

    # 1. Expanding-window purged CV on Exp A and Exp B
    cv_results: dict[str, Any] = {}
    for split in cv_folds:
        tr_mask, ev_mask = apply_purged_split(issue_us, target_us, split)
        baselines, p_mae, p_mae_h, p_mae_s = _evaluate_split_baselines(ds, tr_mask, ev_mask)
        fold_models: dict[str, Any] = {}
        for exp_name in ("exp_a_core_research", "exp_b_weather_proxy"):
            spec = EXPERIMENT_CONFIGS[exp_name]
            x_tr, cat_idx = _build_feature_matrix(ds, spec.features, tr_mask)
            x_ev, _ = _build_feature_matrix(ds, spec.features, ev_mask)
            q10, q50, q90 = _train_predict_quantiles(
                x_train=x_tr,
                y_train=y_all[tr_mask],
                x_eval=x_ev,
                cat_indices=cat_idx,
                lgb_params=params,
            )
            q10_s, q50_s, q90_s, _ = enforce_non_crossing(q10, q50, q90)
            fold_models[exp_name] = _breakdown_metrics(
                y_eval=y_all[ev_mask],
                q10=q10_s,
                q50=q50_s,
                q90=q90_s,
                eval_locs=locs_all[ev_mask],
                eval_horizons=hzs_all[ev_mask],
                pers_mae_overall=p_mae,
                pers_mae_by_horizon=p_mae_h,
                pers_mae_by_station=p_mae_s,
            )
        cv_results[split.name] = {
            "train_rows": int(np.sum(tr_mask)),
            "eval_rows": int(np.sum(ev_mask)),
            "train_end_utc": split.train_end_utc.isoformat(),
            "eval_start_utc": split.eval_start_utc.isoformat(),
            "eval_end_utc": split.eval_end_utc.isoformat(),
            "baselines": baselines,
            "models": fold_models,
        }

    # 2. Final Holdout Evaluation (run once after CV, with >=72h embargo)
    tr_h, ev_h = apply_purged_split(issue_us, target_us, holdout_split)
    h_baselines, hp_mae, hp_mae_h, hp_mae_s = _evaluate_split_baselines(ds, tr_h, ev_h)
    holdout_models: dict[str, Any] = {}
    for exp_name, spec in EXPERIMENT_CONFIGS.items():
        x_tr, cat_idx = _build_feature_matrix(ds, spec.features, tr_h)
        x_ev, _ = _build_feature_matrix(ds, spec.features, ev_h)
        save_dir = (
            model_output_dir if exp_name in ("exp_a_core_research", "exp_b_weather_proxy") else None
        )
        q10, q50, q90 = _train_predict_quantiles(
            x_train=x_tr,
            y_train=y_all[tr_h],
            x_eval=x_ev,
            cat_indices=cat_idx,
            lgb_params=params,
            model_dir=save_dir,
            model_prefix=exp_name,
        )
        q10_s, q50_s, q90_s, raw_crossings = enforce_non_crossing(q10, q50, q90)
        res = _breakdown_metrics(
            y_eval=y_all[ev_h],
            q10=q10_s,
            q50=q50_s,
            q90=q90_s,
            eval_locs=locs_all[ev_h],
            eval_horizons=hzs_all[ev_h],
            pers_mae_overall=hp_mae,
            pers_mae_by_horizon=hp_mae_h,
            pers_mae_by_station=hp_mae_s,
        )
        res["raw_crossing_count_before_repair"] = raw_crossings
        holdout_models[exp_name] = res

    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "feature_parquet_path": str(feature_parquet_path),
        "total_parquet_rows": ds.n_rows,
        "model_architecture": "shared_multi_station_multi_horizon_lgbm_quantile",
        "lgbm_params": params,
        "experiments": {k: asdict(v) for k, v in EXPERIMENT_CONFIGS.items()},
        "cv_results": cv_results,
        "holdout": {
            "split": {
                "name": holdout_split.name,
                "train_end_utc": holdout_split.train_end_utc.isoformat(),
                "eval_start_utc": holdout_split.eval_start_utc.isoformat(),
                "eval_end_utc": holdout_split.eval_end_utc.isoformat(),
                "embargo_hours": holdout_split.embargo_hours,
            },
            "train_rows": int(np.sum(tr_h)),
            "eval_rows": int(np.sum(ev_h)),
            "baselines": h_baselines,
            "models": holdout_models,
        },
    }
    model_output_dir.mkdir(parents=True, exist_ok=True)
    (model_output_dir / "experiment_config.json").write_text(
        json.dumps(
            {
                "lgbm_params": params,
                "experiments": {k: asdict(v) for k, v in EXPERIMENT_CONFIGS.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return summary
