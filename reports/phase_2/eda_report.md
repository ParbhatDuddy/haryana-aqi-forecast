# Phase 2 — Exploratory Data Analysis (EDA) Report

Generated (UTC): `2026-12-17T14:37:01Z`
Informational portfolio analysis of historical PM2.5, meteorology, CAMS, and NASA FIRMS data stored in `data/aqi.duckdb` (not an official AQI source).

## 1. Data Quality and Coverage Analysis

### 1.1 Station-Wise Hourly Coverage & QC Summary

| ID | City | Provider | Role | Span (IST) | Total h | Usable h | Usable % | Missing | Null | Stuck Conf | Invalid | Max Outage (h) |
|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10485 | Delhi | CPCB | core_target | 2025-02-19 to 2026-12-17 | 16,001 | 14,640 | 91.49% | 1,361 | 0 | 0 | 0 | 246 |
| 10910 | Karnal | CPCB | core_target | 2025-10-03 to 2026-12-17 | 10,565 | 9,437 | 89.32% | 1,118 | 8 | 0 | 2 | 242 |
| 233415 | Chandigarh | CPCB | core_target | 2025-02-19 to 2026-12-17 | 16,001 | 14,012 | 87.57% | 1,989 | 0 | 0 | 0 | 242 |
| 10921 | Gurugram | CPCB | core_target | 2025-02-19 to 2026-12-17 | 16,001 | 13,809 | 86.30% | 2,017 | 121 | 54 | 0 | 242 |
| 6972 | Faridabad | CPCB | core_target | 2025-10-04 to 2026-12-17 | 10,544 | 9,036 | 85.70% | 1,495 | 0 | 13 | 0 | 242 |
| 3410004 | Gurugram | CPCB | core_target | 2025-02-19 to 2026-12-17 | 16,001 | 13,665 | 85.40% | 2,312 | 5 | 19 | 0 | 242 |
| 6963 | Jind | CPCB | core_target | 2025-10-01 to 2026-12-17 | 10,615 | 8,939 | 84.21% | 1,667 | 8 | 0 | 1 | 242 |
| 8118 | Delhi | AirNow | supporting_historical | 2023-12-18 to 2026-12-17 | 26,293 | 23,400 | 89.00% | 1,491 | 1,402 | 0 | 0 | 356 |

![Station Coverage](figures/station_coverage.svg)

![Missing Data Heatmap](figures/missing_data_heatmap.svg)

### 1.2 OpenAQ Raw vs Canonical Consistency

| ID | City | Raw Total | Raw `:30Z` | Raw `:00Z` | Stuck Suspect (kept usable) |
|---:|---|---:|---:|---:|---:|
| 10485 | Delhi | 43,979 | 43,979 | 0 | 0 |
| 10910 | Karnal | 28,381 | 28,381 | 0 | 38 |
| 233415 | Chandigarh | 42,001 | 42,001 | 0 | 0 |
| 10921 | Gurugram | 42,034 | 42,034 | 0 | 130 |
| 6972 | Faridabad | 27,339 | 27,339 | 0 | 74 |
| 3410004 | Gurugram | 41,062 | 41,062 | 0 | 8 |
| 6963 | Jind | 26,965 | 26,965 | 0 | 149 |
| 8118 | Delhi | 32,143 | 24,802 | 7,341 | 0 |

### 1.3 Auxiliary Pollutants, Weather, CAMS & FIRMS Coverage

Auxiliary OpenAQ pollutants (`no2`, `pm10`) are available on the 7 CPCB stations (AirNow `8118` is PM2.5-only):

