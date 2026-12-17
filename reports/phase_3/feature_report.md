# Phase 3 — Feature Engineering & Quality Summary

Generated (UTC): `2026-12-17T15:04:32Z`
Output Parquet: `data\features\pm25_features.parquet`
Total Rows: `500,242` | Usable Target Rows: `500,242`
Target Stations: `[6963, 6972, 10485, 10910, 10921, 233415, 3410004]`
Horizons (hours): `[1, 6, 12, 24, 48, 72]`
Schema Columns: `69` | `allow_archive_future_weather`: `True`
Issue Time Span (UTC): `2025-02-18T20:30:00Z` to `2026-12-17T10:30:00Z`

## 1. Provenance Breakdown

### 1.1 Future Weather Source
| Source | Row Count |
|---|---:|
| era5_archive_proxy | 500,242 |

### 1.2 CAMS Target Source
| Source Mode | Row Count |
|---|---:|
| unavailable | 500,242 |

- `firms_n20_active = TRUE`: `500,228` / `500,242` rows.

## 2. Feature Schema & Null Audit

| Column | Dtype | Group | Units | Null Count | Null % | Missing Policy | Leakage Rule |
|---|---|---|---|---:|---:|---|---|
| `location_id` | `BIGINT` | key | id | 0 | 0.00% | never_null | target station id |
| `issue_time_utc` | `TIMESTAMPTZ` | key | UTC | 0 | 0.00% | never_null | strict point-in-time cutoff |
| `horizon_hours` | `BIGINT` | key | hours | 0 | 0.00% | never_null | forecast lead in {1,6,12,24,48,72} |
| `target_time_utc` | `TIMESTAMPTZ` | key | UTC | 0 | 0.00% | never_null | issue_time_utc + horizon_hours |
| `target_pm25_clean` | `DOUBLE` | label | ug/m3 | 0 | 0.00% | filtered_usable_only | label only; never used as feature |
| `target_is_usable` | `BOOLEAN` | label | bool | 0 | 0.00% | never_null | label validity flag |
| `pm25_lag_0h` | `DOUBLE` | pm25_lag | ug/m3 | 38,406 | 7.68% | nullable_if_unusable | <= issue_time_utc |
| `pm25_lag_1h` | `DOUBLE` | pm25_lag | ug/m3 | 40,165 | 8.03% | nullable_if_unusable | <= issue_time_utc - 1h |
| `pm25_lag_2h` | `DOUBLE` | pm25_lag | ug/m3 | 41,335 | 8.26% | nullable_if_unusable | <= issue_time_utc - 2h |
| `pm25_lag_3h` | `DOUBLE` | pm25_lag | ug/m3 | 42,446 | 8.49% | nullable_if_unusable | <= issue_time_utc - 3h |
| `pm25_lag_6h` | `DOUBLE` | pm25_lag | ug/m3 | 45,064 | 9.01% | nullable_if_unusable | <= issue_time_utc - 6h |
| `pm25_lag_12h` | `DOUBLE` | pm25_lag | ug/m3 | 48,286 | 9.65% | nullable_if_unusable | <= issue_time_utc - 12h |
| `pm25_lag_24h` | `DOUBLE` | pm25_lag | ug/m3 | 51,802 | 10.36% | nullable_if_unusable | <= issue_time_utc - 24h |
| `pm25_lag_48h` | `DOUBLE` | pm25_lag | ug/m3 | 56,467 | 11.29% | nullable_if_unusable | <= issue_time_utc - 48h |
| `pm25_lag_168h` | `DOUBLE` | pm25_lag | ug/m3 | 67,391 | 13.47% | nullable_if_unusable | <= issue_time_utc - 168h |
| `pm25_roll_mean_24h` | `DOUBLE` | pm25_rolling | ug/m3 | 5,972 | 1.19% | nullable_if_all_missing | window [t-23h, t] |
| `pm25_roll_std_24h` | `DOUBLE` | pm25_rolling | ug/m3 | 6,956 | 1.39% | nullable_if_lt_2_obs | window [t-23h, t] |
| `pm25_roll_max_24h` | `DOUBLE` | pm25_rolling | ug/m3 | 5,972 | 1.19% | nullable_if_all_missing | window [t-23h, t] |
| `pm25_roll_mean_168h` | `DOUBLE` | pm25_rolling | ug/m3 | 1,318 | 0.26% | nullable_if_all_missing | window [t-167h, t] |
| `pm25_usable_frac_24h` | `DOUBLE` | pm25_rolling | ratio [0,1] | 0 | 0.00% | 0_to_1 | window [t-23h, t] |
| `target_hour_ist` | `INT` | calendar | hour [0..23] | 0 | 0.00% | never_null | deterministic from target_time_utc |
| `target_hour_sin` | `DOUBLE` | calendar | unitless | 0 | 0.00% | never_null | sin(2*pi*hour_ist/24) |
| `target_hour_cos` | `DOUBLE` | calendar | unitless | 0 | 0.00% | never_null | cos(2*pi*hour_ist/24) |
| `target_dow_ist` | `INT` | calendar | ISO [1..7] | 0 | 0.00% | never_null | deterministic from target_time_utc |
| `target_is_weekend` | `BOOLEAN` | calendar | bool | 0 | 0.00% | never_null | Sat/Sun IST |
| `target_month_ist` | `INT` | calendar | month [1..12] | 0 | 0.00% | never_null | deterministic from target_time_utc |
| `target_season_ist` | `VARCHAR` | calendar | category | 0 | 0.00% | never_null | DJF/MAM/JJAS/ON |
| `issue_temp_2m_c` | `DOUBLE` | weather_issue | degC | 0 | 0.00% | nullable_if_missing | archive weather at issue - 30m |
| `issue_rh_2m_pct` | `DOUBLE` | weather_issue | % | 0 | 0.00% | nullable_if_missing | archive weather at issue - 30m |
| `issue_pressure_hpa` | `DOUBLE` | weather_issue | hPa | 0 | 0.00% | nullable_if_missing | archive weather at issue - 30m |
| `issue_precip_mm` | `DOUBLE` | weather_issue | mm | 0 | 0.00% | nullable_if_missing | archive weather at issue - 30m |
| `issue_wind_speed_10m_ms` | `DOUBLE` | weather_issue | m/s | 0 | 0.00% | nullable_if_missing | archive weather at issue - 30m |
| `issue_wind_u_10m_ms` | `DOUBLE` | weather_issue | m/s | 0 | 0.00% | nullable_if_missing | -ws * sin(dir_from); +E |
| `issue_wind_v_10m_ms` | `DOUBLE` | weather_issue | m/s | 0 | 0.00% | nullable_if_missing | -ws * cos(dir_from); +N |
| `issue_blh_m` | `DOUBLE` | weather_issue | m | 0 | 0.00% | nullable_if_missing | ERA5 BLH at issue - 30m |
| `issue_ventilation_m2_s` | `DOUBLE` | weather_issue | m2/s | 0 | 0.00% | nullable_if_blh_null | ws * blh at issue - 30m |
| `target_temp_2m_c` | `DOUBLE` | weather_target | degC | 0 | 0.00% | nullable_if_unavailable | op forecast <= issue else archive proxy |
| `target_rh_2m_pct` | `DOUBLE` | weather_target | % | 0 | 0.00% | nullable_if_unavailable | op forecast <= issue else archive proxy |
| `target_pressure_hpa` | `DOUBLE` | weather_target | hPa | 0 | 0.00% | nullable_if_unavailable | op forecast <= issue else archive proxy |
| `target_precip_mm` | `DOUBLE` | weather_target | mm | 0 | 0.00% | nullable_if_unavailable | op forecast <= issue else archive proxy |
| `target_wind_speed_10m_ms` | `DOUBLE` | weather_target | m/s | 0 | 0.00% | nullable_if_unavailable | op forecast <= issue else archive proxy |
| `target_wind_u_10m_ms` | `DOUBLE` | weather_target | m/s | 0 | 0.00% | nullable_if_unavailable | -ws * sin(dir_from); +E |
| `target_wind_v_10m_ms` | `DOUBLE` | weather_target | m/s | 0 | 0.00% | nullable_if_unavailable | -ws * cos(dir_from); +N |
| `target_blh_m` | `DOUBLE` | weather_target | m | 0 | 0.00% | nullable_if_unavailable | op forecast <= issue else archive proxy |
| `target_ventilation_m2_s` | `DOUBLE` | weather_target | m2/s | 0 | 0.00% | nullable_if_blh_null | target ws * blh |
| `weather_future_source` | `VARCHAR` | provenance | enum | 0 | 0.00% | never_null | operational_forecast | era5_archive_proxy | unavailable |
| `weather_is_archive_proxy` | `BOOLEAN` | provenance | bool | 0 | 0.00% | never_null | TRUE when ERA5 archive approximates future NWP |
| `neighbor_mean_pm25_0h` | `DOUBLE` | spatial | ug/m3 | 1,146 | 0.23% | nullable_if_none_usable | other stations at <= issue_time_utc |
| `neighbor_usable_count_0h` | `BIGINT` | spatial | count | 0 | 0.00% | never_null | other stations usable at issue_time_utc |
| `neighbor_mean_pm25_24h` | `DOUBLE` | spatial | ug/m3 | 2,238 | 0.45% | nullable_if_none_usable | other stations at issue_time_utc - 24h |
| `supporting_8118_pm25_0h` | `DOUBLE` | spatial | ug/m3 | 34,910 | 6.98% | nullable_if_unusable | AirNow 8118 at issue_time_utc (feature only) |
| `firms_n20_active` | `BOOLEAN` | fire | bool | 0 | 0.00% | never_null | TRUE when N20 feed covers [t-72h, t] |
| `fire_count_150km_24h` | `BIGINT` | fire | count | 14 | 0.00% | null_if_n20_inactive | N20 acq <= issue_time_utc & > issue - 24h |
| `fire_frp_150km_24h` | `DOUBLE` | fire | MW | 14 | 0.00% | null_if_n20_inactive | N20 acq <= issue_time_utc & > issue - 24h |
| `fire_count_300km_24h` | `BIGINT` | fire | count | 14 | 0.00% | null_if_n20_inactive | N20 acq <= issue_time_utc & > issue - 24h |
| `fire_frp_300km_24h` | `DOUBLE` | fire | MW | 14 | 0.00% | null_if_n20_inactive | N20 acq <= issue_time_utc & > issue - 24h |
| `fire_count_300km_72h` | `BIGINT` | fire | count | 14 | 0.00% | null_if_n20_inactive | N20 acq <= issue_time_utc & > issue - 72h |
| `fire_frp_300km_72h` | `DOUBLE` | fire | MW | 14 | 0.00% | null_if_n20_inactive | N20 acq <= issue_time_utc & > issue - 72h |
| `upwind_fire_count_300km_24h` | `BIGINT` | fire | count | 14 | 0.00% | null_if_n20_inactive_or_wind_null | N20 upwind +-45deg of wind FROM at issue |
| `upwind_fire_frp_300km_24h` | `DOUBLE` | fire | MW | 14 | 0.00% | null_if_n20_inactive_or_wind_null | N20 upwind +-45deg of wind FROM at issue |
| `upwind_fire_count_300km_72h` | `BIGINT` | fire | count | 14 | 0.00% | null_if_n20_inactive_or_wind_null | N20 upwind +-45deg of wind FROM at issue |
| `upwind_fire_frp_300km_72h` | `DOUBLE` | fire | MW | 14 | 0.00% | null_if_n20_inactive_or_wind_null | N20 upwind +-45deg of wind FROM at issue |
| `cams_pm25_at_issue` | `DOUBLE` | cams | ug/m3 | 0 | 0.00% | nullable_if_missing | deduped CAMS at issue - 30m |
| `cams_pm25_at_target` | `DOUBLE` | cams | ug/m3 | 500,242 | 100.00% | null_if_op_unavailable | operational CAMS (retrieved <= issue) at target - 30m |
| `cams_pm10_at_target` | `DOUBLE` | cams | ug/m3 | 500,242 | 100.00% | null_if_op_unavailable | operational CAMS (retrieved <= issue) at target - 30m |
| `cams_no2_at_target` | `DOUBLE` | cams | ug/m3 | 500,242 | 100.00% | null_if_op_unavailable | operational CAMS (retrieved <= issue) at target - 30m |
| `cams_o3_at_target` | `DOUBLE` | cams | ug/m3 | 500,242 | 100.00% | null_if_op_unavailable | operational CAMS (retrieved <= issue) at target - 30m |
| `cams_source_mode` | `VARCHAR` | provenance | enum | 0 | 0.00% | never_null | operational_forecast | unavailable |
| `cams_retrieved_at_utc` | `TIMESTAMPTZ` | provenance | UTC | 500,242 | 100.00% | null_if_unavailable | operational CAMS vintage <= issue_time_utc |
