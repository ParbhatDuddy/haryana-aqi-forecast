# haryana-aqi-forecast

End-to-end, \$0-cost hourly $\text{PM}_{2.5}$ forecasting (1h–72h horizons with `[q10, q90]` uncertainty intervals and Indian CPCB AQI categories) across **7 core CPCB stations in Haryana, Chandigarh, and Delhi-NCR**, combining ground PM2.5 lags, spatial neighbors, and **NASA FIRMS** `VIIRS_NOAA20` active-fire features.

> **Disclaimer:** This is an **informational portfolio project**, **NOT an official AQI source** or public health advisory system. Hourly PM2.5 predictions use CPCB 24-hour breakpoints strictly as indicative categories. Always consult [CPCB](https://airquality.cpcb.gov.in/) or SAFAR for official air-quality guidance.

- **Live Dashboard (GitHub Pages after deploy):** `https://parbhatduddy.github.io/haryana-aqi-forecast/`
- **Detailed Evaluation & Limitations:** [`docs/evaluation_results.md`](docs/evaluation_results.md)
- **Leakage Audit:** [`docs/leakage_audit.md`](docs/leakage_audit.md)
- **Engineering Decisions:** [`docs/decisions.md`](docs/decisions.md)

---

## Problem & Why It Matters

Northern India (Haryana, Chandigarh, and Delhi-NCR) experiences severe seasonal $\text{PM}_{2.5}$ spikes every **October–November** (post-monsoon paddy stubble burning + Diwali fireworks) and **December–February** (winter boundary-layer inversions). Reliable 24–72 hour probabilistic forecasts with honest uncertainty intervals help citizens and researchers anticipate multi-day air-quality episodes rather than reacting only to current-hour readings.

## Architecture

```mermaid
flowchart LR
  OAQ["OpenAQ v3 API (CPCB / AirNow)"] --> ING["Phase 1 Ingestion & QC (Parquet + DuckDB)"]
  OM["Open-Meteo (ERA5 / CAMS / Forecast)"] --> ING
  FIRMS["NASA FIRMS (VIIRS_NOAA20 SP/NRT)"] --> ING
  ING --> FEAT["Phase 3 Leakage-Safe Features (69 cols)"]
  FEAT --> TRAIN["Phase 4-5 LightGBM Quantiles (q10/q50/q90)"]
  TRAIN --> MLF["Phase 6 MLflow File Store (mlruns/)"]
  ING --> GHA["Phase 7 Daily GitHub Action (06:45 IST)"]
  TRAIN --> GHA
  GHA --> DATA["data branch (forecast_latest.json / scorecard.json)"]
  DATA --> UI["Phase 8 Static React + Vite + Leaflet Dashboard"]
```

## Honest Holdout Results (`2026-10-15` to `2026-12-17` UTC, `n = 51,805`)

Evaluated after a **72-hour purge/embargo** following `2026-10-11 23:30Z` across all 7 CPCB `core_target` stations (`6963, 6972, 10485, 10910, 10921, 233415, 3410004`; AirNow `8118` excluded as target):

| Model / Experiment | MAE (`ug/m3`) | RMSE (`ug/m3`) | 80% Cov | Skill vs Persistence | CPCB Exact Acc | CPCB +/-1 Acc |
|---|---:|---:|---:|---:|---:|---:|
| `baseline:persistence` (`n=46,468`) | 43.66 | 72.35 | 0.010 | - | 46.7% | 81.8% |
| `baseline:same_hour_yesterday` (`n=45,130`) | 45.69 | 72.63 | 0.007 | - | - | - |
| `baseline:climatology` (`n=51,805`) | 54.20 | 81.10 | 0.686 | - | - | - |
| `baseline:cams_operational` | N/A (`n=0`) | - | - | - | - | - |
| **`exp_a_core_research` (Production Candidate)** | **36.70** | **59.57** | **0.673** | **+15.9%** | **47.4%** | **86.0%** |
| `exp_b_weather_proxy` (ERA5 archive proxy) | 36.08 | 58.29 | 0.655 | +17.3% | 48.2% | 87.3% |
| `sens_c3_no_firms` (Ablation: no FIRMS) | 36.97 | 59.86 | 0.667 | +15.3% | - | - |
| `sens_c5_no_neighbors` (Ablation: no spatial) | 36.63 | 59.34 | 0.673 | +16.1% | - | - |
| `sens_c1_no_lag_0h` (`1h` telemetry delay) | 40.40 | 63.07 | 0.642 | +7.5% | - | - |
| `sens_c2_delay_2h` (`2h` telemetry delay) | 41.12 | 63.85 | 0.645 | +5.8% | - | - |

> **Key Honest Finding:** At `h=1h`, `Persistence` (`MAE = 17.03`) outperforms the shared multi-horizon `Exp A` (`19.02`), whereas for `h=6..72h`, `Exp A` outperforms `Persistence` by **`+7.6%` to `+31.6%`**.

## Data Sources & Attribution

- **OpenAQ API v3** (<https://openaq.org/>) and its underlying monitoring providers: **CPCB**, **IMD**, **HSPCB**, **DPCC**, **CPCC**, and **AirNow** (`8118` supporting historical only).
- **Open-Meteo** (<https://open-meteo.com/>): Historical ERA5 reanalysis weather, operational weather forecasts, and **CAMS** air-quality forecasts.
- **NASA FIRMS** (<https://firms.modaps.eosdis.nasa.gov/>): `VIIRS_NOAA20` active-fire detections (`SP` archive & `NRT`).
- **OpenStreetMap** contributors via Leaflet map tiles.

## How to Run Locally

```powershell
# 1. Install dependencies (Python 3.15 + prebuilt wheels only)
uv sync --dev --no-build

# 2. Configure API keys in .env (gitignored; never commit)
copy .env.example .env

# 3. Run offline quality checks (no network or keys required)
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
.venv\Scripts\python.exe -m pyright
.venv\Scripts\python.exe -m pytest -v

# 4. Reproduce Phase 3-6 from local DuckDB cache
.venv\Scripts\python.exe scripts/reproduce_all.py

# 5. Generate daily 72h forecast JSON locally
.venv\Scripts\python.exe scripts/run_daily_forecast.py --allow-stale --output-dir data/published
```

## Automation (GitHub Actions)

- **PR / Push CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)):** Runs `ruff`, `pyright`, and mocked offline `pytest` with zero network access.
- **Daily Forecast ([`.github/workflows/daily_forecast.yml`](.github/workflows/daily_forecast.yml)):** Runs daily at `06:45 IST`, ingests latest data, checks staleness (`<= 24h`) and payload size (`<= 5 MB`), publishes `forecast_latest.json`, `scorecard.json`, and `fire_hotspots.json` to the `data` branch, opens an issue on failure, and runs a 60-day inactivity keep-alive.
- **Weekly Retrain ([`.github/workflows/weekly_retrain.yml`](.github/workflows/weekly_retrain.yml)):** Runs every Sunday at `08:00 IST` with a strict metric gate (`should_promote_model`) so worse models are never promoted.
- **Dashboard Deploy ([`.github/workflows/deploy_pages.yml`](.github/workflows/deploy_pages.yml)):** Builds and deploys `dashboard/` to GitHub Pages, reading live JSON from the `data` branch.

## Model Card (`exp_a_core_research`)

- **Model:** Shared multi-station, multi-horizon LightGBM quantile regressors (`q10`, `q50`, `q90`) with monotonic crossing repair.
- **Intended Use:** Informational 1h–72h PM2.5 trend and uncertainty visualization across the 7 approved Haryana/Chandigarh/Delhi-NCR CPCB stations.
- **Out-of-Scope / Not Intended:** Official health advisories, emergency response, or extrapolation to unmonitored cities.
- **Known Failure Modes:**
  1. Under-predicts and under-covers sudden nocturnal Diwali/stubble spikes (`400–900+ ug/m3`), yielding `~67%` empirical 80%-interval coverage (`Severe >=250` recall `18.3%`).
  2. Loses to `Persistence` at `h=1h` (`19.02` vs `17.03`).
  3. Sensitive to `1h–2h` real-time OpenAQ telemetry lag (`+3.7` to `+4.4` MAE degradation).
  4. Karnal (`10910`), Jind (`6963`), and Ballabgarh (`6972`) have ~1.2 years of history (one full annual cycle).

## What I Would Do Next

1. **Dedicated `1h` model or persistence blending** for `h=1..3h` to beat persistence at short leads.
2. **Conformal quantile calibration** (split/rolling conformal prediction) to restore empirical 80% interval coverage during post-monsoon spikes.
3. **Operational NWP & CAMS archive accumulation:** Once daily GitHub Actions accumulate 3+ months of `operational_forecast` vintages, train a leakage-free NWP-augmented model and benchmark directly against CAMS.
4. **Optional FastAPI serving** (`/forecast`, `/health`) if dynamic query filtering is ever needed beyond the static `data` branch JSON.

## License

[MIT](LICENSE)