| Location ID | Parameter | Total Rows | Usable Rows | Usable % |
|---:|---|---:|---:|---:|
| 6963 | no2 | 9,025 | 9,025 | 100.00% |
| 6963 | pm10 | 8,992 | 8,987 | 99.94% |
| 6972 | no2 | 9,281 | 9,281 | 100.00% |
| 6972 | pm10 | 9,009 | 9,009 | 100.00% |
| 10485 | no2 | 14,690 | 14,690 | 100.00% |
| 10485 | pm10 | 14,649 | 14,633 | 99.89% |
| 10910 | no2 | 9,490 | 9,490 | 100.00% |
| 10910 | pm10 | 9,444 | 9,432 | 99.87% |
| 10921 | no2 | 14,079 | 13,949 | 99.08% |
| 10921 | pm10 | 13,971 | 13,888 | 99.41% |
| 233415 | no2 | 13,961 | 13,961 | 100.00% |
| 233415 | pm10 | 14,028 | 14,028 | 100.00% |
| 3410004 | no2 | 13,692 | 13,688 | 99.97% |
| 3410004 | pm10 | 13,681 | 13,672 | 99.93% |

- **open_meteo_archive_weather**: 8 stations, 210,432 rows, span `2023-12-18 00:00Z` to `2026-12-17 23:00Z`, nulls: `temperature_2m_c=0, relative_humidity_2m_pct=0, surface_pressure_hpa=0, precipitation_mm=0, wind_speed_10m_ms=0, wind_direction_10m_deg=0, boundary_layer_height_m=34944`.
- **open_meteo_cams_air_quality**: 8 stations, 211,392 rows, span `2023-12-18 00:00Z` to `2026-12-21 23:00Z`, nulls: `pm2_5_ug_m3=0, pm10_ug_m3=0, nitrogen_dioxide_ug_m3=0, ozone_ug_m3=0`.

| FIRMS Tier | Satellite | Detections | Matched NRT | Min Acq (UTC) | Max Acq (UTC) | Active Days | Mean FRP (MW) | Max FRP (MW) |
|---|---|---:|---:|---|---|---:|---:|---:|
| NRT | N | 7,166 | 0 | 2026-10-01 08:33Z | 2026-11-02 08:34Z | 33 | 4.93 | 57.94 |
| NRT | N20 | 18,995 | 0 | 2026-10-01 07:14Z | 2026-12-17 08:09Z | 78 | 5.04 | 128.39 |
| SP | N | 200,643 | 0 | 2023-12-18 08:08Z | 2026-09-30 21:17Z | 960 | 5.62 | 252.17 |
| SP | N20 | 210,934 | 0 | 2023-12-18 07:18Z | 2026-09-30 21:36Z | 998 | 5.59 | 257.15 |

## 2. Temporal PM2.5 Analysis (Usable Observations Only)

### 2.1 Station-Wise PM2.5 Distributions (`ug/m3`)

| ID | City | n (usable) | Mean | Std | P10 | P25 | Median | P75 | P90 | P95 | P99 | Max | Hours >=250 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6963 | Jind | 8,939 | 78.4 | 60.1 | 26.7 | 45.0 | 69.0 | 92.9 | 131.0 | 166.0 | 299.6 | 974.0 | 149 |
| 6972 | Faridabad | 9,036 | 81.7 | 61.4 | 23.9 | 39.6 | 69.0 | 104.0 | 148.0 | 192.0 | 306.6 | 856.0 | 207 |
| 10485 | Delhi | 14,640 | 92.5 | 87.6 | 21.0 | 35.0 | 62.3 | 121.0 | 201.0 | 271.0 | 432.0 | 696.0 | 900 |
| 10910 | Karnal | 9,437 | 68.7 | 55.5 | 20.6 | 35.0 | 58.8 | 88.5 | 121.0 | 149.0 | 259.6 | 998.0 | 106 |
| 10921 | Gurugram | 13,809 | 70.9 | 66.5 | 16.0 | 28.1 | 50.8 | 92.8 | 151.0 | 200.0 | 304.0 | 984.0 | 350 |
| 233415 | Chandigarh | 14,012 | 36.4 | 30.5 | 9.8 | 16.5 | 27.8 | 48.0 | 72.5 | 92.5 | 139.0 | 746.0 | 15 |
| 3410004 | Gurugram | 13,665 | 54.1 | 57.0 | 11.5 | 20.4 | 38.4 | 68.0 | 112.0 | 150.0 | 273.4 | 919.0 | 178 |
| 8118 | Delhi | 23,400 | 96.9 | 89.9 | 22.0 | 34.0 | 63.0 | 132.0 | 226.0 | 279.0 | 396.0 | 1000.0 | 1,767 |

