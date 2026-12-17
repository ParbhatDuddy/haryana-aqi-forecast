"""Deterministic, point-in-time-correct Phase 3 feature pipeline backed by DuckDB."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa  # type: ignore[import-untyped]

from haryana_aqi.config import StationsConfig
from haryana_aqi.features.schemas import (
    FEATURE_SCHEMA,
    SUPPORTED_HORIZONS,
    FeatureBuildSummary,
)

_pa: Any = pa


def build_feature_dataset(
    *,
    db_path: Path,
    stations_cfg: StationsConfig,
    output_parquet_path: Path,
    horizons: Sequence[int] = SUPPORTED_HORIZONS,
    allow_archive_future_weather: bool = True,
    target_usable_only: bool = True,
) -> FeatureBuildSummary:
    """Build leakage-safe hourly multi-horizon features into `output_parquet_path`.

    Parameters
    ----------
    db_path:
        Path to read-only DuckDB database containing Phase 1 views.
    stations_cfg:
        Validated station registry; `role == 'core_target'` stations are targets,
        while `supporting_historical` (8118) is used only as a spatial feature.
    output_parquet_path:
        Destination Parquet file path (written atomically via temp file).
    horizons:
        Forecast lead hours (default: 1, 6, 12, 24, 48, 72).
    allow_archive_future_weather:
        If True, fall back to ERA5 archive weather & historical CAMS for future
        target timestamps when no operational forecast vintage with
        `retrieved_at_utc <= issue_time_utc` exists, tagging provenance explicitly.
        If False, leave future weather/CAMS NULL when no operational forecast exists.
    target_usable_only:
        If True, keep only rows where `target_is_usable = TRUE` and
        `target_pm25_clean IS NOT NULL`.
    """
    horizon_list = sorted({int(h) for h in horizons})
    if not horizon_list or any(h <= 0 for h in horizon_list):
        raise ValueError(f"Horizons must be positive integers; got {horizons}")

    target_stations = [s for s in stations_cfg.stations if s.role == "core_target"]
    if not target_stations:
        raise ValueError("No core_target stations found in stations configuration")
    target_ids = sorted(s.location_id for s in target_stations)

    output_parquet_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output_parquet_path.with_suffix(".parquet.tmp")
    if tmp_out.exists():
        tmp_out.unlink()

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        con.execute("SET TimeZone = 'UTC'")
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _p3_stations (
                location_id BIGINT,
                latitude DOUBLE,
                longitude DOUBLE,
                is_target BOOLEAN
            )
            """
        )
        con.executemany(
            "INSERT INTO _p3_stations VALUES (?, ?, ?, ?)",
            [
                (s.location_id, s.latitude, s.longitude, s.role == "core_target")
                for s in stations_cfg.stations
            ],
        )
        con.execute("CREATE OR REPLACE TEMP TABLE _p3_horizons (horizon_hours BIGINT)")
        con.executemany(
            "INSERT INTO _p3_horizons VALUES (?)",
            [(h,) for h in horizon_list],
        )

        # Precompute compact N20 fire cells bucketed to earliest :30Z issue_time >= acq_datetime_utc
        # so zero detections after issue_time_utc can ever leak into a bucket.
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _p3_firms_n20_bounds AS
            SELECT
                MIN(acq_datetime_utc) AS min_acq_utc,
                MAX(acq_datetime_utc) AS max_acq_utc
            FROM firms_fire_detections
            WHERE satellite = 'N20'
            """
        )
        # Aggregate N20 detections into per-station, per-issue-hour, per-22.5deg-sector
        # buckets so all 24h/72h radial & upwind sums run in O(N) via RANGE windows.
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _p3_station_fire_hourly AS
            WITH cells AS (
                SELECT
                    DATE_TRUNC(
                        'hour',
                        acq_datetime_utc - INTERVAL '30 minutes' - INTERVAL '1 microsecond'
                    ) + INTERVAL '90 minutes' AS avail_issue_utc,
                    ROUND(canonical_lat, 1) AS lat_bin,
                    ROUND(canonical_lon, 1) AS lon_bin,
                    COUNT(*) AS det_count,
                    SUM(frp) AS frp_sum
                FROM firms_fire_detections
                WHERE satellite = 'N20'
                GROUP BY avail_issue_utc, lat_bin, lon_bin
            ),
            dist_calc AS (
                SELECT
                    st.location_id,
                    c.avail_issue_utc,
                    c.det_count,
                    c.frp_sum,
                    6371.0 * 2.0 * ASIN(SQRT(
                        POWER(SIN(RADIANS(c.lat_bin - st.latitude) / 2.0), 2)
                        + COS(RADIANS(st.latitude)) * COS(RADIANS(c.lat_bin))
                        * POWER(SIN(RADIANS(c.lon_bin - st.longitude) / 2.0), 2)
                    )) AS dist_km,
                    FLOOR(
                        MOD(
                            MOD(
                                DEGREES(ATAN2(
                                    SIN(RADIANS(c.lon_bin - st.longitude))
                                    * COS(RADIANS(c.lat_bin)),
                                    COS(RADIANS(st.latitude)) * SIN(RADIANS(c.lat_bin))
                                    - SIN(RADIANS(st.latitude))
                                    * COS(RADIANS(c.lat_bin))
                                    * COS(RADIANS(c.lon_bin - st.longitude))
                                )) + 360.0,
                                360.0
                            ) + 11.25,
                            360.0
                        ) / 22.5
                    )::INT AS sector16
                FROM _p3_stations st
                CROSS JOIN cells c
                WHERE st.is_target = TRUE
            )
            SELECT
                location_id,
                avail_issue_utc,
                SUM(CASE WHEN dist_km <= 150.0 THEN det_count ELSE 0 END) AS cnt_150,
                SUM(CASE WHEN dist_km <= 150.0 THEN frp_sum ELSE 0.0 END) AS frp_150,
                SUM(det_count) AS cnt_300,
                SUM(frp_sum) AS frp_300,
                """
            + ",\n                ".join(
                f"SUM(CASE WHEN sector16 = {k} THEN det_count ELSE 0 END) AS scnt_{k},\n"
                f"                SUM(CASE WHEN sector16 = {k} THEN frp_sum ELSE 0.0 END)"
                f" AS sfrp_{k}"
                for k in range(16)
            )
            + """
            FROM dist_calc
            WHERE dist_km <= 300.0
            GROUP BY location_id, avail_issue_utc
            """
        )

        # Materialize issue_base (one row per target station x canonical :30Z issue_time_utc)
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _p3_issue_base AS
            WITH obs_clean AS (
                SELECT
                    c.location_id,
                    c.canonical_timestamp_utc,
                    c.weather_join_timestamp_utc,
                    CASE WHEN c.is_usable AND c.pm25_clean IS NOT NULL THEN c.pm25_clean END
                        AS pm25_u,
                    c.is_usable,
                    c.pm25_clean
                FROM openaq_canonical_observations c
            ),
            obs_features AS (
                SELECT
                    o.location_id,
                    o.canonical_timestamp_utc AS issue_time_utc,
                    o.weather_join_timestamp_utc AS issue_weather_time_utc,
                    o.pm25_u AS pm25_lag_0h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '1 hour' PRECEDING AND INTERVAL '1 hour' PRECEDING
                    ) AS pm25_lag_1h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '2 hours' PRECEDING AND INTERVAL '2 hours' PRECEDING
                    ) AS pm25_lag_2h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '3 hours' PRECEDING AND INTERVAL '3 hours' PRECEDING
                    ) AS pm25_lag_3h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '6 hours' PRECEDING AND INTERVAL '6 hours' PRECEDING
                    ) AS pm25_lag_6h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '12 hours' PRECEDING
                        AND INTERVAL '12 hours' PRECEDING
                    ) AS pm25_lag_12h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '24 hours' PRECEDING
                        AND INTERVAL '24 hours' PRECEDING
                    ) AS pm25_lag_24h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '48 hours' PRECEDING
                        AND INTERVAL '48 hours' PRECEDING
                    ) AS pm25_lag_48h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '168 hours' PRECEDING
                        AND INTERVAL '168 hours' PRECEDING
                    ) AS pm25_lag_168h,
                    AVG(o.pm25_u) OVER (
                        PARTITION BY o.location_id
                        ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW
                    ) AS pm25_roll_mean_24h,
                    STDDEV_SAMP(o.pm25_u) OVER (
                        PARTITION BY o.location_id
                        ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW
                    ) AS pm25_roll_std_24h,
                    MAX(o.pm25_u) OVER (
                        PARTITION BY o.location_id
                        ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW
                    ) AS pm25_roll_max_24h,
                    AVG(o.pm25_u) OVER (
                        PARTITION BY o.location_id
                        ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '167 hours' PRECEDING AND CURRENT ROW
                    ) AS pm25_roll_mean_168h,
                    SUM(CASE WHEN o.pm25_u IS NOT NULL THEN 1 ELSE 0 END) OVER (
                        PARTITION BY o.location_id
                        ORDER BY o.canonical_timestamp_utc
                        RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW
                    ) / 24.0 AS pm25_usable_frac_24h
                FROM obs_clean o
            ),
            ts_totals AS (
                SELECT
                    canonical_timestamp_utc AS ts_utc,
                    SUM(pm25_u) AS total_sum,
                    COUNT(pm25_u) AS total_cnt,
                    MAX(CASE WHEN location_id = 8118 THEN pm25_u END) AS supporting_8118_pm25
                FROM obs_clean
                GROUP BY canonical_timestamp_utc
            ),
            spatial_at_ts AS (
                SELECT
                    o.location_id,
                    o.canonical_timestamp_utc AS ts_utc,
                    (
                        t.total_sum - COALESCE(o.pm25_u, 0.0)
                    ) / NULLIF(
                        t.total_cnt - (CASE WHEN o.pm25_u IS NOT NULL THEN 1 ELSE 0 END),
                        0
                    ) AS neighbor_mean_pm25,
                    t.total_cnt - (CASE WHEN o.pm25_u IS NOT NULL THEN 1 ELSE 0 END)
                        AS neighbor_usable_count,
                    t.supporting_8118_pm25
                FROM obs_clean o
                JOIN ts_totals t ON t.ts_utc = o.canonical_timestamp_utc
            )
            SELECT
                ofeat.*,
                sp0.neighbor_mean_pm25 AS neighbor_mean_pm25_0h,
                sp0.neighbor_usable_count AS neighbor_usable_count_0h,
                sp24.neighbor_mean_pm25 AS neighbor_mean_pm25_24h,
                sp0.supporting_8118_pm25 AS supporting_8118_pm25_0h,
                iw.temperature_2m_c AS issue_temp_2m_c,
                iw.relative_humidity_2m_pct AS issue_rh_2m_pct,
                iw.surface_pressure_hpa AS issue_pressure_hpa,
                iw.precipitation_mm AS issue_precip_mm,
                iw.wind_speed_10m_ms AS issue_wind_speed_10m_ms,
                iw.wind_direction_10m_deg AS issue_wind_dir_deg,
                CASE
                    WHEN iw.wind_speed_10m_ms IS NOT NULL
                     AND iw.wind_direction_10m_deg IS NOT NULL
                    THEN -iw.wind_speed_10m_ms * SIN(RADIANS(iw.wind_direction_10m_deg))
                END AS issue_wind_u_10m_ms,
                CASE
                    WHEN iw.wind_speed_10m_ms IS NOT NULL
                     AND iw.wind_direction_10m_deg IS NOT NULL
                    THEN -iw.wind_speed_10m_ms * COS(RADIANS(iw.wind_direction_10m_deg))
                END AS issue_wind_v_10m_ms,
                iw.boundary_layer_height_m AS issue_blh_m,
                CASE
                    WHEN iw.wind_speed_10m_ms IS NOT NULL
                     AND iw.boundary_layer_height_m IS NOT NULL
                    THEN iw.wind_speed_10m_ms * iw.boundary_layer_height_m
                END AS issue_ventilation_m2_s
            FROM obs_features ofeat
            JOIN _p3_stations st
              ON ofeat.location_id = st.location_id AND st.is_target = TRUE
            LEFT JOIN spatial_at_ts sp0
              ON ofeat.location_id = sp0.location_id
             AND ofeat.issue_time_utc = sp0.ts_utc
            LEFT JOIN spatial_at_ts sp24
              ON ofeat.location_id = sp24.location_id
             AND ofeat.issue_time_utc - INTERVAL '24 hours' = sp24.ts_utc
            LEFT JOIN open_meteo_archive_weather iw
              ON ofeat.location_id = iw.location_id
             AND ofeat.issue_weather_time_utc = iw.timestamp_utc
            """
        )

        # Compute O(N) sliding 24h/72h radial & upwind fire features in Python via deque
        bounds_row = con.execute(
            "SELECT min_acq_utc, max_acq_utc FROM _p3_firms_n20_bounds"
        ).fetchone()
        min_acq: datetime | None = bounds_row[0] if bounds_row else None
        max_acq: datetime | None = bounds_row[1] if bounds_row else None
        max_avail: datetime | None = None
        if max_acq is not None:
            shifted = max_acq - timedelta(minutes=30, microseconds=1)
            max_avail = shifted.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=90)

        fire_by_loc: dict[
            int, list[tuple[datetime, int, float, int, float, list[int], list[float]]]
        ] = {}
        f_rows = con.execute(
            "SELECT * FROM _p3_station_fire_hourly ORDER BY location_id, avail_issue_utc"
        ).fetchall()
        for fr in f_rows:
            loc = int(fr[0])
            ts = fr[1]
            c150, f150, c300, f300 = int(fr[2]), float(fr[3]), int(fr[4]), float(fr[5])
            scnts = [int(fr[6 + 2 * k]) for k in range(16)]
            sfrps = [float(fr[7 + 2 * k]) for k in range(16)]
            fire_by_loc.setdefault(loc, []).append((ts, c150, f150, c300, f300, scnts, sfrps))

        issue_rows = con.execute(
            """
            SELECT location_id, issue_time_utc, issue_wind_dir_deg
            FROM _p3_issue_base
            ORDER BY location_id, issue_time_utc
            """
        ).fetchall()

        out_loc: list[int] = []
        out_ts: list[datetime] = []
        out_active: list[bool] = []
        out_c150_24: list[int | None] = []
        out_f150_24: list[float | None] = []
        out_c300_24: list[int | None] = []
        out_f300_24: list[float | None] = []
        out_c300_72: list[int | None] = []
        out_f300_72: list[float | None] = []
        out_uc24: list[int | None] = []
        out_uf24: list[float | None] = []
        out_uc72: list[int | None] = []
        out_uf72: list[float | None] = []

        # Group issue rows by station
        cur_loc: int | None = None
        f_list: list[tuple[datetime, int, float, int, float, list[int], list[float]]] = []
        f_idx = 0
        q24: deque[tuple[datetime, int, float, int, float, list[int], list[float]]] = deque()
        q72: deque[tuple[datetime, int, float, int, float, list[int], list[float]]] = deque()
        s24_c150 = 0
        s24_f150 = 0.0
        s24_c300 = 0
        s24_f300 = 0.0
        s72_c300 = 0
        s72_f300 = 0.0
        s24_sc = [0] * 16
        s24_sf = [0.0] * 16
        s72_sc = [0] * 16
        s72_sf = [0.0] * 16

        for loc, issue_ts, wdir in issue_rows:
            loc_i = int(loc)
            if loc_i != cur_loc:
                cur_loc = loc_i
                f_list = fire_by_loc.get(loc_i, [])
                f_idx = 0
                q24.clear()
                q72.clear()
                s24_c150 = s24_c300 = s72_c300 = 0
                s24_f150 = s24_f300 = s72_f300 = 0.0
                s24_sc = [0] * 16
                s24_sf = [0.0] * 16
                s72_sc = [0] * 16
                s72_sf = [0.0] * 16

            while f_idx < len(f_list) and f_list[f_idx][0] <= issue_ts:
                item = f_list[f_idx]
                f_idx += 1
                q24.append(item)
                q72.append(item)
                s24_c150 += item[1]
                s24_f150 += item[2]
                s24_c300 += item[3]
                s24_f300 += item[4]
                s72_c300 += item[3]
                s72_f300 += item[4]
                for k in range(16):
                    s24_sc[k] += item[5][k]
                    s24_sf[k] += item[6][k]
                    s72_sc[k] += item[5][k]
                    s72_sf[k] += item[6][k]

            cut24 = issue_ts - timedelta(hours=24)
            cut72 = issue_ts - timedelta(hours=72)
            while q24 and q24[0][0] <= cut24:
                old = q24.popleft()
                s24_c150 -= old[1]
                s24_f150 -= old[2]
                s24_c300 -= old[3]
                s24_f300 -= old[4]
                for k in range(16):
                    s24_sc[k] -= old[5][k]
                    s24_sf[k] -= old[6][k]
            while q72 and q72[0][0] <= cut72:
                old = q72.popleft()
                s72_c300 -= old[3]
                s72_f300 -= old[4]
                for k in range(16):
                    s72_sc[k] -= old[5][k]
                    s72_sf[k] -= old[6][k]

            active = (
                min_acq is not None
                and max_avail is not None
                and cut72 >= min_acq
                and issue_ts <= max_avail
            )
            out_loc.append(loc_i)
            out_ts.append(issue_ts)
            out_active.append(active)
            if not active:
                out_c150_24.append(None)
                out_f150_24.append(None)
                out_c300_24.append(None)
                out_f300_24.append(None)
                out_c300_72.append(None)
                out_f300_72.append(None)
                out_uc24.append(None)
                out_uf24.append(None)
                out_uc72.append(None)
                out_uf72.append(None)
            else:
                out_c150_24.append(s24_c150)
                out_f150_24.append(round(s24_f150, 4))
                out_c300_24.append(s24_c300)
                out_f300_24.append(round(s24_f300, 4))
                out_c300_72.append(s72_c300)
                out_f300_72.append(round(s72_f300, 4))
                if wdir is None:
                    out_uc24.append(None)
                    out_uf24.append(None)
                    out_uc72.append(None)
                    out_uf72.append(None)
                else:
                    wd = float(wdir)
                    uc24 = 0
                    uf24 = 0.0
                    uc72 = 0
                    uf72 = 0.0
                    for k in range(16):
                        diff = abs(((k * 22.5 - wd + 540.0) % 360.0) - 180.0)
                        if diff <= 45.0:
                            uc24 += s24_sc[k]
                            uf24 += s24_sf[k]
                            uc72 += s72_sc[k]
                            uf72 += s72_sf[k]
                    out_uc24.append(uc24)
                    out_uf24.append(round(uf24, 4))
                    out_uc72.append(uc72)
                    out_uf72.append(round(uf72, 4))

        fire_arrow = _pa.table(
            {
                "location_id": _pa.array(out_loc, type=_pa.int64()),
                "issue_time_utc": _pa.array(out_ts, type=_pa.timestamp("us", tz="UTC")),
                "firms_n20_active": _pa.array(out_active, type=_pa.bool_()),
                "fire_count_150km_24h": _pa.array(out_c150_24, type=_pa.int64()),
                "fire_frp_150km_24h": _pa.array(out_f150_24, type=_pa.float64()),
                "fire_count_300km_24h": _pa.array(out_c300_24, type=_pa.int64()),
                "fire_frp_300km_24h": _pa.array(out_f300_24, type=_pa.float64()),
                "fire_count_300km_72h": _pa.array(out_c300_72, type=_pa.int64()),
                "fire_frp_300km_72h": _pa.array(out_f300_72, type=_pa.float64()),
                "upwind_fire_count_300km_24h": _pa.array(out_uc24, type=_pa.int64()),
                "upwind_fire_frp_300km_24h": _pa.array(out_uf24, type=_pa.float64()),
                "upwind_fire_count_300km_72h": _pa.array(out_uc72, type=_pa.int64()),
                "upwind_fire_frp_300km_72h": _pa.array(out_uf72, type=_pa.float64()),
            }
        )
        con.register("_p3_fire_arrow", fire_arrow)

        target_filter_sql = (
            "WHERE tgt.is_usable = TRUE AND tgt.pm25_clean IS NOT NULL"
            if target_usable_only
            else ""
        )
        archive_proxy_flag = "TRUE" if allow_archive_future_weather else "FALSE"

        con.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE _p3_expanded AS
            WITH cams_issue_dedup AS (
                SELECT
                    location_id,
                    timestamp_utc,
                    pm2_5_ug_m3,
                    ROW_NUMBER() OVER (
                        PARTITION BY location_id, timestamp_utc
                        ORDER BY
                            CASE WHEN source_mode = 'historical' THEN 0 ELSE 1 END,
                            retrieved_at_utc DESC
                    ) AS rn
                FROM open_meteo_cams_air_quality
            )
            SELECT
                ib.*,
                h.horizon_hours,
                ib.issue_time_utc + (h.horizon_hours * INTERVAL '1 hour') AS target_time_utc,
                ib.issue_time_utc
                    + (h.horizon_hours * INTERVAL '1 hour')
                    - INTERVAL '30 minutes' AS target_weather_time_utc,
                tgt.pm25_clean AS target_pm25_clean,
                tgt.is_usable AS target_is_usable,
                fi.firms_n20_active,
                fi.fire_count_150km_24h,
                fi.fire_frp_150km_24h,
                fi.fire_count_300km_24h,
                fi.fire_frp_300km_24h,
                fi.fire_count_300km_72h,
                fi.fire_frp_300km_72h,
                fi.upwind_fire_count_300km_24h,
                fi.upwind_fire_frp_300km_24h,
                fi.upwind_fire_count_300km_72h,
                fi.upwind_fire_frp_300km_72h,
                ci.pm2_5_ug_m3 AS cams_pm25_at_issue
            FROM _p3_issue_base ib
            CROSS JOIN _p3_horizons h
            JOIN openaq_canonical_observations tgt
              ON tgt.location_id = ib.location_id
             AND tgt.canonical_timestamp_utc = (
                 ib.issue_time_utc + (h.horizon_hours * INTERVAL '1 hour')
             )
            LEFT JOIN _p3_fire_arrow fi
              ON fi.location_id = ib.location_id
             AND fi.issue_time_utc = ib.issue_time_utc
            LEFT JOIN cams_issue_dedup ci
              ON ci.location_id = ib.location_id
             AND ci.timestamp_utc = ib.issue_weather_time_utc
             AND ci.rn = 1
            {target_filter_sql}
            """
        )

        final_query = f"""
        WITH op_weather_ranked AS (
            SELECT
                e.location_id,
                e.issue_time_utc,
                e.horizon_hours,
                ofc.temperature_2m_c,
                ofc.relative_humidity_2m_pct,
                ofc.surface_pressure_hpa,
                ofc.precipitation_mm,
                ofc.wind_speed_10m_ms,
                ofc.wind_direction_10m_deg,
                ofc.boundary_layer_height_m,
                ROW_NUMBER() OVER (
                    PARTITION BY e.location_id, e.issue_time_utc, e.horizon_hours
                    ORDER BY ofc.retrieved_at_utc DESC
                ) AS rn
            FROM _p3_expanded e
            JOIN open_meteo_operational_forecasts ofc
              ON ofc.location_id = e.location_id
             AND ofc.valid_time_utc = e.target_weather_time_utc
             AND ofc.retrieved_at_utc <= e.issue_time_utc
        ),
        cams_target_ranked AS (
            SELECT
                e.location_id,
                e.issue_time_utc,
                e.horizon_hours,
                q.pm2_5_ug_m3,
                q.pm10_ug_m3,
                q.nitrogen_dioxide_ug_m3,
                q.ozone_ug_m3,
                'operational_forecast' AS resolved_source_mode,
                q.retrieved_at_utc,
                ROW_NUMBER() OVER (
                    PARTITION BY e.location_id, e.issue_time_utc, e.horizon_hours
                    ORDER BY q.retrieved_at_utc DESC
                ) AS rn
            FROM _p3_expanded e
            JOIN open_meteo_cams_air_quality q
              ON q.location_id = e.location_id
             AND q.timestamp_utc = e.target_weather_time_utc
            WHERE q.source_mode = 'operational_forecast'
              AND q.retrieved_at_utc <= e.issue_time_utc
        )
        SELECT
            e.location_id,
            e.issue_time_utc,
            e.horizon_hours,
            e.target_time_utc,
            e.target_pm25_clean,
            e.target_is_usable,
            e.pm25_lag_0h,
            e.pm25_lag_1h,
            e.pm25_lag_2h,
            e.pm25_lag_3h,
            e.pm25_lag_6h,
            e.pm25_lag_12h,
            e.pm25_lag_24h,
            e.pm25_lag_48h,
            e.pm25_lag_168h,
            e.pm25_roll_mean_24h,
            e.pm25_roll_std_24h,
            e.pm25_roll_max_24h,
            e.pm25_roll_mean_168h,
            e.pm25_usable_frac_24h,
            EXTRACT(HOUR FROM TIMEZONE('Asia/Kolkata', e.target_time_utc))::INT
                AS target_hour_ist,
            SIN(2.0 * PI() * EXTRACT(HOUR FROM TIMEZONE('Asia/Kolkata', e.target_time_utc)) / 24.0)
                AS target_hour_sin,
            COS(2.0 * PI() * EXTRACT(HOUR FROM TIMEZONE('Asia/Kolkata', e.target_time_utc)) / 24.0)
                AS target_hour_cos,
            ISODOW(TIMEZONE('Asia/Kolkata', e.target_time_utc))::INT AS target_dow_ist,
            (ISODOW(TIMEZONE('Asia/Kolkata', e.target_time_utc)) IN (6, 7)) AS target_is_weekend,
            MONTH(TIMEZONE('Asia/Kolkata', e.target_time_utc))::INT AS target_month_ist,
            CASE
                WHEN MONTH(TIMEZONE('Asia/Kolkata', e.target_time_utc)) IN (12, 1, 2)
                    THEN 'Winter (DJF)'
                WHEN MONTH(TIMEZONE('Asia/Kolkata', e.target_time_utc)) IN (3, 4, 5)
                    THEN 'Summer (MAM)'
                WHEN MONTH(TIMEZONE('Asia/Kolkata', e.target_time_utc)) IN (6, 7, 8, 9)
                    THEN 'Monsoon (JJAS)'
                ELSE 'Post-Monsoon (ON)'
            END AS target_season_ist,
            e.issue_temp_2m_c,
            e.issue_rh_2m_pct,
            e.issue_pressure_hpa,
            e.issue_precip_mm,
            e.issue_wind_speed_10m_ms,
            e.issue_wind_u_10m_ms,
            e.issue_wind_v_10m_ms,
            e.issue_blh_m,
            e.issue_ventilation_m2_s,
            COALESCE(
                ow.temperature_2m_c,
                CASE WHEN {archive_proxy_flag} THEN aw.temperature_2m_c END
            ) AS target_temp_2m_c,
            COALESCE(
                ow.relative_humidity_2m_pct,
                CASE WHEN {archive_proxy_flag} THEN aw.relative_humidity_2m_pct END
            ) AS target_rh_2m_pct,
            COALESCE(
                ow.surface_pressure_hpa,
                CASE WHEN {archive_proxy_flag} THEN aw.surface_pressure_hpa END
            ) AS target_pressure_hpa,
            COALESCE(
                ow.precipitation_mm,
                CASE WHEN {archive_proxy_flag} THEN aw.precipitation_mm END
            ) AS target_precip_mm,
            COALESCE(
                ow.wind_speed_10m_ms,
                CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
            ) AS target_wind_speed_10m_ms,
            CASE
                WHEN COALESCE(
                    ow.wind_speed_10m_ms,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
                ) IS NOT NULL
                 AND COALESCE(
                    ow.wind_direction_10m_deg,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_direction_10m_deg END
                ) IS NOT NULL
                THEN -COALESCE(
                    ow.wind_speed_10m_ms,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
                ) * SIN(RADIANS(COALESCE(
                    ow.wind_direction_10m_deg,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_direction_10m_deg END
                )))
            END AS target_wind_u_10m_ms,
            CASE
                WHEN COALESCE(
                    ow.wind_speed_10m_ms,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
                ) IS NOT NULL
                 AND COALESCE(
                    ow.wind_direction_10m_deg,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_direction_10m_deg END
                ) IS NOT NULL
                THEN -COALESCE(
                    ow.wind_speed_10m_ms,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
                ) * COS(RADIANS(COALESCE(
                    ow.wind_direction_10m_deg,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_direction_10m_deg END
                )))
            END AS target_wind_v_10m_ms,
            COALESCE(
                ow.boundary_layer_height_m,
                CASE WHEN {archive_proxy_flag} THEN aw.boundary_layer_height_m END
            ) AS target_blh_m,
            CASE
                WHEN COALESCE(
                    ow.wind_speed_10m_ms,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
                ) IS NOT NULL
                 AND COALESCE(
                    ow.boundary_layer_height_m,
                    CASE WHEN {archive_proxy_flag} THEN aw.boundary_layer_height_m END
                ) IS NOT NULL
                THEN COALESCE(
                    ow.wind_speed_10m_ms,
                    CASE WHEN {archive_proxy_flag} THEN aw.wind_speed_10m_ms END
                ) * COALESCE(
                    ow.boundary_layer_height_m,
                    CASE WHEN {archive_proxy_flag} THEN aw.boundary_layer_height_m END
                )
            END AS target_ventilation_m2_s,
            CASE
                WHEN ow.location_id IS NOT NULL THEN 'operational_forecast'
                WHEN {archive_proxy_flag} AND aw.location_id IS NOT NULL
                    THEN 'era5_archive_proxy'
                ELSE 'unavailable'
            END AS weather_future_source,
            (ow.location_id IS NULL AND {archive_proxy_flag} AND aw.location_id IS NOT NULL)
                AS weather_is_archive_proxy,
            e.neighbor_mean_pm25_0h,
            e.neighbor_usable_count_0h,
            e.neighbor_mean_pm25_24h,
            e.supporting_8118_pm25_0h,
            e.firms_n20_active,
            e.fire_count_150km_24h,
            e.fire_frp_150km_24h,
            e.fire_count_300km_24h,
            e.fire_frp_300km_24h,
            e.fire_count_300km_72h,
            e.fire_frp_300km_72h,
            e.upwind_fire_count_300km_24h,
            e.upwind_fire_frp_300km_24h,
            e.upwind_fire_count_300km_72h,
            e.upwind_fire_frp_300km_72h,
            e.cams_pm25_at_issue,
            ct.pm2_5_ug_m3 AS cams_pm25_at_target,
            ct.pm10_ug_m3 AS cams_pm10_at_target,
            ct.nitrogen_dioxide_ug_m3 AS cams_no2_at_target,
            ct.ozone_ug_m3 AS cams_o3_at_target,
            COALESCE(ct.resolved_source_mode, 'unavailable') AS cams_source_mode,
            ct.retrieved_at_utc AS cams_retrieved_at_utc
        FROM _p3_expanded e
        LEFT JOIN op_weather_ranked ow
          ON ow.location_id = e.location_id
         AND ow.issue_time_utc = e.issue_time_utc
         AND ow.horizon_hours = e.horizon_hours
         AND ow.rn = 1
        LEFT JOIN open_meteo_archive_weather aw
          ON aw.location_id = e.location_id
         AND aw.timestamp_utc = e.target_weather_time_utc
        LEFT JOIN cams_target_ranked ct
          ON ct.location_id = e.location_id
         AND ct.issue_time_utc = e.issue_time_utc
         AND ct.horizon_hours = e.horizon_hours
         AND ct.rn = 1
        ORDER BY e.location_id, e.issue_time_utc, e.horizon_hours
        """

        escaped_tmp = str(tmp_out.resolve()).replace("'", "''")
        con.execute(f"COPY ({final_query}) TO '{escaped_tmp}' (FORMAT PARQUET, COMPRESSION ZSTD)")
        tmp_out.replace(output_parquet_path)

        # Compute summary directly from the written Parquet file
        escaped_out = str(output_parquet_path.resolve()).replace("'", "''")
        meta = con.execute(
            f"""
            SELECT
                COUNT(*),
                SUM(CASE WHEN target_is_usable THEN 1 ELSE 0 END),
                STRFTIME(TIMEZONE('UTC', MIN(issue_time_utc)), '%Y-%m-%dT%H:%M:%SZ'),
                STRFTIME(TIMEZONE('UTC', MAX(issue_time_utc)), '%Y-%m-%dT%H:%M:%SZ'),
                SUM(CASE WHEN firms_n20_active THEN 1 ELSE 0 END)
            FROM read_parquet('{escaped_out}')
            """
        ).fetchone()
        assert meta is not None

        cams_rows = con.execute(
            f"""
            SELECT COALESCE(cams_source_mode, 'unavailable'), COUNT(*)
            FROM read_parquet('{escaped_out}')
            GROUP BY 1 ORDER BY 1
            """
        ).fetchall()
        w_rows = con.execute(
            f"""
            SELECT weather_future_source, COUNT(*)
            FROM read_parquet('{escaped_out}')
            GROUP BY 1 ORDER BY 1
            """
        ).fetchall()

        null_exprs = ", ".join(
            f"SUM(CASE WHEN {c.name} IS NULL THEN 1 ELSE 0 END) AS {c.name}" for c in FEATURE_SCHEMA
        )
        null_row = con.execute(f"SELECT {null_exprs} FROM read_parquet('{escaped_out}')").fetchone()
        assert null_row is not None
        null_counts = {
            spec.name: int(val or 0) for spec, val in zip(FEATURE_SCHEMA, null_row, strict=True)
        }

        return FeatureBuildSummary(
            generated_at_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            output_parquet_path=str(output_parquet_path),
            total_rows=int(meta[0]),
            usable_target_rows=int(meta[1] or 0),
            target_stations=target_ids,
            horizons_hours=horizon_list,
            allow_archive_future_weather=allow_archive_future_weather,
            min_issue_time_utc=str(meta[2]) if meta[2] is not None else None,
            max_issue_time_utc=str(meta[3]) if meta[3] is not None else None,
            cams_source_counts={str(r[0]): int(r[1]) for r in cams_rows},
            weather_future_source_counts={str(r[0]): int(r[1]) for r in w_rows},
            firms_n20_active_rows=int(meta[4] or 0),
            null_counts=null_counts,
        )
    finally:
        con.close()
