# Phase 5 — Comprehensive Model Evaluation & Limitations

Generated (UTC): `2026-12-17T15:50:30Z`
Scope: Informational portfolio evaluation only — NOT an official AQI source.

## 1. Expanding-Window Cross-Validation (Seasonal Regimes)

| CV Fold | Season Regime | Eval Rows | Persistence MAE | Exp A MAE | Exp B MAE |
|---|---|---:|---:|---:|---:|
| cv_fold_1_winter | Winter (Jan-Mar 2026) | 69,335 | 27.19 | 23.10 | 22.01 |
| cv_fold_2_summer | Summer / Pre-Monsoon (Apr-Jun 2026) | 78,902 | 26.26 | 22.17 | 20.57 |
| cv_fold_3_monsoon_early_oct | Monsoon & Early Oct (Jul-Oct 2026) | 90,154 | 17.23 | 15.24 | 14.30 |

## 2. Final Holdout Evaluation (`final_holdout_post_monsoon_2026`)

Eval span: `2026-10-15T00:30:00+00:00` to `2026-12-17T10:30:00+00:00` (72h embargo after `2026-10-11T23:30:00+00:00`).

### 2.1 Overall & Horizon Breakdown

![Horizon MAE & Skill](figures/horizon_mae_skill.svg)

| Horizon (h) | Persistence MAE | Exp A MAE | Exp A Skill | Exp A Cov80 | Exp B MAE | Exp B Skill | Exp B Cov80 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 17.03 | 19.02 | -0.117 | 0.720 | 19.91 | -0.169 | 0.688 |
| 6 | 45.37 | 34.46 | +0.240 | 0.692 | 34.23 | +0.246 | 0.671 |
| 12 | 55.04 | 37.64 | +0.316 | 0.679 | 37.12 | +0.326 | 0.665 |
| 24 | 42.38 | 39.17 | +0.076 | 0.678 | 38.28 | +0.097 | 0.659 |
| 48 | 50.71 | 43.97 | +0.133 | 0.639 | 42.60 | +0.160 | 0.629 |
| 72 | 55.42 | 46.80 | +0.155 | 0.629 | 45.12 | +0.186 | 0.614 |

### 2.2 Station-Wise Holdout Breakdown

![Station MAE & Coverage](figures/station_mae_coverage.svg)

| Station ID | Persistence MAE | Exp A MAE | Exp A Skill | Exp A Cov80 | Exp B MAE | Exp B Cov80 |
|---:|---:|---:|---:|---:|---:|---:|
| 6963 | 28.56 | 24.16 | +0.154 | 0.644 | 23.53 | 0.614 |
| 6972 | 65.62 | 54.22 | +0.174 | 0.536 | 53.29 | 0.506 |
| 10485 | 53.33 | 44.74 | +0.161 | 0.716 | 44.21 | 0.708 |
| 10910 | 42.39 | 33.71 | +0.205 | 0.661 | 33.71 | 0.622 |
| 10921 | 46.86 | 39.48 | +0.157 | 0.762 | 37.90 | 0.749 |
| 233415 | 17.06 | 14.10 | +0.174 | 0.780 | 13.94 | 0.747 |
| 3410004 | 49.63 | 44.43 | +0.105 | 0.612 | 43.95 | 0.635 |

### 2.3 Seasonal Breakdown on Holdout (Post-Monsoon Oct-Nov vs Early Winter Dec)

| Model | Season | n | MAE | Persistence MAE | Skill | 80% Cov | CPCB Exact Acc |
|---|---|---:|---:|---:|---:|---:|---:|
| exp_a_core_research | Post-Monsoon (ON) | 37,513 | 40.32 | 48.73 | +0.172 | 0.655 | 0.477 |
| exp_a_core_research | Winter (DJF) | 14,292 | 27.20 | 29.49 | +0.078 | 0.720 | 0.466 |
| exp_b_weather_proxy | Post-Monsoon (ON) | 37,513 | 40.34 | 48.73 | +0.172 | 0.628 | 0.474 |
| exp_b_weather_proxy | Winter (DJF) | 14,292 | 24.91 | 29.49 | +0.155 | 0.726 | 0.502 |

## 3. Indian CPCB PM2.5 AQI-Category Accuracy

| Model | n | Exact Accuracy | +/-1 Category Acc | Severe (>=250) Support | Severe Recall | Severe Precision |
|---|---:|---:|---:|---:|---:|---:|
| persistence | 46,468 | 0.467 | 0.818 | 2,952 | 0.388 | 0.387 |
| exp_a_core_research | 51,805 | 0.474 | 0.860 | 3,222 | 0.183 | 0.598 |
| exp_b_weather_proxy | 51,805 | 0.482 | 0.873 | 3,222 | 0.192 | 0.584 |

