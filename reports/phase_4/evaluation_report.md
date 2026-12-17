# Phase 4 — Baselines & LightGBM Quantile Forecasting Report

Generated (UTC): `2026-12-17T15:38:30Z`
Architecture: `shared_multi_station_multi_horizon_lgbm_quantile` (shared across 7 CPCB core_target stations with `location_id` and `horizon_hours` features; AirNow `8118` excluded as target)
Dataset: `data\features\pm25_features.parquet` (`500,242` rows)

> **Retrospective Availability Note:** Exp A uses historical OpenAQ lags and FIRMS `N20` detections (`SP` + `NRT`) without historical publication-latency logs. Exp B adds historical ERA5 `issue_*` and future `target_*` archive proxy weather (`weather_is_archive_proxy=True`) — Exp B must **not** be presented as operationally available future NWP.

## 1. Expanding-Window Purged CV Summary (72h Embargo)

| Fold | Train Rows | Eval Rows | Persistence MAE | Climatology MAE | Exp A MAE | Exp B MAE |
|---|---:|---:|---:|---:|---:|---:|
| cv_fold_1_winter | 197,344 | 69,335 | 27.19 | 38.71 | 23.10 | 22.01 |
| cv_fold_2_summer | 269,608 | 78,902 | 26.26 | 28.30 | 22.17 | 20.57 |
| cv_fold_3_monsoon_early_oct | 351,532 | 90,154 | 17.23 | 27.48 | 15.24 | 14.30 |

## 2. Final Untouched Holdout Evaluation (`final_holdout_post_monsoon_2026`)

- Train cutoff (`target_time_utc <=`): `2026-10-11T23:30:00+00:00` (`444,442` rows)
- Embargo: `72h`
- Eval span (`issue_time_utc`): `2026-10-15T00:30:00+00:00` to `2026-12-17T10:30:00+00:00` (`51,805` rows)

### 2.1 Overall Baselines & Models

| Model / Experiment | n | MAE | RMSE | Pinball q10 | Pinball q50 | Pinball q90 | 80% Cov | Width | Skill vs Pers | Raw Crossings |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline:persistence | 46,468 | 43.66 | 72.35 | 21.37 | 21.83 | 22.29 | 0.010 | 0.0 | - | 0 |
| baseline:same_hour_yesterday | 45,130 | 45.69 | 72.63 | 22.16 | 22.84 | 23.52 | 0.007 | 0.0 | - | 0 |
| baseline:climatology | 51,805 | 54.20 | 81.10 | 8.97 | 27.10 | 22.05 | 0.686 | 138.3 | - | 0 |
| baseline:cams_operational | 0 | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | 0 |
| exp_a_core_research | 51,805 | 36.70 | 59.57 | 7.45 | 18.35 | 12.07 | 0.673 | 85.9 | +0.159 | 237 |
| exp_b_weather_proxy | 51,805 | 36.08 | 58.29 | 7.34 | 18.04 | 11.83 | 0.655 | 84.0 | +0.173 | 269 |
| sens_c1_no_lag_0h | 51,805 | 40.40 | 63.07 | 7.98 | 20.20 | 13.32 | 0.642 | 89.7 | +0.075 | 250 |
| sens_c2_delay_1h | 51,805 | 40.40 | 63.07 | 7.98 | 20.20 | 13.32 | 0.642 | 89.7 | +0.075 | 250 |
| sens_c2_delay_2h | 51,805 | 41.12 | 63.85 | 8.04 | 20.56 | 13.66 | 0.645 | 93.0 | +0.058 | 304 |
| sens_c3_no_firms | 51,805 | 36.97 | 59.86 | 7.59 | 18.48 | 12.02 | 0.667 | 86.0 | +0.153 | 233 |
| sens_c4_no_future_weather_proxy | 51,805 | 36.24 | 58.85 | 7.58 | 18.12 | 11.84 | 0.662 | 85.0 | +0.170 | 257 |

### 2.2 Holdout Breakdown by Horizon (MAE / Skill vs Persistence)

| Horizon (h) | Persistence MAE | Exp A MAE | Exp A Skill | Exp B MAE | Exp B Skill |
|---:|---:|---:|---:|---:|---:|
| 1 | 17.03 | 19.02 | -0.117 | 19.91 | -0.169 |
| 6 | 45.37 | 34.46 | +0.240 | 34.23 | +0.246 |
| 12 | 55.04 | 37.64 | +0.316 | 37.12 | +0.326 |
| 24 | 42.38 | 39.17 | +0.076 | 38.28 | +0.097 |
| 48 | 50.71 | 43.97 | +0.133 | 42.60 | +0.160 |
| 72 | 55.42 | 46.80 | +0.155 | 45.12 | +0.186 |

### 2.3 Holdout Breakdown by Station (MAE / 80% Coverage)

| Station ID | Persistence MAE | Exp A MAE | Exp A Cov80 | Exp B MAE | Exp B Cov80 |
|---:|---:|---:|---:|---:|---:|
| 6963 | 28.56 | 24.16 | 0.644 | 23.53 | 0.614 |
| 6972 | 65.62 | 54.22 | 0.536 | 53.29 | 0.506 |
| 10485 | 53.33 | 44.74 | 0.716 | 44.21 | 0.708 |
| 10910 | 42.39 | 33.71 | 0.661 | 33.71 | 0.622 |
| 10921 | 46.86 | 39.48 | 0.762 | 37.90 | 0.749 |
| 233415 | 17.06 | 14.10 | 0.780 | 13.94 | 0.747 |
| 3410004 | 49.63 | 44.43 | 0.612 | 43.95 | 0.635 |
