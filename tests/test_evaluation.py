"""Offline unit tests for Phase 5 CPCB AQI evaluation, charts, and report."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from haryana_aqi.config import load_config
from haryana_aqi.evaluation.aqi import compute_aqi_category_metrics, pm25_to_cpcb_category
from haryana_aqi.evaluation.report import generate_phase5_artifacts
from haryana_aqi.models.splits import PurgedSplit


def test_cpcb_aqi_category_mapping_and_confusion() -> None:
    """Verify official CPCB PM2.5 breakpoint mapping and confusion matrix."""
    bps = load_config().cpcb_pm25_breakpoints
    assert pm25_to_cpcb_category(15.0, bps) == "Good"
    assert pm25_to_cpcb_category(45.0, bps) == "Satisfactory"
    assert pm25_to_cpcb_category(75.0, bps) == "Moderately Polluted"
    assert pm25_to_cpcb_category(105.0, bps) == "Poor"
    assert pm25_to_cpcb_category(180.0, bps) == "Very Poor"
    assert pm25_to_cpcb_category(310.0, bps) == "Severe"

    y_true = np.array([20.0, 50.0, 260.0, 300.0], dtype=np.float64)
    y_pred = np.array([25.0, 70.0, 270.0, 200.0], dtype=np.float64)
    m = compute_aqi_category_metrics(y_true, y_pred, bps)
    assert m.n_obs == 4
    assert m.exact_accuracy == 0.5
    assert m.within_one_accuracy == 1.0
    assert m.severe_support == 2
    assert m.severe_recall == 0.5
    assert m.severe_precision == 1.0


def test_phase5_artifacts_on_synthetic_data(tmp_path: Path) -> None:
    """Verify Phase 5 evaluation, SVG charts, and Markdown report on synthetic Phase 4 output."""
    from datetime import UTC, datetime, timedelta

    import duckdb

    from haryana_aqi.models.report import generate_phase4_artifacts

    pq_path = tmp_path / "features.parquet"
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    con.execute(
        """
        CREATE TABLE feat (
            location_id BIGINT, issue_time_utc TIMESTAMPTZ, horizon_hours BIGINT,
            target_time_utc TIMESTAMPTZ, target_pm25_clean DOUBLE, target_is_usable BOOLEAN,
            pm25_lag_0h DOUBLE, pm25_lag_1h DOUBLE, pm25_lag_2h DOUBLE, pm25_lag_3h DOUBLE,
            pm25_lag_6h DOUBLE, pm25_lag_12h DOUBLE, pm25_lag_24h DOUBLE, pm25_lag_48h DOUBLE,
            pm25_lag_168h DOUBLE, pm25_roll_mean_24h DOUBLE, pm25_roll_std_24h DOUBLE,
            pm25_roll_max_24h DOUBLE, pm25_roll_mean_168h DOUBLE, pm25_usable_frac_24h DOUBLE,
            target_hour_ist INT, target_hour_sin DOUBLE, target_hour_cos DOUBLE,
            target_dow_ist INT, target_is_weekend BOOLEAN, target_month_ist INT,
            target_season_ist VARCHAR,
            issue_temp_2m_c DOUBLE, issue_rh_2m_pct DOUBLE, issue_pressure_hpa DOUBLE,
            issue_precip_mm DOUBLE, issue_wind_speed_10m_ms DOUBLE, issue_wind_u_10m_ms DOUBLE,
            issue_wind_v_10m_ms DOUBLE, issue_blh_m DOUBLE, issue_ventilation_m2_s DOUBLE,
            target_temp_2m_c DOUBLE, target_rh_2m_pct DOUBLE, target_pressure_hpa DOUBLE,
            target_precip_mm DOUBLE, target_wind_speed_10m_ms DOUBLE, target_wind_u_10m_ms DOUBLE,
            target_wind_v_10m_ms DOUBLE, target_blh_m DOUBLE, target_ventilation_m2_s DOUBLE,
            weather_future_source VARCHAR, weather_is_archive_proxy BOOLEAN,
            neighbor_mean_pm25_0h DOUBLE, neighbor_usable_count_0h BIGINT,
            neighbor_mean_pm25_24h DOUBLE, supporting_8118_pm25_0h DOUBLE,
            firms_n20_active BOOLEAN, fire_count_150km_24h BIGINT, fire_frp_150km_24h DOUBLE,
            fire_count_300km_24h BIGINT, fire_frp_300km_24h DOUBLE, fire_count_300km_72h BIGINT,
            fire_frp_300km_72h DOUBLE, upwind_fire_count_300km_24h BIGINT,
            upwind_fire_frp_300km_24h DOUBLE, upwind_fire_count_300km_72h BIGINT,
            upwind_fire_frp_300km_72h DOUBLE,
            cams_pm25_at_issue DOUBLE, cams_pm25_at_target DOUBLE, cams_pm10_at_target DOUBLE,
            cams_no2_at_target DOUBLE, cams_o3_at_target DOUBLE,
            cams_source_mode VARCHAR, cams_retrieved_at_utc TIMESTAMPTZ
        )
        """
    )
    t0 = datetime(2026, 1, 1, 0, 30, tzinfo=UTC)
    rows: list[tuple[object, ...]] = []
    for day in range(25):
        for hr in (0, 6, 12, 18):
            ts = t0 + timedelta(days=day, hours=hr)
            for loc in (10921, 233415):
                for hz in (1, 24):
                    tgt_ts = ts + timedelta(hours=hz)
                    val = 80.0 + float(day % 7) * 5.0 + float(hz) * 0.5
                    rows.append(
                        (
                            loc,
                            ts,
                            hz,
                            tgt_ts,
                            val,
                            True,
                            val - 2.0,
                            val - 3.0,
                            val - 4.0,
                            val - 5.0,
                            val - 6.0,
                            val - 7.0,
                            val - 8.0,
                            val - 9.0,
                            val - 10.0,
                            val - 3.0,
                            5.0,
                            val + 10.0,
                            val - 4.0,
                            1.0,
                            (hr + 5) % 24,
                            0.5,
                            0.5,
                            1,
                            False,
                            1,
                            "Winter (DJF)",
                            15.0,
                            60.0,
                            1015.0,
                            0.0,
                            2.5,
                            2.0,
                            -1.5,
                            400.0,
                            1000.0,
                            16.0,
                            58.0,
                            1014.0,
                            0.0,
                            2.8,
                            2.1,
                            -1.8,
                            450.0,
                            1260.0,
                            "era5_archive_proxy",
                            True,
                            val - 1.0,
                            1,
                            val - 5.0,
                            val + 3.0,
                            True,
                            2,
                            12.0,
                            5,
                            30.0,
                            10,
                            60.0,
                            3,
                            20.0,
                            6,
                            40.0,
                            75.0,
                            None,
                            None,
                            None,
                            None,
                            "unavailable",
                            None,
                        )
                    )
    con.executemany("INSERT INTO feat VALUES (" + ", ".join(["?"] * 69) + ")", rows)
    esc = str(pq_path).replace("'", "''")
    con.execute(f"COPY feat TO '{esc}' (FORMAT PARQUET)")
    con.close()

    cv_split = PurgedSplit(
        name="cv_test",
        train_end_utc=t0 + timedelta(days=10),
        eval_start_utc=t0 + timedelta(days=14),
        eval_end_utc=t0 + timedelta(days=18),
        embargo_hours=72,
    )
    ho_split = PurgedSplit(
        name="holdout_test",
        train_end_utc=t0 + timedelta(days=18),
        eval_start_utc=t0 + timedelta(days=22),
        eval_end_utc=t0 + timedelta(days=26),
        embargo_hours=72,
    )
    lgb_params = {
        "learning_rate": 0.1,
        "num_leaves": 15,
        "min_child_samples": 5,
        "n_estimators": 10,
        "random_state": 42,
        "deterministic": True,
        "n_jobs": 1,
        "verbose": -1,
    }
    _, _, p4_js = generate_phase4_artifacts(
        feature_parquet_path=pq_path,
        model_output_dir=tmp_path / "models",
        reports_dir=tmp_path / "p4_reports",
        lgb_params=lgb_params,
        cv_folds=(cv_split,),
        holdout_split=ho_split,
    )

    bps = load_config().cpcb_pm25_breakpoints
    _, md_path, p5_js, charts = generate_phase5_artifacts(
        feature_parquet_path=pq_path,
        phase4_summary_path=p4_js,
        model_dir=tmp_path / "models",
        breakpoints=bps,
        docs_report_path=tmp_path / "docs" / "evaluation_results.md",
        docs_figures_dir=tmp_path / "docs" / "figures",
        reports_dir=tmp_path / "p5_reports",
        holdout_split=ho_split,
        lgb_params=lgb_params,
        run_no_neighbors_ablation=True,
    )
    assert md_path.exists()
    assert "Limitations" in md_path.read_text(encoding="utf-8")
    assert p5_js.exists()
    parsed = json.loads(p5_js.read_text(encoding="utf-8"))
    assert "sens_c5_no_neighbors" in parsed["holdout_models"]
    assert len(charts) == 5
    for cp in charts:
        assert cp.exists() and "<svg " in cp.read_text(encoding="utf-8")