![PM2.5 Distributions](figures/pm25_distributions.svg)

![Diurnal Cycle](figures/diurnal_cycle.svg)

![Seasonal Trends](figures/seasonal_trends.svg)

### 2.2 Seasonal Breakdown (`ug/m3`)

| ID | Season | n (usable) | Mean | Median | P90 | Hours >=250 |
|---:|---|---:|---:|---:|---:|---:|
| 6963 | Monsoon (JJAS) | 2,547 | 59.9 | 55.9 | 91.0 | 25 |
| 6963 | Post-Monsoon (ON) | 2,462 | 101.4 | 87.3 | 177.0 | 101 |
| 6963 | Summer (MAM) | 2,010 | 69.9 | 65.7 | 108.0 | 14 |
| 6963 | Winter (DJF) | 1,920 | 82.4 | 76.7 | 129.1 | 9 |
| 6972 | Monsoon (JJAS) | 2,529 | 49.4 | 39.7 | 91.4 | 12 |
| 6972 | Post-Monsoon (ON) | 2,381 | 110.3 | 91.3 | 212.0 | 156 |
| 6972 | Summer (MAM) | 2,056 | 66.1 | 62.2 | 102.0 | 11 |
| 6972 | Winter (DJF) | 2,070 | 103.8 | 96.3 | 163.0 | 28 |
| 8118 | Monsoon (JJAS) | 7,974 | 35.2 | 31.0 | 60.0 | 5 |
| 8118 | Post-Monsoon (ON) | 3,726 | 155.4 | 132.0 | 286.0 | 591 |
| 8118 | Summer (MAM) | 5,451 | 66.5 | 58.0 | 113.0 | 27 |
| 8118 | Winter (DJF) | 6,249 | 167.3 | 151.0 | 291.0 | 1,144 |
| 10485 | Monsoon (JJAS) | 5,476 | 39.8 | 34.0 | 73.0 | 0 |
| 10485 | Post-Monsoon (ON) | 2,685 | 159.2 | 127.0 | 324.0 | 500 |
| 10485 | Summer (MAM) | 4,133 | 84.5 | 68.0 | 158.0 | 95 |
| 10485 | Winter (DJF) | 2,346 | 152.9 | 131.0 | 272.0 | 305 |
| 10910 | Monsoon (JJAS) | 2,668 | 49.6 | 36.9 | 90.2 | 23 |
| 10910 | Post-Monsoon (ON) | 2,545 | 84.4 | 70.7 | 149.0 | 66 |
| 10910 | Summer (MAM) | 2,088 | 63.1 | 56.0 | 106.0 | 7 |
| 10910 | Winter (DJF) | 2,136 | 79.5 | 76.5 | 121.0 | 10 |
| 10921 | Monsoon (JJAS) | 5,048 | 32.2 | 28.1 | 56.7 | 10 |
| 10921 | Post-Monsoon (ON) | 2,601 | 122.5 | 101.0 | 243.0 | 236 |
| 10921 | Summer (MAM) | 3,870 | 60.5 | 53.5 | 105.0 | 19 |
| 10921 | Winter (DJF) | 2,290 | 115.0 | 104.0 | 195.0 | 85 |
| 233415 | Monsoon (JJAS) | 5,247 | 20.3 | 17.5 | 36.0 | 0 |
| 233415 | Post-Monsoon (ON) | 2,488 | 50.8 | 43.4 | 88.5 | 12 |
| 233415 | Summer (MAM) | 3,975 | 31.6 | 28.0 | 56.3 | 0 |
| 233415 | Winter (DJF) | 2,302 | 65.7 | 58.5 | 115.0 | 3 |
| 3410004 | Monsoon (JJAS) | 4,929 | 37.5 | 25.7 | 82.1 | 26 |
| 3410004 | Post-Monsoon (ON) | 2,480 | 72.6 | 45.2 | 178.1 | 101 |
| 3410004 | Summer (MAM) | 3,983 | 56.1 | 45.8 | 97.3 | 23 |
| 3410004 | Winter (DJF) | 2,273 | 66.7 | 53.1 | 135.0 | 28 |

