# Verified Data Source API Specifications

This document records verified endpoints, authentication, rate limits, units, and subtle deviations discovered against official documentation before writing ingestion or discovery code.

## 1. OpenAQ API v3

- **Base URL:** `https://api.openaq.org/v3`
- **Authentication:** Mandatory `X-API-Key` HTTP header on every request (`401 Unauthorized` without a valid key). Free keys are registered at <https://explore.openaq.org/register>.
- **Free-Tier Rate Limits:** `60` requests/minute and `2,000` requests/hour.
- **Rate-Limit Headers:** `x-ratelimit-limit`, `x-ratelimit-used`, `x-ratelimit-remaining`, `x-ratelimit-reset` (seconds until reset). HTTP `429` indicates rate-limit exceeded.
- **Discovery Flow:**
  1. `GET /v3/locations?coordinates={lat},{lon}&radius={meters}&parameters_id=2&limit=1000&page=1`
     - `radius` maximum is **`25000` meters (25 km)**.
     - `parameters_id=2` corresponds to `pm25` ($\mu\text{g/m}^3$).
     - Returns location metadata including `coordinates`, `owner`, `provider`, `isMobile`, `isMonitor`, `datetimeFirst`, `datetimeLast`, and all `sensors` (allowing us to record all co-located pollutants).
  2. `GET /v3/sensors/{sensors_id}/hours?datetime_from=...&datetime_to=...&limit=1000&page=1`
     - Recommended precomputed hourly average endpoint (lower timeout risk than `/measurements/hourly`).
     - Supports ISO-8601 UTC strings in `datetime_from` / `datetime_to`; max `limit=1000`.
- **Timestamp Convention:** OpenAQ uses an **exclusive period-ending** convention (`datetimeFrom` to `datetimeTo` in UTC and local): an hourly timestamp ending at `03:00Z` covers `02:00Z`–`02:59Z`. All internal timestamps are stored in `UTC` and converted to `Asia/Kolkata` (`IST`) strictly for display.

## 2. Open-Meteo (Keyless Non-Commercial Free Tier)

- **Authentication:** None required for non-commercial use.
- **Rate Limits:** `600` calls/minute, `5,000` calls/hour, `10,000` calls/day, `300,000` calls/month.
- **Endpoints:**
  1. **Historical Weather Archive:** `https://archive-api.open-meteo.com/v1/archive`
     - Backed by ECMWF ERA5 / ERA5-Land reanalysis (1940–present).
     - Confirmed hourly variables available: `temperature_2m`, `relative_humidity_2m`, `surface_pressure` (`hPa`), `precipitation` (`mm`), `wind_speed_10m` (defaults to `km/h`; pass `wind_speed_unit=ms` for `m/s`), `wind_direction_10m` (`°`), and `boundary_layer_height` (`m`).
  2. **Operational Weather Forecast:** `https://api.open-meteo.com/v1/forecast`
     - Used at inference time for future meteorological features (`h = 1..72`), avoiding target-window weather leakage.
  3. **Air Quality / CAMS Baseline:** `https://air-quality-api.open-meteo.com/v1/air-quality`
     - Powered by Copernicus Atmosphere Monitoring Service (CAMS).
     - Hourly variables: `pm2_5`, `pm10`, `nitrogen_dioxide`, `ozone`, etc.
     - **Verified Caveat:** Unlike ERA5 weather history, the CAMS air-quality archive on Open-Meteo retains archived forecasts starting roughly from **2022 onward** (shorter historical depth than ERA5).
- **Timezone Default:** `GMT` / `UTC` (`timezone=UTC` passed explicitly).

## 3. NASA FIRMS Area CSV API

- **Base URL:** `https://firms.modaps.eosdis.nasa.gov/api/area/csv/[MAP_KEY]/[SOURCE]/[AREA]/[DAY_RANGE]/[DATE]`
- **Authentication:** Free `MAP_KEY` registered at <https://firms.modaps.eosdis.nasa.gov/api/map_key/>.
- **Rate Limit:** `5,000` transactions per 10-minute rolling window.
- **Verified Difference vs Initial Assumptions:**
  - **`DAY_RANGE` is capped at `1` to `5` days per API call** (not multi-week blocks). Historical backfills must chunk requests into `<= 5`-day intervals.
- **Products & Availability:**
  - **Historical Archive (Standard Processing, SP):** `VIIRS_SNPP_SP` (from `2012-01-20`) and `VIIRS_NOAA20_SP` (from `2020-01-01`). SP is science-quality reprocessed data with multi-month latency.
  - **Recent / Operational (Near Real-Time, NRT):** `VIIRS_SNPP_NRT` and `VIIRS_NOAA20_NRT` for recent days not yet published in SP.
  - Use `/api/data_availability/csv/[MAP_KEY]/[SOURCE]` to verify exact SP/NRT date boundaries dynamically during backfill.

## 4. Official CPCB India PM2.5 AQI Breakpoints

Source: Central Pollution Control Board (CPCB) National Air Quality Index table for 24-hourly average $\text{PM}_{2.5}$ ($\mu\text{g/m}^3$):

| AQI Category | AQI Range | CPCB 24h $\text{PM}_{2.5}$ ($\mu\text{g/m}^3$) |
| :--- | :--- | :--- |
| Good | 0 – 50 | 0 – 30 |
| Satisfactory | 51 – 100 | 31 – 60 |
| Moderately Polluted | 101 – 200 | 61 – 90 |
| Poor | 201 – 300 | 91 – 120 |
| Very Poor | 301 – 400 | 121 – 250 |
| Severe | 401 – 500 | > 250 |

*Note:* Official CPCB AQI is defined over 24-hour running averages across multiple criteria pollutants; hourly forecast mappings in this project clearly indicate indicative hourly $\text{PM}_{2.5}$ sub-index categories.
