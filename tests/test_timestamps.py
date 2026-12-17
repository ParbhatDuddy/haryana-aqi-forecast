"""Regression tests for UTC/IST timestamp semantics, collisions, and weather joins."""

from __future__ import annotations

from datetime import UTC, datetime

from haryana_aqi.timestamps import (
    align_observation_to_weather_hour_utc,
    format_ist,
    normalize_hourly_records,
    parse_period_end_utc,
)


def test_cpcb_half_hour_utc_preserved_and_ist_boundaries() -> None:
    # 18:30Z is exact 00:00 IST next calendar day; must NOT truncate to 18:00Z (23:30 IST prev day).
    dt_from = datetime(2025, 10, 31, 17, 30, tzinfo=UTC)
    dt_to = datetime(2025, 10, 31, 18, 30, tzinfo=UTC)
    parsed = parse_period_end_utc(dt_from, dt_to)
    assert parsed == datetime(2025, 10, 31, 18, 30, tzinfo=UTC)
    assert format_ist(parsed) == "2025-11-01 00:00 IST"

    # CPCB series stays strictly on :30Z grid.
    norm = normalize_hourly_records(
        [
            (datetime(2025, 10, 31, 17, 30, tzinfo=UTC), 110.0),
            (datetime(2025, 10, 31, 18, 30, tzinfo=UTC), 125.0),
        ],
        provider_name="CPCB",
    )
    assert norm.canonical_minute_utc == 30
    assert sorted(norm.values_by_hour) == [
        datetime(2025, 10, 31, 17, 30, tzinfo=UTC),
        datetime(2025, 10, 31, 18, 30, tzinfo=UTC),
    ]
    assert norm.offset_collision_count == 0
    assert norm.duplicate_timestamp_count == 0


def test_non_cpcb_overlapping_00_and_30_windows_no_silent_overwrite() -> None:
    # Pre-2024-10-23 Clarity/AirGradient pattern: overlapping :00Z and :30Z, then :30Z continuous.
    records = [
        (datetime(2024, 10, 23, 13, 0, tzinfo=UTC), 40.0),
        (datetime(2024, 10, 23, 13, 30, tzinfo=UTC), 42.0),
        (datetime(2024, 10, 23, 14, 0, tzinfo=UTC), 50.0),
        (datetime(2024, 10, 23, 14, 30, tzinfo=UTC), 52.0),
        (datetime(2024, 10, 23, 15, 30, tzinfo=UTC), 61.0),
        (datetime(2024, 10, 23, 16, 30, tzinfo=UTC), 65.0),
    ]
    norm = normalize_hourly_records(records, provider_name="Clarity")
    assert norm.canonical_minute_utc == 30
    assert norm.offset_collision_count == 2
    assert norm.offset_records_excluded_count == 2
    assert norm.values_by_hour[datetime(2024, 10, 23, 13, 30, tzinfo=UTC)] == 42.0
    assert norm.values_by_hour[datetime(2024, 10, 23, 14, 30, tzinfo=UTC)] == 52.0
    assert len(norm.values_by_hour) == 4


def test_duplicate_timestamps_resolved_deterministically_with_audit_counts() -> None:
    ts1 = datetime(2025, 11, 1, 2, 30, tzinfo=UTC)
    ts2 = datetime(2025, 11, 1, 3, 30, tzinfo=UTC)
    norm = normalize_hourly_records(
        [
            (ts1, 80.0),
            (ts1, 80.0),  # exact duplicate, identical value
            (ts2, 90.0),
            (ts2, 100.0),  # duplicate with conflicting values -> mean (95.0), conflict logged
        ],
        provider_name="CPCB",
    )
    assert norm.raw_records_count == 4
    assert norm.duplicate_timestamp_count == 2
    assert norm.duplicate_value_conflict_count == 1
    assert norm.values_by_hour[ts1] == 80.0
    assert norm.values_by_hour[ts2] == 95.0


def test_leakage_safe_hourly_weather_alignment_for_cpcb_and_utc_feeds() -> None:
    # CPCB period [19:30Z, 20:30Z) -> joins to 20:00Z (midpoint, strictly <= 20:30Z obs end)
    cpcb_end = datetime(2025, 2, 18, 20, 30, tzinfo=UTC)
    weather_ts = align_observation_to_weather_hour_utc(cpcb_end)
    assert weather_ts == datetime(2025, 2, 18, 20, 0, tzinfo=UTC)
    assert weather_ts <= cpcb_end

    # UTC-aligned :00Z feed maps 1:1 to :00Z weather hour
    utc_end = datetime(2025, 2, 18, 20, 0, tzinfo=UTC)
    assert align_observation_to_weather_hour_utc(utc_end) == utc_end