### 2.3 Top Extreme Daily Episodes (>=12 usable hours)

| ID | City | Date (IST) | Usable h | Daily Mean | Daily Max | Hours >=250 |
|---:|---|---|---:|---:|---:|---:|
| 8118 | Delhi | 2024-11-18 | 24 | 662.8 | 1000.0 | 24 |
| 6963 | Jind | 2025-10-21 | 24 | 508.8 | 912.0 | 16 |
| 8118 | Delhi | 2024-11-17 | 23 | 458.6 | 812.0 | 23 |
| 8118 | Delhi | 2024-01-13 | 23 | 455.9 | 684.0 | 23 |
| 10485 | Delhi | 2025-12-14 | 24 | 437.3 | 696.0 | 24 |
| 10485 | Delhi | 2025-12-13 | 24 | 427.9 | 555.0 | 24 |
| 8118 | Delhi | 2024-01-14 | 23 | 399.2 | 687.0 | 18 |
| 10485 | Delhi | 2025-11-12 | 24 | 394.9 | 646.0 | 16 |
| 8118 | Delhi | 2024-11-13 | 24 | 394.2 | 673.0 | 18 |
| 8118 | Delhi | 2025-12-14 | 24 | 385.5 | 446.0 | 24 |
| 10485 | Delhi | 2025-11-11 | 24 | 379.9 | 604.0 | 16 |
| 8118 | Delhi | 2024-12-18 | 24 | 375.0 | 523.0 | 23 |
| 8118 | Delhi | 2024-01-26 | 23 | 372.8 | 543.0 | 22 |
| 8118 | Delhi | 2026-01-17 | 24 | 363.5 | 515.0 | 23 |
| 8118 | Delhi | 2026-11-16 | 14 | 359.5 | 556.0 | 9 |

### 2.4 Inter-Station Hourly PM2.5 Pearson Correlation

| Station | 10485 | 10910 | 233415 | 10921 | 6972 | 3410004 | 6963 | 8118 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10485 | 1.00 | 0.40 | 0.53 | 0.75 | 0.48 | 0.34 | 0.54 | 0.84 |
| 10910 | 0.40 | 1.00 | 0.32 | 0.35 | 0.34 | 0.21 | 0.35 | 0.37 |
| 233415 | 0.53 | 0.32 | 1.00 | 0.48 | 0.40 | 0.12 | 0.30 | 0.55 |
| 10921 | 0.75 | 0.35 | 0.48 | 1.00 | 0.49 | 0.38 | 0.47 | 0.82 |
| 6972 | 0.48 | 0.34 | 0.40 | 0.49 | 1.00 | 0.32 | 0.33 | 0.53 |
| 3410004 | 0.34 | 0.21 | 0.12 | 0.38 | 0.32 | 1.00 | 0.26 | 0.42 |
| 6963 | 0.54 | 0.35 | 0.30 | 0.47 | 0.33 | 0.26 | 1.00 | 0.50 |
| 8118 | 0.84 | 0.37 | 0.55 | 0.82 | 0.53 | 0.42 | 0.50 | 1.00 |

## 3. Meteorological Relationships & CAMS Baseline Agreement

> **Caution:** Correlations below measure statistical association, not causal effect.

