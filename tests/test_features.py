"""Offline unit tests for Phase 3 leakage-safe feature engineering."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from haryana_aqi.config import StationsConfig, StationSpec
from haryana_aqi.features import build_feature_dataset, generate_phase3_artifacts


def _create_phase3_test_db(db_path: Path, *, include_firms: bool = True) -> StationsConfig:
    """Create a synthetic DuckDB with known leakage, CAMS overlap, wind, and FIRMS cases."""
    con = duckdb.connect(str(db_path))
    con.execute("SET TimeZone = 'UTC'")
    try:
        con.execute(
            """
            CREATE TABLE openaq_canonical_observations (
                location_id BIGINT,
                sensor_id BIGINT,
                canonical_timestamp_utc TIMESTAMPTZ,
                weather_join_timestamp_utc TIMESTAMPTZ,
                units VARCHAR,
                pm25_raw DOUBLE,
                pm25_clean DOUBLE,
                qc_flags VARCHAR[],
                primary_qc_flag VARCHAR,
                qc_detail VARCHAR,
                is_usable BOOLEAN,
                ingested_at_utc TIMESTAMPTZ
            );
            CREATE TABLE open_meteo_archive_weather (
                location_id BIGINT,
                timestamp_utc TIMESTAMPTZ,
                temperature_2m_c DOUBLE,
                relative_humidity_2m_pct DOUBLE,
                surface_pressure_hpa DOUBLE,
                precipitation_mm DOUBLE,
                wind_speed_10m_ms DOUBLE,
                wind_direction_10m_deg DOUBLE,
                boundary_layer_height_m DOUBLE,
                ingested_at_utc TIMESTAMPTZ
            );
            CREATE TABLE open_meteo_cams_air_quality (
                location_id BIGINT,
                timestamp_utc TIMESTAMPTZ,
                pm2_5_ug_m3 DOUBLE,
                pm10_ug_m3 DOUBLE,
                nitrogen_dioxide_ug_m3 DOUBLE,
                ozone_ug_m3 DOUBLE,
                source_mode VARCHAR,
                retrieved_at_utc TIMESTAMPTZ
            );
            CREATE TABLE open_meteo_operational_forecasts (
                location_id BIGINT,
                retrieved_at_utc TIMESTAMPTZ,
                valid_time_utc TIMESTAMPTZ,
                lead_hours BIGINT,
                temperature_2m_c DOUBLE,
                relative_humidity_2m_pct DOUBLE,
                surface_pressure_hpa DOUBLE,
                precipitation_mm DOUBLE,
                wind_speed_10m_ms DOUBLE,
                wind_direction_10m_deg DOUBLE,
                boundary_layer_height_m DOUBLE
            );
            CREATE TABLE firms_fire_detections (
                satellite VARCHAR,
                acq_datetime_utc TIMESTAMPTZ,
                canonical_lat DOUBLE,
                canonical_lon DOUBLE,
                product_source VARCHAR,
                product_tier VARCHAR,
                matched_nrt_flag BOOLEAN,
                source_provenance VARCHAR,
                bright_ti4 DOUBLE,
                bright_ti5 DOUBLE,
                frp DOUBLE,
                confidence VARCHAR,
                version VARCHAR,
                daynight VARCHAR,
                ingested_at_utc TIMESTAMPTZ
            );
            """
        )

        # 10 hours: 2025-11-01 00:30Z .. 09:30Z (for 1h, 6h horizons)
        t0 = datetime(2025, 11, 1, 0, 30, tzinfo=UTC)
        now = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
        for h in range(10):
            ts_30 = t0 + timedelta(hours=h)
            ts_00 = ts_30 - timedelta(minutes=30)
            # Core station 10921: distinct values per hour so any future leakage is obvious
            pm_core = 100.0 + float(h) * 10.0
            # Neighbor core station 233415 and supporting 8118
            pm_nbr = 50.0 + float(h) * 5.0
            pm_8118 = 200.0 + float(h) * 20.0
            for loc_id, pm_val in [(10921, pm_core), (233415, pm_nbr), (8118, pm_8118)]:
                con.execute(
                    "INSERT INTO openaq_canonical_observations "
                    "VALUES (?, ?, ?, ?, 'ug/m3', ?, ?, ['VALID'], 'VALID', '', TRUE, ?)",
                    [loc_id, loc_id + 1, ts_30, ts_00, pm_val, pm_val, now],
                )
                # Wind FROM West (270 deg) at 4.0 m/s for h <= 4, FROM North (0 deg) for h >= 5
                wdir = 270.0 if h <= 4 else 0.0
                con.execute(
                    "INSERT INTO open_meteo_archive_weather "
                    "VALUES (?, ?, ?, 60.0, 1010.0, 0.0, 4.0, ?, 500.0, ?)",
                    [loc_id, ts_00, 20.0 + float(h), wdir, now],
                )
                # Overlapping CAMS historical + operational_forecast at every timestamp
                con.execute(
                    "INSERT INTO open_meteo_cams_air_quality "
                    "VALUES (?, ?, ?, 110.0, 25.0, 35.0, 'historical', ?)",
                    [loc_id, ts_00, 70.0 + float(h), now],
                )
                con.execute(
                    "INSERT INTO open_meteo_cams_air_quality "
                    "VALUES (?, ?, ?, 120.0, 26.0, 36.0, 'operational_forecast', ?)",
                    [loc_id, ts_00, 80.0 + float(h), t0 + timedelta(hours=2)],
                )

        # Operational forecast issued at t0+2h (02:30Z) valid for 03:00Z (h=1 from 02:30Z)
        con.execute(
            "INSERT INTO open_meteo_operational_forecasts "
            "VALUES (10921, ?, ?, 1, 99.5, 45.0, 1012.0, 0.0, 3.0, 180.0, 600.0)",
            [t0 + timedelta(hours=2), t0 + timedelta(hours=3) - timedelta(minutes=30)],
        )

        if include_firms:
            # 1) N20 fire West of 10921 (upwind when wdir=270) at 2025-10-30 08:00Z (for bounds)
            con.execute(
                "INSERT INTO firms_fire_detections VALUES "
                "('N20', ?, 28.42, 76.20, 'VIIRS_NOAA20_SP', 'SP', FALSE, 'SP_ONLY', "
                "320.0, 290.0, 10.0, 'n', '2.0', 'D', ?)",
                [datetime(2025, 10, 28, 0, 0, tzinfo=UTC), now],
            )
            # 2) N20 fire West of 10921 at 03:40Z (AFTER 03:30Z issue_time, SAME 03:00Z hour!)
            # Must NOT appear at issue_time=03:30Z, MUST appear at issue_time=04:30Z.
            con.execute(
                "INSERT INTO firms_fire_detections VALUES "
                "('N20', ?, 28.42, 76.20, 'VIIRS_NOAA20_SP', 'SP', FALSE, 'SP_ONLY', "
                "320.0, 290.0, 25.0, 'n', '2.0', 'D', ?)",
                [datetime(2025, 11, 1, 3, 40, tzinfo=UTC), now],
            )
            # 3) SNPP (N) fire at 02:00Z — must be ignored since only N20 is used
            con.execute(
                "INSERT INTO firms_fire_detections VALUES "
                "('N', ?, 28.42, 76.20, 'VIIRS_SNPP_SP', 'SP', FALSE, 'SP_ONLY', "
                "320.0, 290.0, 999.0, 'n', '2.0', 'D', ?)",
                [datetime(2025, 11, 1, 2, 0, tzinfo=UTC), now],
            )
    finally:
        con.close()

    return StationsConfig(
        stations=[
            StationSpec(
                location_id=10921,
                name="NISE Gwal Pahari",
                city="Gurugram",
                state="Haryana",
                subregion="haryana_ncr",
                role="core_target",
                provider="CPCB",
                owner="IMD",
                latitude=28.4227,
                longitude=77.1489,
                primary_pm25_sensor_id=10922,
            ),
            StationSpec(
                location_id=233415,
                name="Sector 22",
                city="Chandigarh",
                state="Chandigarh",
                subregion="chandigarh_tricity",
                role="core_target",
                provider="CPCB",
                owner="CPCC",
                latitude=30.7356,
                longitude=76.7757,
                primary_pm25_sensor_id=233416,
            ),
            StationSpec(
                location_id=8118,
                name="New Delhi",
                city="Delhi",
                state="Delhi",
                subregion="delhi_ncr",
                role="supporting_historical",
                provider="AirNow",
                owner="Unknown",
                latitude=28.6358,
                longitude=77.2245,
                primary_pm25_sensor_id=8119,
                pm25_only=True,
                integer_resolution=True,
            ),
        ]
    )


def test_phase3_leakage_cams_wind_and_firms(tmp_path: Path) -> None:
    """Verify point-in-time cutoffs, CAMS deduplication, u/v wind, and FIRMS exclusion."""
    db_path = tmp_path / "p3.duckdb"
    stations_cfg = _create_phase3_test_db(db_path, include_firms=True)
    out_pq = tmp_path / "features.parquet"

    summary = build_feature_dataset(
        db_path=db_path,
        stations_cfg=stations_cfg,
        output_parquet_path=out_pq,
        horizons=[1, 6],
        allow_archive_future_weather=True,
    )
    assert summary.target_stations == [10921, 233415]
    assert 8118 not in summary.target_stations

    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    esc = str(out_pq).replace("'", "''")
    # 1) Uniqueness on (location_id, issue_time_utc, horizon_hours) despite CAMS overlap
    dup_cnt = con.execute(
        f"""
        SELECT COUNT(*) - COUNT(DISTINCT (location_id, issue_time_utc, horizon_hours))
        FROM read_parquet('{esc}')
        """
    ).fetchone()
    assert dup_cnt is not None and dup_cnt[0] == 0

    # 2) At issue_time=02:30Z, h=1: operational forecast (retrieved_at=02:30Z) is chosen
    row_op = con.execute(
        f"""
        SELECT
            target_pm25_clean, pm25_lag_0h, supporting_8118_pm25_0h,
            issue_wind_u_10m_ms, issue_wind_v_10m_ms,
            target_temp_2m_c, weather_future_source, weather_is_archive_proxy,
            cams_pm25_at_issue, cams_pm25_at_target, cams_source_mode
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 02:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    assert row_op is not None
    assert row_op[0] == 130.0  # h=3 target
    assert row_op[1] == 120.0  # h=2 at issue_time (no future leak)
    assert row_op[2] == 240.0  # 8118 at h=2
    # Wind FROM 270 deg (West) at 4.0 m/s -> blowing East: u=+4.0, v~0.0
    assert math.isclose(float(row_op[3]), 4.0, abs_tol=1e-6)
    assert math.isclose(float(row_op[4]), 0.0, abs_tol=1e-6)
    assert row_op[5] == 99.5
    assert row_op[6] == "operational_forecast"
    assert row_op[7] is False
    assert row_op[8] == 72.0  # CAMS historical at issue
    assert row_op[9] == 83.0  # CAMS operational_forecast (retrieved <= 02:30Z) at target
    assert row_op[10] == "operational_forecast"

    # 3) FIRMS same-bucket future detection at 03:40Z must NOT appear at 03:30Z, MUST at 04:30Z
    f_0330 = con.execute(
        f"""
        SELECT firms_n20_active, fire_count_300km_24h, upwind_fire_frp_300km_24h
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 03:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    f_0430 = con.execute(
        f"""
        SELECT firms_n20_active, fire_count_300km_24h, upwind_fire_frp_300km_24h
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 04:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    assert f_0330 == (True, 0, 0.0)
    assert f_0430 == (True, 1, 25.0)  # N20 25.0 MW upwind West; SNPP 999.0 MW ignored
    con.close()


def test_phase3_missing_firms_and_unavailable_future_weather(tmp_path: Path) -> None:
    """Verify missing FIRMS yields NULL (not 0) and strict NWP mode marks unavailable weather."""
    db_path = tmp_path / "p3_missing.duckdb"
    stations_cfg = _create_phase3_test_db(db_path, include_firms=False)
    out_pq = tmp_path / "features_strict.parquet"

    build_feature_dataset(
        db_path=db_path,
        stations_cfg=stations_cfg,
        output_parquet_path=out_pq,
        horizons=[1],
        allow_archive_future_weather=False,
    )

    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    esc = str(out_pq).replace("'", "''")
    # At 00:30Z, no operational forecast exists -> target weather must be NULL & unavailable
    row = con.execute(
        f"""
        SELECT
            firms_n20_active, fire_count_300km_24h,
            weather_future_source, weather_is_archive_proxy, target_temp_2m_c,
            cams_pm25_at_target
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 00:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    assert row is not None
    assert row[0] is False
    assert row[1] is None
    assert row[2] == "unavailable"
    assert row[3] is False
    assert row[4] is None
    assert row[5] is None
    con.close()


def test_phase3_report_and_leakage_audit_generation(tmp_path: Path) -> None:
    """Verify report, JSON summary, and leakage audit markdown generation."""
    db_path = tmp_path / "p3_rep.duckdb"
    stations_cfg = _create_phase3_test_db(db_path, include_firms=True)
    _, rep, js, audit = generate_phase3_artifacts(
        db_path=db_path,
        stations_cfg=stations_cfg,
        output_parquet_path=tmp_path / "out.parquet",
        reports_dir=tmp_path / "reports",
        leakage_audit_path=tmp_path / "leakage_audit.md",
    )
    assert rep.exists() and "Feature Schema & Null Audit" in rep.read_text(encoding="utf-8")
    assert js.exists()
    assert audit.exists() and "Point-in-Time Leakage Audit" in audit.read_text(encoding="utf-8")


def test_cams_future_leakage_strictly_prevented(tmp_path: Path) -> None:
    """Verify historical CAMS never leaks into target_time_utc > issue_time_utc."""
    db_path = tmp_path / "p3_cams.duckdb"
    stations_cfg = _create_phase3_test_db(db_path, include_firms=True)

    # Remove operational_forecast for h >= 4 (04:00Z onward) and keep historical everywhere
    con = duckdb.connect(str(db_path))
    con.execute("SET TimeZone = 'UTC'")
    con.execute(
        "DELETE FROM open_meteo_cams_air_quality "
        "WHERE source_mode = 'operational_forecast' "
        "AND timestamp_utc >= TIMESTAMPTZ '2025-11-01 04:00:00Z'"
    )
    con.close()

    out_pq = tmp_path / "features_cams.parquet"
    # Even with allow_archive_future_weather=True, historical CAMS must NEVER populate target
    build_feature_dataset(
        db_path=db_path,
        stations_cfg=stations_cfg,
        output_parquet_path=out_pq,
        horizons=[1, 6],
        allow_archive_future_weather=True,
    )

    rcon = duckdb.connect(":memory:")
    rcon.execute("SET TimeZone = 'UTC'")
    esc = str(out_pq).replace("'", "''")

    # Case 1 & 6: Historical exists at 04:00Z+, operational does not -> NULL & unavailable
    r_no_op = rcon.execute(
        f"""
        SELECT cams_pm25_at_issue, cams_pm25_at_target, cams_pm10_at_target,
               cams_no2_at_target, cams_o3_at_target, cams_source_mode, cams_retrieved_at_utc
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 03:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    assert r_no_op == (73.0, None, None, None, None, "unavailable", None)

    # Case 2: Operational at 01:00Z retrieved_at=02:30Z > issue_time=00:30Z -> NULL
    r_after = rcon.execute(
        f"""
        SELECT cams_pm25_at_issue, cams_pm25_at_target, cams_source_mode, cams_retrieved_at_utc
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 00:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    assert r_after == (70.0, None, "unavailable", None)

    # Case 3 & 5: Operational retrieved_at=02:30Z <= issue_time=02:30Z, target=03:00Z -> used;
    # Historical at issue_time=02:30Z -> cams_pm25_at_issue=72.0
    r_ok = rcon.execute(
        f"""
        SELECT cams_pm25_at_issue, cams_pm25_at_target, cams_source_mode
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 02:30:00Z'
          AND horizon_hours = 1
        """
    ).fetchone()
    assert r_ok == (72.0, 83.0, "operational_forecast")

    # Case 4: Target timestamp (08:30Z, h=6 from 02:30Z) outside operational coverage -> NULL
    r_oob = rcon.execute(
        f"""
        SELECT cams_pm25_at_target, cams_source_mode, cams_retrieved_at_utc
        FROM read_parquet('{esc}')
        WHERE location_id = 10921
          AND issue_time_utc = TIMESTAMPTZ '2025-11-01 02:30:00Z'
          AND horizon_hours = 6
        """
    ).fetchone()
    assert r_oob == (None, "unavailable", None)

    # Zero historical_proxy provenance anywhere in the dataset
    proxy_cnt = rcon.execute(
        f"SELECT COUNT(*) FROM read_parquet('{esc}') WHERE cams_source_mode = 'historical_proxy'"
    ).fetchone()
    assert proxy_cnt == (0,)
    rcon.close()
