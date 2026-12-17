# Phase 3 — Point-in-Time Leakage Audit

Generated (UTC): `2026-12-17T15:04:32Z`
Applies to: `data/features/pm25_features.parquet` (Phase 3 feature dataset).

## 1. Point-in-Time Cutoff (`issue_time_utc`)
- Every training row is uniquely keyed by `(location_id, issue_time_utc, horizon_hours)`.
- All target PM2.5 lags (`0h..168h`), rolling statistics (`24h`, `168h`), and spatial neighbor features use only `openaq_canonical_observations` with `canonical_timestamp_utc <= issue_time_utc` and `is_usable = TRUE`.
- `target_pm25_clean` at `target_time_utc = issue_time_utc + horizon_hours` is strictly a label and never enters any lag, rolling, or spatial feature.
- AirNow `8118` is excluded from target rows and used strictly as a supporting spatial feature (`supporting_8118_pm25_0h`) at `<= issue_time_utc`.

## 2. CAMS Source Overlap & Deduplication
- `open_meteo_cams_air_quality` overlaps on `2026-12-17` between `historical` and `operational_forecast`.
- Phase 3 enforces 1:1 uniqueness per `(location_id, timestamp_utc)` via `ROW_NUMBER()` before joining: `historical` is used only at `issue_weather_time_utc <= issue_time_utc`.
- For `target_time_utc > issue_time_utc`, CAMS features (`cams_*_at_target`) are joined **exclusively** from `source_mode = 'operational_forecast'` with `retrieved_at_utc <= issue_time_utc`. Historical/reanalysis CAMS is **never** substituted for unavailable future operational forecasts (`cams_source_mode = 'unavailable'`, `cams_*_at_target = NULL`, `cams_retrieved_at_utc = NULL`).

## 3. Meteorological Wind Convention & Future Weather Proxy
- Open-Meteo `wind_direction_10m_deg` follows meteorological **wind FROM** convention (`0°=N, 90°=E, 180°=S, 270°=W`).
- Wind is decomposed into `u = -ws * sin(dir_from)` (+Eastward) and `v = -ws * cos(dir_from)` (+Northward); degrees are never arithmetically averaged.
- For future `target_weather_time_utc`, operational NWP forecasts (`retrieved_at_utc <= issue_time_utc`) are used when available (`weather_future_source='operational_forecast'`). In historical backtesting where historical NWP vintages are unavailable, ERA5 archive weather is tagged explicitly as `weather_future_source='era5_archive_proxy'` (`weather_is_archive_proxy=TRUE`) and can be disabled (`allow_archive_future_weather=False`) for strict NWP-only inference or sensitivity.

## 4. NASA FIRMS `VIIRS_NOAA20` Consistency & Cutoff
- Only `VIIRS_NOAA20 (N20)` is used because `VIIRS_SNPP (N)` NRT stops after `2026-11-02`.
- Every detection is bucketed to the **earliest `:30Z` issue time >= `acq_datetime_utc`**, preventing same-bucket future detections from leaking into `issue_time_utc`.
- Missing satellite coverage (`firms_n20_active = FALSE`) or missing wind direction leaves corresponding fire features `NULL` rather than `0`.