| Scope | Variable | n | Pearson r | Spearman r |
|---|---|---:|---:|---:|
| all_seasons | temperature_2m_c | 106,938 | -0.392 | -0.401 |
| all_seasons | relative_humidity_2m_pct | 106,938 | +0.062 | -0.053 |
| all_seasons | surface_pressure_hpa | 106,938 | +0.482 | +0.570 |
| all_seasons | precipitation_mm | 106,938 | -0.081 | -0.265 |
| all_seasons | wind_speed_10m_ms | 106,938 | -0.194 | -0.182 |
| all_seasons | boundary_layer_height_m | 103,809 | -0.180 | -0.285 |
| post_monsoon_oct_nov | temperature_2m_c | 21,368 | -0.272 | -0.299 |
| post_monsoon_oct_nov | relative_humidity_2m_pct | 21,368 | +0.056 | +0.022 |
| post_monsoon_oct_nov | surface_pressure_hpa | 21,368 | +0.364 | +0.470 |
| post_monsoon_oct_nov | precipitation_mm | 21,368 | -0.073 | -0.176 |
| post_monsoon_oct_nov | wind_speed_10m_ms | 21,368 | -0.133 | -0.147 |
| post_monsoon_oct_nov | boundary_layer_height_m | 21,368 | -0.153 | -0.202 |
| winter_dec_feb | temperature_2m_c | 21,586 | -0.229 | -0.227 |
| winter_dec_feb | relative_humidity_2m_pct | 21,586 | +0.233 | +0.228 |
| winter_dec_feb | surface_pressure_hpa | 21,586 | +0.320 | +0.374 |
| winter_dec_feb | precipitation_mm | 21,586 | -0.035 | -0.078 |
| winter_dec_feb | wind_speed_10m_ms | 21,586 | -0.297 | -0.317 |
| winter_dec_feb | boundary_layer_height_m | 20,250 | -0.234 | -0.261 |

![Weather Relationships](figures/weather_relationships.svg)

### 3.1 Nonlinear Binned Profiles (BLH, Wind Speed, Wind Sector)

| Variable | Bin | n | Mean PM2.5 | Median PM2.5 | P90 PM2.5 |
|---|---|---:|---:|---:|---:|
| boundary_layer_height_m | <150 m | 45,131 | 93.7 | 72.0 | 197.0 |
| boundary_layer_height_m | 150-350 m | 19,779 | 64.4 | 46.0 | 134.0 |
| boundary_layer_height_m | 350-750 m | 15,861 | 55.8 | 38.8 | 114.0 |
| boundary_layer_height_m | 750-1500 m | 15,200 | 51.5 | 37.7 | 101.0 |
| boundary_layer_height_m | >=1500 m | 7,838 | 51.6 | 43.0 | 90.2 |
| wind_speed_10m_ms | <1.5 m/s | 34,810 | 88.1 | 61.9 | 196.0 |
| wind_speed_10m_ms | 1.5-3.0 m/s | 50,186 | 74.8 | 55.3 | 154.0 |
| wind_speed_10m_ms | 3.0-5.0 m/s | 19,955 | 51.6 | 40.3 | 98.4 |
| wind_speed_10m_ms | >=5.0 m/s | 1,987 | 45.0 | 34.4 | 84.4 |
| wind_sector_from | N | 11,012 | 78.7 | 57.8 | 164.0 |
| wind_sector_from | NE | 8,797 | 64.4 | 44.4 | 133.0 |
| wind_sector_from | E | 14,996 | 58.9 | 39.0 | 125.0 |
| wind_sector_from | SE | 13,702 | 57.9 | 39.0 | 126.0 |
| wind_sector_from | S | 5,446 | 56.5 | 40.4 | 119.0 |
| wind_sector_from | SW | 5,106 | 67.1 | 47.0 | 135.0 |
| wind_sector_from | W | 19,259 | 87.5 | 66.0 | 179.0 |
| wind_sector_from | NW | 28,620 | 87.2 | 64.1 | 185.0 |

