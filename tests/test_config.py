"""Unit tests for configuration loading and secret redaction."""

from __future__ import annotations

import logging
from pathlib import Path

from haryana_aqi.config import load_config, load_env_settings, load_stations_config
from haryana_aqi.logging import SecretRedactionFilter


def test_load_default_configs() -> None:
    cfg = load_config()
    assert cfg.project.name == "haryana-aqi-forecast"
    assert cfg.project.storage_timezone == "UTC"
    assert cfg.project.display_timezone == "Asia/Kolkata"
    assert len(cfg.regions.cities) == 18
    assert cfg.apis.openaq.max_radius_m == 25000
    assert cfg.apis.nasa_firms.max_day_range == 5
    categories = [bp.category for bp in cfg.cpcb_pm25_breakpoints]
    assert categories == [
        "Good",
        "Satisfactory",
        "Moderately Polluted",
        "Poor",
        "Very Poor",
        "Severe",
    ]


def test_env_settings_and_log_redaction(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENAQ_API_KEY=super-secret-openaq-123\nFIRMS_MAP_KEY=super-secret-firms-456\n",
        encoding="utf-8",
    )
    env = load_env_settings(env_file=env_file)
    assert env.has_openaq_key() is True
    assert env.has_firms_key() is True

    redactor = SecretRedactionFilter(secrets=env.active_secret_values())
    record = logging.LogRecord(
        name="haryana_aqi.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Failed header with key=%s and firms=%s",
        args=("super-secret-openaq-123", "super-secret-firms-456"),
        exc_info=None,
    )
    assert redactor.filter(record) is True
    rendered = record.getMessage()
    assert "super-secret-openaq-123" not in rendered
    assert "super-secret-firms-456" not in rendered
    assert rendered.count("***REDACTED***") == 2


def test_stations_config_aux_pollutants_are_strings() -> None:
    """Ensure YAML 1.1 `no` is parsed as string `'no'`, never boolean `False`."""
    stations_cfg = load_stations_config()
    assert len(stations_cfg.stations) == 8
    for st in stations_cfg.stations:
        assert all(isinstance(p, str) for p in st.aux_pollutants)
        if not st.pm25_only:
            assert "no" in st.aux_pollutants
