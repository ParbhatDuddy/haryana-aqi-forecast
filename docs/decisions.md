# Engineering & ML Design Decisions (`docs/decisions.md`)

This document captures the core architectural, data-quality, and modeling trade-offs made in `haryana-aqi-forecast` so they can be defended clearly in technical reviews and interviews.

---

## 1. Why LightGBM Quantile Regression Instead of Deep Learning (LSTM/Transformer)?
- **Tabular & Missing-Value Efficiency:** Ground PM2.5 has irregular outages (including a 242h CPCB outage in Jan 2026) and mixed missingness across lags, neighbor stations, and ERA5 boundary layer height. LightGBM handles `NaN` natively without silent imputation or forward-filling.
- **Zero-Cost CPU Training:** Training 3 quantile boosters (`q10, q50, q90`) across 500k rows runs in ~1.5 minutes on standard CPU runners (GitHub Actions `ubuntu-latest`), enabling automated weekly retraining at \$0 cost.
- **Probabilistic Uncertainty:** Optimizing pinball loss for `q10`, `q50`, and `q90` directly produces prediction intervals without parametric Gaussian assumptions (which fail badly on right-skewed PM2.5).

## 2. Why a Shared Multi-Station, Direct Multi-Horizon Model?
- **Data Pooling Across Shorter-History Stations:** Three Haryana HSPCB stations (`10910`, `6963`, `6972`) only have ~1.2 years of history. Pooling all 7 CPCB stations into one model with `location_id` as a categorical feature lets shorter-history stations borrow seasonal/diurnal dynamics from longer-history NCR/Chandigarh stations.
- **Direct `horizon_hours` Conditioning vs Recursive Rollout:** Recursive `1h -> 72h` rollout compounds errors and requires forecasting every exogenous lag. Passing `horizon_hours` directly avoids error accumulation and predicts any `h in 1..72` cleanly.
- **Known Trade-off:** A shared `1h..72h` tree underweights `pm25_lag_0h` at `h=1h` (`MAE 19.02` vs `Persistence 17.03`), documented honestly in `docs/evaluation_results.md`.

## 3. Why Static Dashboard + GitHub `data` Branch Instead of a Live Backend?
- **\$0 Cost & Zero Cold Starts:** Hosting a static React + TypeScript + Vite + Tailwind + Leaflet app on GitHub Pages (reading `forecast_latest.json` from a dedicated `data` branch) costs \$0, scales effortlessly, and never suffers free-tier server sleep/cold starts.
- **Decoupled Compute:** Heavy ingestion and LightGBM inference run once daily in GitHub Actions with staleness (`<= 24h`) and payload-size (`<= 5 MB`) guards.

## 4. Point-in-Time Leakage & Data-Quality Choices
- **No Historical CAMS Substitution for Future Targets:** Even though Open-Meteo's historical CAMS endpoint covers past dates, substituting retrospective CAMS reanalysis for `target_time_utc > issue_time_utc` is future leakage. `cams_*_at_target` is strictly `NULL` (`'unavailable'`) unless an `operational_forecast` with `retrieved_at_utc <= issue_time_utc` exists.
- **Explicit ERA5 Weather Proxy Separation (`Exp A` vs `Exp B`):** Because historical NWP forecast vintages were unavailable, `Exp B` (using ERA5 archive at `t+h`) is kept strictly separate from `Exp A` (core research candidate without ERA5) and tagged `weather_is_archive_proxy = True`.
- **`VIIRS_NOAA20 (N20)` Only for FIRMS:** Phase 2 EDA discovered that `VIIRS_SNPP (N)` NRT stopped after `2026-11-02`. Mixing `N + N20` creates an artificial 50% drop during Nov 2026, so Phase 3+ uses `N20` exclusively and sets fire features to `NULL` (not `0`) when `N20` is inactive.
- **Preserving `:30Z` CPCB vs `:00Z` AirNow Semantics:** Raw timestamps are never silently shifted; CPCB `:30Z` observations align with `:00Z` weather at `canonical_timestamp_utc - 30m`, and AirNow `8118` (`:00Z`/integer-rounded/PM2.5-only) is restricted to a supporting spatial feature rather than a primary target.
- **`>= 72h` Purged Expanding-Window Validation:** Every CV fold and the untouched Oct–Dec 2026 holdout enforces `target_time_utc <= train_end_utc` and a 72-hour embargo before `eval_start_utc` so multi-horizon labels never leak across boundaries.