### 3.2 Open-Meteo CAMS PM2.5 vs Ground Observations

- Matched pairs (`n=107,033`): Observed mean = `74.27 ug/m3`, CAMS mean = `82.16 ug/m3`, MAE = `46.66 ug/m3`, RMSE = `72.13 ug/m3`, Pearson r = `0.3737`.

## 4. NASA FIRMS Fire & Pollution Analysis

> **Satellite Coverage Limitation:** In the downloaded FIRMS cache, `VIIRS_SNPP` (`N`) NRT detections stop after `2026-11-02`, whereas `VIIRS_NOAA20` (`N20`) continues through `2026-12-17`. Additionally, satellite overpasses are daytime/nighttime snapshots subject to cloud cover, and association with downwind PM2.5 does not establish standalone causation.

![Fire Pollution Analysis](figures/fire_pollution_analysis.svg)

### 4.1 Post-Monsoon (Oct-Nov) Lagged Fire-to-PM2.5 Correlation (`<=300 km`, 6h Buckets)

| ID | City | Lag (h) | n (6h) | r (Count 300km) | r (FRP 300km) | r (Upwind Count) | r (Upwind FRP) |
|---:|---|---:|---:|---:|---:|---:|---:|
| 6963 | Jind | 0 | 435 | -0.016 | -0.025 | -0.047 | -0.046 |
| 6963 | Jind | 24 | 435 | -0.014 | -0.022 | -0.030 | -0.025 |
| 6963 | Jind | 48 | 435 | -0.016 | -0.021 | -0.022 | -0.023 |
| 6963 | Jind | 72 | 435 | -0.023 | -0.026 | -0.020 | -0.015 |
| 6972 | Faridabad | 0 | 429 | -0.095 | -0.082 | -0.064 | -0.054 |
| 6972 | Faridabad | 24 | 429 | -0.094 | -0.081 | -0.049 | -0.042 |
| 6972 | Faridabad | 48 | 429 | -0.100 | -0.083 | -0.058 | -0.045 |
| 6972 | Faridabad | 72 | 429 | -0.113 | -0.092 | -0.069 | -0.058 |
| 8118 | Delhi | 0 | 673 | +0.025 | +0.012 | +0.093 | +0.072 |
| 8118 | Delhi | 24 | 673 | -0.012 | -0.021 | +0.041 | +0.025 |
| 8118 | Delhi | 48 | 673 | -0.013 | -0.020 | +0.027 | +0.017 |
| 8118 | Delhi | 72 | 673 | -0.018 | -0.021 | +0.019 | +0.012 |
| 10485 | Delhi | 0 | 464 | -0.025 | -0.039 | -0.003 | -0.012 |
| 10485 | Delhi | 24 | 464 | -0.013 | -0.025 | +0.018 | +0.010 |
| 10485 | Delhi | 48 | 464 | -0.026 | -0.040 | +0.010 | -0.001 |
| 10485 | Delhi | 72 | 464 | -0.024 | -0.036 | +0.007 | -0.001 |
| 10910 | Karnal | 0 | 445 | -0.084 | -0.090 | -0.043 | -0.048 |
| 10910 | Karnal | 24 | 445 | -0.094 | -0.099 | -0.060 | -0.061 |
| 10910 | Karnal | 48 | 445 | -0.096 | -0.101 | -0.065 | -0.072 |
| 10910 | Karnal | 72 | 445 | -0.098 | -0.099 | -0.071 | -0.073 |
| 10921 | Gurugram | 0 | 459 | +0.024 | +0.010 | +0.071 | +0.064 |
| 10921 | Gurugram | 24 | 459 | +0.050 | +0.031 | +0.091 | +0.073 |
| 10921 | Gurugram | 48 | 459 | +0.064 | +0.053 | +0.099 | +0.085 |
| 10921 | Gurugram | 72 | 459 | +0.039 | +0.045 | +0.072 | +0.070 |
| 233415 | Chandigarh | 0 | 434 | +0.120 | +0.116 | +0.121 | +0.120 |
| 233415 | Chandigarh | 24 | 434 | +0.100 | +0.092 | +0.115 | +0.110 |
| 233415 | Chandigarh | 48 | 434 | +0.077 | +0.078 | +0.099 | +0.089 |
| 233415 | Chandigarh | 72 | 434 | +0.094 | +0.118 | +0.107 | +0.132 |
| 3410004 | Gurugram | 0 | 434 | -0.018 | -0.010 | -0.005 | -0.006 |
| 3410004 | Gurugram | 24 | 434 | -0.002 | +0.003 | +0.011 | +0.003 |
| 3410004 | Gurugram | 48 | 434 | +0.010 | +0.016 | +0.022 | +0.017 |
| 3410004 | Gurugram | 72 | 434 | +0.016 | +0.026 | +0.034 | +0.038 |

