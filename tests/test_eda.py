"""Offline unit tests for Phase 2 EDA DuckDB queries, SVG charts, and report generation."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from haryana_aqi.config import StationsConfig, StationSpec
from haryana_aqi.eda import generate_phase2_artifacts, run_eda_analysis


def _build_synthetic_duckdb(db_path: Path) -> StationsConfig:
    """Create a minimal synthetic DuckDB database with all 8 Phase 1 views."""
    con = duckdb.connect(str(db_path))
    con.execute("SET TimeZone = 'UTC'")
    try:
        con.execute(
            """
            CREATE TABLE openaq_raw_observations (
                location_id BIGINT,
                sensor_id BIGINT,
                parameter VARCHAR,
                units VARCHAR,
                provider_name VARCHAR,
                raw_period_start_utc TIMESTAMPTZ,
                raw_period_end_utc TIMESTAMPTZ,
                raw_minute_utc BIGINT,
                raw_value DOUBLE,
                is_canonical_grid BOOLEAN,
                raw_qc_flags VARCHAR[],
                source_chunk_id VARCHAR,
                raw_record_hash VARCHAR,
                ingested_at_utc TIMESTAMPTZ
            );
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
            CREATE TABLE openaq_aux_pollutants (
                location_id BIGINT,
                sensor_id BIGINT,
                parameter VARCHAR,
                units VARCHAR,
                canonical_timestamp_utc TIMESTAMPTZ,
                raw_value DOUBLE,
                clean_value DOUBLE,
                qc_flag VARCHAR,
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
            CREATE TABLE firms_raw_detections (
                product_source VARCHAR,
                product_tier VARCHAR,
                satellite VARCHAR,
                instrument VARCHAR,
                acq_date DATE,
                acq_time_utc VARCHAR,
                acq_datetime_utc TIMESTAMPTZ,
                latitude DOUBLE,
                longitude DOUBLE,
                bright_ti4 DOUBLE,
                bright_ti5 DOUBLE,
                scan DOUBLE,
                track DOUBLE,
                frp DOUBLE,
                confidence VARCHAR,
                version VARCHAR,
                daynight VARCHAR,
                ingested_at_utc TIMESTAMPTZ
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

        t0 = datetime(2025, 10, 15, 0, 30, tzinfo=UTC)
        now = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
        for h in range(48):
            ts_30 = t0 + timedelta(hours=h)
            ts_00 = ts_30 - timedelta(minutes=30)
            is_outage = 10 <= h <= 13  # 4-hour outage
            for loc_id, base in [(10921, 90.0), (233415, 45.0)]:
                pm_val = None if is_outage else base + float(h % 12) * 5.0
                flag = "MISSING_HOUR" if is_outage else "VALID"
                usable = not is_outage
                con.execute(
                    "INSERT INTO openaq_canonical_observations "
                    "VALUES (?, ?, ?, ?, 'ug/m3', ?, ?, ?, ?, '', ?, ?)",
                    [
                        loc_id,
                        loc_id + 1,
                        ts_30,
                        ts_00,
                        pm_val,
                        pm_val,
                        [flag],
                        flag,
                        usable,
                        now,
                    ],
                )
                if usable:
                    con.execute(
                        "INSERT INTO openaq_raw_observations "
                        "VALUES (?, ?, 'pm25', 'ug/m3', 'CPCB', ?, ?, 30, ?, "
                        "TRUE, ?, 'c1', 'h1', ?)",
                        [loc_id, loc_id + 1, ts_00, ts_30, pm_val, ["VALID"], now],
                    )
                    con.execute(
                        "INSERT INTO openaq_aux_pollutants "
                        "VALUES (?, ?, 'no2', 'ug/m3', ?, 20.0, 20.0, 'VALID', TRUE, ?)",
                        [loc_id, loc_id + 2, ts_30, now],
                    )
                con.execute(
                    "INSERT INTO open_meteo_archive_weather VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        loc_id,
                        ts_00,
                        25.0 - (h % 8),
                        55.0,
                        1012.0,
                        0.0,
                        2.5,
                        300.0,
                        300.0 + (h % 6) * 200.0,
                        now,
                    ],
                )
                con.execute(
                    "INSERT INTO open_meteo_cams_air_quality "
                    "VALUES (?, ?, ?, 100.0, 30.0, 40.0, 'historical', ?)",
                    [loc_id, ts_00, (pm_val or 80.0) + 5.0, now],
                )

        # Insert a couple of FIRMS detections upwind of 10921 (NW)
        for day_off in range(2):
            acq = datetime(2025, 10, 15, 8, 0, tzinfo=UTC) + timedelta(days=day_off)
            con.execute(
                "INSERT INTO firms_fire_detections VALUES "
                "('N20', ?, 29.5, 76.2, 'VIIRS_NOAA20_SP', 'SP', FALSE, 'SP_ONLY', "
                "320.0, 290.0, 12.5, 'n', '2.0', 'D', ?)",
                [acq, now],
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
                aux_pollutants=["no2"],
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
                aux_pollutants=["no2"],
            ),
        ]
    )


def test_eda_analysis_and_artifacts(tmp_path: Path) -> None:
    """Verify DuckDB EDA metrics, SVG chart generation, and report outputs offline."""
    db_path = tmp_path / "synthetic.duckdb"
    stations_cfg = _build_synthetic_duckdb(db_path)

    summary = run_eda_analysis(db_path=db_path, stations_cfg=stations_cfg)
    assert len(summary.station_coverage) == 2
    by_id = {s.location_id: s for s in summary.station_coverage}
    assert by_id[10921].total_hours == 48
    assert by_id[10921].usable_hours == 44
    assert by_id[10921].missing_hours == 4
    assert by_id[10921].max_outage_hours == 4
    assert by_id[10921].outage_count == 1
    assert summary.cams_vs_obs_summary["n_obs"] == 88

    reports_dir = tmp_path / "reports" / "phase_2"
    _, md_path, json_path, chart_paths = generate_phase2_artifacts(
        db_path=db_path,
        stations_cfg=stations_cfg,
        reports_dir=reports_dir,
    )
    assert md_path.exists()
    assert json_path.exists()
    assert len(chart_paths) == 7
    for cp in chart_paths:
        assert cp.exists()
        text = cp.read_text(encoding="utf-8")
        assert "<svg " in text
        assert "</svg>" in text

    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(parsed["station_coverage"]) == 2
    md_text = md_path.read_text(encoding="utf-8")
    assert "Phase 2 — Exploratory Data Analysis (EDA) Report" in md_text
    assert "Forecasting Readiness Assessment" in md_text