![CPCB AQI Confusion Matrix](figures/aqi_category_confusion.svg)

## 4. Feature Ablations & Telemetry-Delay Sensitivity

![Ablation Comparison](figures/ablation_comparison.svg)

| Experiment | MAE | RMSE | Skill vs Persistence | Delta MAE vs Exp A |
|---|---:|---:|---:|---:|
| exp_b_weather_proxy | 36.08 | 58.29 | +0.173 | -0.62 |
| sens_c4_no_future_weather_proxy | 36.24 | 58.85 | +0.170 | -0.46 |
| exp_a_core_research | 36.70 | 59.57 | +0.159 | +0.00 |
| sens_c3_no_firms | 36.97 | 59.86 | +0.153 | +0.27 |
| sens_c5_no_neighbors | 36.63 | 59.34 | +0.161 | -0.07 |
| sens_c1_no_lag_0h | 40.40 | 63.07 | +0.075 | +3.70 |
| sens_c2_delay_2h | 41.12 | 63.85 | +0.058 | +4.42 |

## 5. Stubble Season & Diwali Spike Failure Analysis

![Episode Failure Window](figures/episode_failure_cases.svg)

| Station | Date (IST) | Horizon | Hours | Obs Mean | Obs Max | Pred q50 Mean | MAE | Pers MAE | Cov80 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3410004 | 2026-10-22 | 24h | 10 | 243.5 | 290.0 | 12.0 | 231.5 | 231.5 | 0.00 |
| 3410004 | 2026-11-05 | 24h | 24 | 271.9 | 413.0 | 115.8 | 156.0 | 39.0 | 0.04 |
| 3410004 | 2026-11-04 | 24h | 15 | 247.7 | 479.0 | 92.7 | 155.0 | 33.5 | 0.00 |
| 6972 | 2026-11-06 | 24h | 24 | 281.5 | 384.0 | 132.1 | 149.4 | 86.9 | 0.17 |
| 6972 | 2026-11-05 | 24h | 22 | 207.1 | 401.0 | 111.2 | 139.9 | 116.9 | 0.04 |
| 10485 | 2026-11-03 | 24h | 14 | 333.3 | 393.0 | 194.0 | 139.3 | 73.8 | 0.00 |
| 6972 | 2026-11-04 | 24h | 15 | 223.9 | 382.0 | 86.8 | 137.1 | 137.0 | 0.00 |
| 10910 | 2026-11-03 | 24h | 14 | 173.7 | 342.0 | 39.9 | 136.5 | 139.5 | 0.14 |
| 10921 | 2026-11-09 | 24h | 19 | 258.7 | 457.0 | 142.4 | 136.1 | 154.9 | 0.32 |
| 6972 | 2026-11-02 | 24h | 20 | 194.8 | 427.0 | 88.6 | 129.1 | 152.8 | 0.25 |

### Why the Model Fails on Peak Episodes & Short Horizons
1. **1-hour Persistence Loss (`h=1h`):** The shared multi-horizon tree mixes `1h..72h` splits, so at `h=1h` it underweights `pm25_lag_0h` (`Exp A MAE 19.02` vs `Persistence 17.03`). A dedicated `1h` model or persistence blending would fix this.
2. **Severe Spike Under-Prediction & Under-Coverage:** Sudden nocturnal Diwali fireworks and stubble-smoke plumes jump to `400-900+ ug/m3` within 2-3 hours, exceeding `q90` and pulling raw 80% interval coverage down to `0.655-0.673` (especially at industrial/NCR sites like Ballabgarh `6972`, `Cov80=0.536`).

## 6. Limitations (Plain Language)

- **Not an official AQI source:** Hourly predictions use CPCB 24-hour breakpoints only as indicative categories.
- **Short history on 3 Haryana stations:** Karnal (`10910`), Jind (`6963`), and Ballabgarh (`6972`) have ~1.2 years of history (covering 2 stubble seasons but only 1 Winter/Summer/Monsoon cycle).
- **Retrospective proxies:** `Exp B` uses ERA5 reanalysis (`weather_is_archive_proxy=True`) rather than historical NWP forecast vintages; `Exp A` assumes `0h` OpenAQ and FIRMS `N20` readings are available without real-time publication delay (a `1h-2h` delay reduces skill from `+15.9%` to `+7.5% / +5.8%`).
- **No CAMS operational baseline in history:** Historical operational CAMS vintages were unavailable (`n=0`), so CAMS comparison begins only once daily automation accumulates live forecasts.
- **Uncalibrated intervals:** Raw LightGBM quantile intervals (`q10-q90`) achieve ~66-67% coverage on severe post-monsoon spikes instead of 80%; conformal calibration should be considered before production deployment.
