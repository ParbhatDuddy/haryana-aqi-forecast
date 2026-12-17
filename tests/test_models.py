"""Offline unit tests for Phase 4 purged splits, baselines, metrics, and LightGBM quantiles."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pytest

from haryana_aqi.models.baselines import (
    evaluate_cams_operational_baseline,
    evaluate_climatology_baseline,
)
from haryana_aqi.models.metrics import compute_quantile_metrics, enforce_non_crossing
from haryana_aqi.models.report import generate_phase4_artifacts
from haryana_aqi.models.splits import PurgedSplit, apply_purged_split


def test_purged_split_embargo_and_cross_horizon_leakage() -> None:
    """Verify >=72h embargo enforcement and strict target_time_utc <= train_end_utc."""
    with pytest.raises(ValueError, match="embargo"):
        PurgedSplit(
            name="bad",
            train_end_utc=datetime(2026, 1, 1, 0, 30, tzinfo=UTC),
            eval_start_utc=datetime(2026, 1, 2, 0, 30, tzinfo=UTC),
            eval_end_utc=datetime(2026, 1, 10, 0, 30, tzinfo=UTC),
            embargo_hours=72,
        )

    split = PurgedSplit(
        name="ok",
        train_end_utc=datetime(2026, 1, 1, 0, 30, tzinfo=UTC),
        eval_start_utc=datetime(2026, 1, 4, 0, 30, tzinfo=UTC),
        eval_end_utc=datetime(2026, 1, 10, 0, 30, tzinfo=UTC),
        embargo_hours=72,
    )
    # Issue at 2025-12-31 12:30Z: h=1 (target <= train_end) vs h=72 (target > train_end)
    t_issue = datetime(2025, 12, 31, 12, 30, tzinfo=UTC)
    t_eval = datetime(2026, 1, 5, 0, 30, tzinfo=UTC)
    issue_us = np.array(
        [
            int(t_issue.timestamp() * 1_000_000),
            int(t_issue.timestamp() * 1_000_000),
            int(t_eval.timestamp() * 1_000_000),
        ],
        dtype=np.int64,
    )
    target_us = np.array(
        [
            int((t_issue + timedelta(hours=1)).timestamp() * 1_000_000),
            int((t_issue + timedelta(hours=72)).timestamp() * 1_000_000),
            int((t_eval + timedelta(hours=72)).timestamp() * 1_000_000),
        ],
        dtype=np.int64,
    )
    tr, ev = apply_purged_split(issue_us, target_us, split)
    assert tr.tolist() == [True, False, False]
    assert ev.tolist() == [False, False, True]


def test_quantile_crossing_and_metrics() -> None:
    """Verify quantile-crossing repair and pinball/coverage calculations."""
    y = np.array([50.0, 100.0], dtype=np.float64)
    q10 = np.array([60.0, 80.0], dtype=np.float64)  # row 0 crosses q50
    q50 = np.array([50.0, 100.0], dtype=np.float64)
    q90 = np.array([70.0, 120.0], dtype=np.float64)

    s10, s50, s90, crossings = enforce_non_crossing(q10, q50, q90)
    assert crossings == 1
    assert s10[0] == 50.0 and s50[0] == 60.0 and s90[0] == 70.0

    m = compute_quantile_metrics(y, q10, q50, q90)
    assert m.n_obs == 2
    assert m.raw_crossing_count == 1
    assert m.coverage_80 == 1.0


def test_climatology_and_cams_operational_baseline() -> None:
    """Verify climatology uses train only and CAMS rejects historical_proxy."""
    tr_locs = np.array([10921, 10921], dtype=np.int64)
    tr_seas = np.array(["Winter (DJF)", "Winter (DJF)"])
    tr_hrs = np.array([8, 8], dtype=np.int64)
    tr_y = np.array([100.0, 120.0], dtype=np.float64)

    ev_locs = np.array([10921], dtype=np.int64)
    ev_seas = np.array(["Winter (DJF)"])
    ev_hrs = np.array([8], dtype=np.int64)
    ev_y = np.array([999.0], dtype=np.float64)

    _, q50, _, m = evaluate_climatology_baseline(
        train_locs=tr_locs,
        train_seasons=tr_seas,
        train_hours_ist=tr_hrs,
        train_y=tr_y,
        eval_locs=ev_locs,
        eval_seasons=ev_seas,
        eval_hours_ist=ev_hrs,
        eval_y=ev_y,
    )
    assert q50[0] == 110.0
    assert m.mae == 889.0

    cams_m = evaluate_cams_operational_baseline(
        y_true=np.array([100.0, 120.0], dtype=np.float64),
        cams_pm25_at_target=np.array([95.0, 115.0], dtype=np.float64),
        cams_source_mode=np.array(["historical_proxy", "unavailable"]),
    )
    assert cams_m.n_obs == 0


def test_end_to_end_phase4_on_synthetic_parquet(tmp_path: Path) -> None:
    """Run full Phase 4 pipeline on a compact synthetic Parquet."""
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

    summary, md_path, js_path = generate_phase4_artifacts(
        feature_parquet_path=pq_path,
        model_output_dir=tmp_path / "models",
        reports_dir=tmp_path / "reports",
        lgb_params={
            "learning_rate": 0.1,
            "num_leaves": 15,
            "min_child_samples": 5,
            "n_estimators": 10,
            "random_state": 42,
            "deterministic": True,
            "n_jobs": 1,
            "verbose": -1,
        },
        cv_folds=(cv_split,),
        holdout_split=ho_split,
    )
    assert md_path.exists()
    assert js_path.exists()
    parsed = json.loads(js_path.read_text(encoding="utf-8"))
    assert parsed["holdout"]["baselines"]["cams_operational"]["overall"]["n_obs"] == 0
    assert summary["holdout"]["models"]["exp_a_core_research"]["overall"]["n_obs"] > 0
    assert (tmp_path / "models" / "exp_a_core_research_q50.txt").exists()
