# haryana-aqi-forecast

End-to-end, \$0-cost hourly $\text{PM}_{2.5}$ forecasting (24h / 48h / 72h horizons with uncertainty intervals) for selected air-quality monitoring stations across **Haryana, Chandigarh, and Delhi-NCR**, explicitly combining meteorological features, neighbor-station context, and **NASA FIRMS** satellite active-fire detections (crop residue / stubble burning).

> **Disclaimer:** This is an **informational portfolio project**, **NOT an official AQI source** or public health advisory system. Always consult official agencies such as [CPCB](https://airquality.cpcb.gov.in/) or SAFAR for authoritative air quality alerts.

---

## Project Status

- **Current Stage:** Phase 0 — Repository scaffolding, verified API specifications, and OpenAQ v3 station coverage discovery.
- **Target Region (18 cities + 25 km surrounding buffers):** Ambala, Panchkula, Chandigarh, Yamunanagar, Kurukshetra, Kaithal, Karnal, Jind, Hisar, Sirsa, Panipat, Sonipat, Rohtak, Gurugram, Faridabad, Delhi, Noida, and Ghaziabad.

## Quickstart (Local Development)

### 1. Prerequisites

- Python `3.15` (existing installation used with project-local `.venv`)
- [`uv`](https://docs.astral.sh/uv/) package manager (`python -m uv` or `uv` on `PATH`)
- Git

### 2. Install Dependencies

```bash
python -m uv sync --dev --no-build
python -m uv run pre-commit install
```

### 3. Configure Free API Keys

Copy `.env.example` to `.env` (`.env` is gitignored — never commit secrets):

```bash
cp .env.example .env
```

Obtain your two free keys:
1. **OpenAQ API v3 Key (`OPENAQ_API_KEY`):**
   - Register for a free account at <https://explore.openaq.org/register>.
   - Copy your API key from your OpenAQ account settings into `.env`.
2. **NASA FIRMS `MAP_KEY` (`FIRMS_MAP_KEY`):**
   - Request a free `MAP_KEY` at <https://firms.modaps.eosdis.nasa.gov/api/map_key/>.
   - Copy the emailed key into `.env` (used starting in Phase 1).

Open-Meteo requires **no API key**.

### 4. Run Quality Checks (Offline, No Network/Keys Required)

```bash
python -m uv run ruff check .
python -m uv run ruff format --check .
python -m uv run python -m pyright
python -m uv run pytest
```

*(On Unix/Git Bash with GNU `make`, you can also run `make check`.)*

### 5. Run Phase 0 OpenAQ Coverage Discovery

Once `OPENAQ_API_KEY` is placed in `.env`:

```bash
python -m uv run haryana-aqi discover-coverage
```

This caches raw OpenAQ responses under `data/raw/openaq_discovery/`, evaluates PM2.5 sensor spans, monthly missingness, outage durations, and basic data-quality flags (stuck sensors and impossible spikes), and outputs `docs/coverage_report.md` and `docs/coverage_summary.json` with 4–8 recommended stations.

---

## Data Sources & Attribution

- **OpenAQ API v3** (<https://openaq.org/>) and its underlying air quality monitoring providers (including CPCB and state pollution control boards such as HSPCB, DPCC, UPPCB, and CPCC).
- **Open-Meteo** (<https://open-meteo.com/>) — Historical ERA5 reanalysis weather, operational weather forecasts, and Copernicus Atmosphere Monitoring Service (**CAMS**) air-quality forecasts.
- **NASA FIRMS** (<https://firms.modaps.eosdis.nasa.gov/>) — VIIRS Suomi-NPP and NOAA-20 active fire / thermal anomaly detections.

## Architecture & Phase Roadmap

1. **Phase 0:** Repo setup, verified API specs, and OpenAQ station coverage discovery
2. **Phase 1:** Idempotent ingestion clients (OpenAQ, Open-Meteo, NASA FIRMS) + Parquet/DuckDB + Pandera/Pydantic validation
3. **Phase 2:** Reproducible EDA (cycles, Oct–Nov stubble season, Diwali spikes, upwind fire lag analysis)
4. **Phase 3:** Leakage-safe feature engineering & leakage audit
5. **Phase 4:** Baselines (persistence, yesterday, climatology, CAMS) & LightGBM quantile models
6. **Phase 5:** Rolling-origin backtesting, CPCB category accuracy, fire/neighbor ablations & limitations
7. **Phase 6:** MLflow experiment tracking & one-command artifact reproduction
8. **Phase 7:** GitHub Actions automated daily inference & weekly gated retraining
9. **Phase 8:** Static React + TypeScript + Tailwind + Leaflet dashboard
10. **Phase 9–10:** Optional local FastAPI server, interview trade-off docs (`docs/decisions.md`), and final polish

## License

[MIT](LICENSE)
