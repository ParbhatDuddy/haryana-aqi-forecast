"""Point-in-time-safe baseline forecasters for Phase 4."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from haryana_aqi.models.metrics import QuantileMetrics, compute_quantile_metrics


def evaluate_persistence_baseline(
    y_true: NDArray[np.float64],
    pm25_lag_0h: NDArray[np.float64],
) -> tuple[NDArray[np.float64], QuantileMetrics]:
    """Persistence baseline: y_hat = pm25_lag_0h (point forecast evaluated where finite)."""
    valid = np.isfinite(pm25_lag_0h) & np.isfinite(y_true)
    pred = pm25_lag_0h.copy()
    metrics = compute_quantile_metrics(y_true[valid], pred[valid], pred[valid], pred[valid])
    return pred, metrics


def evaluate_same_hour_yesterday_baseline(
    *,
    location_ids: NDArray[np.int64],
    issue_ts_us: NDArray[np.int64],
    target_ts_us: NDArray[np.int64],
    horizon_hours: NDArray[np.int64],
    y_true: NDArray[np.float64],
    pm25_lag_0h: NDArray[np.float64],
    eval_mask: NDArray[np.bool_],
) -> tuple[NDArray[np.float64], QuantileMetrics]:
    """Same-hour-yesterday baseline using most recent same-hour obs <= issue_time_utc."""
    lookup: dict[tuple[int, int], float] = {}
    for loc, ts, val in zip(location_ids, issue_ts_us, pm25_lag_0h, strict=True):
        if np.isfinite(val):
            lookup[(int(loc), int(ts))] = float(val)

    day_us = 24 * 3600 * 1_000_000
    eval_locs = location_ids[eval_mask]
    eval_tgts = target_ts_us[eval_mask]
    eval_hzs = horizon_hours[eval_mask]
    eval_y = y_true[eval_mask]

    preds = np.full(len(eval_y), np.nan, dtype=np.float64)
    for i, (loc, tgt_us, h) in enumerate(zip(eval_locs, eval_tgts, eval_hzs, strict=True)):
        days_back = (int(h) + 23) // 24
        ref_ts = int(tgt_us) - days_back * day_us
        val = lookup.get((int(loc), ref_ts))
        if val is not None:
            preds[i] = val

    valid = np.isfinite(preds) & np.isfinite(eval_y)
    metrics = compute_quantile_metrics(eval_y[valid], preds[valid], preds[valid], preds[valid])
    return preds, metrics


def evaluate_climatology_baseline(
    *,
    train_locs: NDArray[np.int64],
    train_seasons: NDArray[np.str_],
    train_hours_ist: NDArray[np.int64],
    train_y: NDArray[np.float64],
    eval_locs: NDArray[np.int64],
    eval_seasons: NDArray[np.str_],
    eval_hours_ist: NDArray[np.int64],
    eval_y: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], QuantileMetrics]:
    """Historical (station, season, IST hour) quantile climatology fit strictly on train."""
    by_full: dict[tuple[int, str, int], list[float]] = {}
    by_season: dict[tuple[int, str], list[float]] = {}
    by_loc: dict[int, list[float]] = {}
    all_vals: list[float] = []

    for loc, sea, hr, val in zip(train_locs, train_seasons, train_hours_ist, train_y, strict=True):
        if not np.isfinite(val):
            continue
        fv = float(val)
        il = int(loc)
        ss = str(sea)
        ih = int(hr)
        by_full.setdefault((il, ss, ih), []).append(fv)
        by_season.setdefault((il, ss), []).append(fv)
        by_loc.setdefault(il, []).append(fv)
        all_vals.append(fv)

    q_full = {
        k: tuple(float(x) for x in np.quantile(v, [0.1, 0.5, 0.9])) for k, v in by_full.items()
    }
    q_sea = {
        k: tuple(float(x) for x in np.quantile(v, [0.1, 0.5, 0.9])) for k, v in by_season.items()
    }
    q_loc = {k: tuple(float(x) for x in np.quantile(v, [0.1, 0.5, 0.9])) for k, v in by_loc.items()}
    q_global = (
        tuple(float(x) for x in np.quantile(all_vals, [0.1, 0.5, 0.9]))
        if all_vals
        else (0.0, 0.0, 0.0)
    )

    n = len(eval_y)
    q10 = np.empty(n, dtype=np.float64)
    q50 = np.empty(n, dtype=np.float64)
    q90 = np.empty(n, dtype=np.float64)
    for i, (loc, sea, hr) in enumerate(zip(eval_locs, eval_seasons, eval_hours_ist, strict=True)):
        il = int(loc)
        ss = str(sea)
        ih = int(hr)
        qs = q_full.get((il, ss, ih)) or q_sea.get((il, ss)) or q_loc.get(il) or q_global
        q10[i], q50[i], q90[i] = qs[0], qs[1], qs[2]

    metrics = compute_quantile_metrics(eval_y, q10, q50, q90)
    return q10, q50, q90, metrics


def evaluate_cams_operational_baseline(
    *,
    y_true: NDArray[np.float64],
    cams_pm25_at_target: NDArray[np.float64],
    cams_source_mode: NDArray[np.str_],
) -> QuantileMetrics:
    """Evaluate CAMS strictly where an eligible operational_forecast vintage exists."""
    valid = (
        (cams_source_mode == "operational_forecast")
        & np.isfinite(cams_pm25_at_target)
        & np.isfinite(y_true)
    )
    if not np.any(valid):
        return QuantileMetrics(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    pred = cams_pm25_at_target[valid]
    return compute_quantile_metrics(y_true[valid], pred, pred, pred)
