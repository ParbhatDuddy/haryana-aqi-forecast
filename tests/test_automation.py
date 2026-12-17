"""Offline unit tests for Phase 7 daily 72h forecast, scorecard, staleness, and gate."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import lightgbm as lgb  # type: ignore[import-untyped]
import numpy as np
import pytest

from haryana_aqi.automation import (
    check_data_staleness,
    check_payload_size,
    generate_daily_forecast_artifacts,
    should_promote_model,
)
from haryana_aqi.config import StationsConfig, StationSpec, load_config
from haryana_aqi.models.trainer import EXPERIMENT_CONFIGS


def test_retrain_metric_gate() -> None:
    """Verify metric gate blocks worse models and allows equal/better models."""
    assert should_promote_model(candidate_mae=35.0, incumbent_mae=None) is True
    assert should_promote_model(candidate_mae=35.0, incumbent_mae=36.7) is True
    assert should_promote_model(candidate_mae=36.7, incumbent_mae=36.7) is True
    assert should_promote_model(candidate_mae=37.0, incumbent_mae=36.7) is False
    assert should_promote_model(candidate_mae=float("nan"), incumbent_mae=36.7) is False


def test_staleness_and_size_guard(tmp_path: Path) -> None:
    """Verify staleness check and payload size guard."""
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert check_data_staleness(
        latest_obs_utc=now - timedelta(hours=3), reference_utc=now, max_staleness_hours=24.0
    ) == (True, 3.0)
    assert check_data_staleness(
        latest_obs_utc=now - timedelta(hours=30), reference_utc=now, max_staleness_hours=24.0
    ) == (False, 30.0)
    assert check_data_staleness(latest_obs_utc=None, reference_utc=now) == (False, None)

    p = tmp_path / "big.json"
    p.write_text("x" * 200, encoding="utf-8")
    assert check_payload_size([p], max_bytes=500) == 200
    with pytest.raises(ValueError, match="exceeds limit"):
        check_payload_size([p], max_bytes=100)


def test_daily_forecast_and_scorecard_offline(tmp_path: Path) -> None:
    """Verify 72h forecast JSON, CPCB AQI categories, and yesterday scorecard offline."""
    db_path = tmp_path / "fc.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute("SET TimeZone = 'UTC'")
    con.execute(
        """
        CREATE TABLE openaq_canonical_observations (
            location_id BIGINT, canonical_timestamp_utc TIMESTAMPTZ,
            pm25_clean DOUBLE, is_usable BOOLEAN
        );
        CREATE TABLE open_meteo_archive_weather (
            location_id BIGINT, timestamp_utc TIMESTAMPTZ, wind_direction_10m_deg DOUBLE
        );
        CREATE TABLE firms_fire_detections (
            satellite VARCHAR, acq_datetime_utc TIMESTAMPTZ,
            canonical_lat DOUBLE, canonical_lon DOUBLE, frp DOUBLE
        );
        """
    )
    t_latest = datetime(2026, 12, 17, 10, 30, tzinfo=UTC)
    for h in range(48):
        ts = t_latest - timedelta(hours=h)
        con.execute(
            "INSERT INTO openaq_canonical_observations VALUES (10921, ?, ?, TRUE)",
            [ts, 80.0 + float(h % 10)],
        )
    con.execute(
        "INSERT INTO open_meteo_archive_weather VALUES (10921, ?, 270.0)",
        [t_latest - timedelta(minutes=30)],
    )
    con.execute(
        "INSERT INTO firms_fire_detections VALUES ('N20', ?, 28.4, 76.5, 15.0)",
        [t_latest - timedelta(hours=10)],
    )
    con.close()

    # Train tiny dummy boosters for exp_a_core_research
    n_feats = len(EXPERIMENT_CONFIGS["exp_a_core_research"].features)
    model_dir = tmp_path / "models"
    model_dir.mkdir()
    x_dummy = np.random.default_rng(42).normal(size=(40, n_feats))
    y_dummy = np.linspace(40.0, 120.0, 40)
    for alpha, qtag in ((0.1, "q10"), (0.5, "q50"), (0.9, "q90")):
        _lgb: Any = lgb
        ds = _lgb.Dataset(x_dummy, label=y_dummy)
        b = _lgb.train(
            {"objective": "quantile", "alpha": alpha, "verbose": -1, "n_jobs": 1},
            ds,
            num_boost_round=5,
        )
        b.save_model(str(model_dir / f"exp_a_core_research_{qtag}.txt"))

    prev_fc = tmp_path / "prev.json"
    prev_fc.write_text(
        json.dumps(
            {
                "issued_at_utc": (t_latest - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "stations": [
                    {
                        "location_id": 10921,
                        "forecast_72h": [
                            {
                                "target_time_utc": t_latest.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "q10": 60.0,
                                "q50": 82.0,
                                "q90": 110.0,
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    stations_cfg = StationsConfig(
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
            )
        ]
    )
    bps = load_config().cpcb_pm25_breakpoints
    out_dir = tmp_path / "pub"
    payload, paths = generate_daily_forecast_artifacts(
        db_path=db_path,
        stations_cfg=stations_cfg,
        breakpoints=bps,
        model_dir=model_dir,
        output_dir=out_dir,
        previous_forecast_path=prev_fc,
        reference_utc=t_latest + timedelta(hours=2),
    )
    assert len(paths) == 3
    assert payload["staleness_check"]["is_fresh"] is True
    fc72 = payload["stations"][0]["forecast_72h"]
    assert len(fc72) == 72
    assert all(pt["q10"] <= pt["q50"] <= pt["q90"] for pt in fc72)
    sc = json.loads((out_dir / "scorecard.json").read_text(encoding="utf-8"))
    assert sc["available"] is True
    assert sc["n_matched"] == 1