## 5. Forecasting Readiness Assessment

### 5.1 Station Selection & Target Filtering
- **Core Target Stations (7 CPCB monitors):** `10921` (Gurugram Gwal Pahari), `3410004` (Gurugram Panchgaon), `10485` (Narela Delhi), `233415` (Chandigarh), `10910` (Karnal), `6963` (Jind), and `6972` (Ballabgarh). All 7 achieve `84.21%` to `91.49%` usable coverage, preserve `:30Z` native alignment, and include two Oct-Nov stubble seasons (2025 & 2026).
- **Supporting Historical Station (`8118`, New Delhi AirNow):** Retain only as a supporting historical reference (`3.0y`, integer-rounded, PM2.5-only, raw `:00Z` excluded from canonical `:30Z` grid), not as a primary CPCB target.
- **Target Variable & Masking:** Forecast `pm25_clean` (`ug/m3`) only where `is_usable = TRUE`; never forward-fill or interpolate missing hours or the Jan 2026 CPCB outage.

### 5.2 Candidate Phase 3 Features
- **Target Lags & Rolling Stats:** `pm25_clean` at lags `1, 2, 3, 6, 12, 24, 48, 168 h` plus rolling mean/std/max with explicit missingness indicators (`pct_usable_last_24h`).
- **Calendar (IST):** Cyclical hour-of-day (`sin/cos` of IST hour), day-of-week, and month/season.
- **Meteorology (`weather_join_timestamp_utc`):** `boundary_layer_height_m`, `wind_speed_10m_ms`, `u/v` wind components, `temperature_2m_c`, `relative_humidity_2m_pct`, `surface_pressure_hpa`, `precipitation_mm`.
- **Spatial Neighbors & Auxiliary:** Neighbor station `pm25_clean` (respecting issue-time availability) and CAMS `pm2_5_ug_m3`.
- **FIRMS Fire Features:** `VIIRS_NOAA20` (and combined SP/NRT where active) radial & upwind-sector fire counts and FRP in `0-150 km` and `150-300 km` bands over `24h/48h/72h`.

### 5.3 Leakage Risks, Validation & Limitations
- **Leakage Risks:** (1) Using ERA5 archive weather for `t+1..t+72` during training approximates future NWP forecasts (document and test sensitivity); (2) neighbor-station values and FIRMS detections must be strictly `<= issue_time_utc`; (3) never compute normalization/imputation statistics across train/test splits.
- **Temporal Validation:** Use expanding-window rolling-origin backtesting (no random shuffling), evaluating separately across Post-Monsoon (Oct-Nov), Winter (DJF), and full-year horizons `h=1..72`.
- **Readiness Verdict:** **Ready for Phase 3.** Although the newer HSPCB stations (`10910`, `6963`, `6972`) have ~1.2 years rather than 2 full years of history, they cover two complete Oct-Nov stubble seasons and one full annual cycle, which is sufficient for honest multi-horizon forecasting with explicit uncertainty intervals and documented generalization limits.
