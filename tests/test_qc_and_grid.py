"""Offline unit tests for canonical `:30Z` grid generation and station-aware QC rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from haryana_aqi.config import QCConfig, StationQCConfig, StationSpec
from haryana_aqi.ingestion.openaq_client import RawOpenAQObservation
from haryana_aqi.ingestion.qc import build_canonical_pm25_observations
from haryana_aqi.ingestion.schemas import validate_canonical_openaq_rows


def _make_station(
    *,
    location_id: int = 6963,
    sensor_id: int = 14259006,
    lat: float = 29.307814,
    lon: float = 76.337619,
    review_ceiling: float = 1000.0,
    hard_fault_ceiling: float = 3000.0,
    suspect_run_hours: int = 6,
    confirmed_run_hours: int = 12,
    keep_unresolved_extreme: bool = False,
) -> StationSpec:
    return StationSpec(
        location_id=location_id,
        name="Test Station",
        city="Jind",
        state="Haryana",
        subregion="central_west_haryana",
        role="core_target",
        provider="CPCB",
        owner="HSPCB",
        latitude=lat,
        longitude=lon,
        primary_pm25_sensor_id=sensor_id,
        qc=StationQCConfig(
            review_ceiling=review_ceiling,
            hard_fault_ceiling=hard_fault_ceiling,
            suspect_run_hours=suspect_run_hours,
            confirmed_run_hours=confirmed_run_hours,
            keep_unresolved_extreme=keep_unresolved_extreme,
        ),
    )


def _raw_obs(
    ts: datetime,
    val: float | None,
    *,
    location_id: int = 6963,
    sensor_id: int = 14259006,
    hash_suffix: str = "a",
) -> RawOpenAQObservation:
    return RawOpenAQObservation(
        location_id=location_id,
        sensor_id=sensor_id,
        parameter="pm25",
        units="ug/m3",
        provider_name="CPCB",
        raw_period_start_utc=ts - timedelta(hours=1),
        raw_period_end_utc=ts,
        raw_minute_utc=ts.minute,
        raw_value=val,
        is_canonical_grid=(ts.minute == 30),
        raw_qc_flags=[] if ts.minute == 30 else ["OFFSET_GRID_EXCLUDED"],
        source_chunk_id="test",
        raw_record_hash=f"{ts.isoformat()}_{hash_suffix}",
        ingested_at_utc=datetime(2026, 12, 17, 0, 0, tzinfo=UTC),
    )


def test_missing_null_present_and_failed_chunk_boundaries() -> None:
    """Distinguish MISSING_HOUR, NULL_MEASUREMENT, VALID, and omit failed chunks."""
    station = _make_station()
    t0 = datetime(2026, 1, 1, 0, 30, tzinfo=UTC)
    # t0: valid, t1 (01:30Z): absent (MISSING_HOUR), t2 (02:30Z): explicit null,
    # t3 (03:30Z): in failed chunk -> must NOT become MISSING_HOUR, t4 (04:30Z): valid
    raw = [
        _raw_obs(t0, 110.0),
        _raw_obs(t0 + timedelta(hours=2), None),
        _raw_obs(t0 + timedelta(hours=4), 125.0),
    ]
    failed_win = [(datetime(2026, 1, 1, 3, 0, tzinfo=UTC), datetime(2026, 1, 1, 4, 0, tzinfo=UTC))]
    rows = build_canonical_pm25_observations(
        station=station,
        raw_observations=raw,
        qc_cfg=QCConfig(),
        window_start_utc=datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
        window_end_utc=datetime(2026, 1, 1, 5, 0, tzinfo=UTC),
        failed_chunk_windows=failed_win,
    )
    validate_canonical_openaq_rows(rows)
    by_ts = {r.canonical_timestamp_utc: r for r in rows}

    assert len(rows) == 4  # t3 excluded because its chunk failed
    assert (t0 + timedelta(hours=3)) not in by_ts

    assert by_ts[t0].primary_qc_flag == "VALID"
    assert by_ts[t0].pm25_raw == 110.0
    assert by_ts[t0].pm25_clean == 110.0
    assert by_ts[t0].is_usable is True

    r_miss = by_ts[t0 + timedelta(hours=1)]
    assert r_miss.primary_qc_flag == "MISSING_HOUR"
    assert r_miss.pm25_raw is None
    assert r_miss.pm25_clean is None
    assert r_miss.is_usable is False

    r_null = by_ts[t0 + timedelta(hours=2)]
    assert r_null.primary_qc_flag == "NULL_MEASUREMENT"
    assert r_null.pm25_raw is None
    assert r_null.pm25_clean is None
    assert r_null.is_usable is False


def test_duplicate_conflict_and_station_aware_extreme_classification() -> None:
    """Distinguish DUPLICATE_CONFLICT, INVALID_VALUE, and Jind EXTREME_UNRESOLVED."""
    station = _make_station(review_ceiling=1000.0, hard_fault_ceiling=3000.0)
    t0 = datetime(2026, 5, 2, 16, 30, tzinfo=UTC)
    raw = [
        # t0: conflicting duplicates
        _raw_obs(t0, 50.0, hash_suffix="1"),
        _raw_obs(t0, 75.0, hash_suffix="2"),
        # t1: negative sentinel
        _raw_obs(t0 + timedelta(hours=1), -100.0),
        # t2: Jind 1230 followed by smooth decay 809 -> 563 -> 234 (EXTREME_UNRESOLVED)
        _raw_obs(t0 + timedelta(hours=2), 1230.0),
        _raw_obs(t0 + timedelta(hours=3), 809.0),
        _raw_obs(t0 + timedelta(hours=4), 563.0),
        _raw_obs(t0 + timedelta(hours=5), 234.0),
        # t6..t8: isolated spike 20 -> 1650 -> 15 (INVALID_VALUE)
        _raw_obs(t0 + timedelta(hours=6), 20.0),
        _raw_obs(t0 + timedelta(hours=7), 1650.0),
        _raw_obs(t0 + timedelta(hours=8), 15.0),
        # t9: > hard_fault_ceiling (INVALID_VALUE)
        _raw_obs(t0 + timedelta(hours=9), 50100.0),
    ]
    rows = build_canonical_pm25_observations(
        station=station,
        raw_observations=raw,
        qc_cfg=QCConfig(),
        window_start_utc=t0 - timedelta(minutes=30),
        window_end_utc=t0 + timedelta(hours=10),
    )
    validate_canonical_openaq_rows(rows)
    by_ts = {r.canonical_timestamp_utc: r for r in rows}

    assert by_ts[t0].primary_qc_flag == "DUPLICATE_CONFLICT"
    assert by_ts[t0].is_usable is False

    assert by_ts[t0 + timedelta(hours=1)].primary_qc_flag == "INVALID_VALUE"
    assert by_ts[t0 + timedelta(hours=1)].pm25_raw == -100.0
    assert by_ts[t0 + timedelta(hours=1)].pm25_clean is None

    jind_1230 = by_ts[t0 + timedelta(hours=2)]
    assert jind_1230.primary_qc_flag == "EXTREME_UNRESOLVED"
    assert jind_1230.pm25_raw == 1230.0
    assert jind_1230.pm25_clean is None
    assert jind_1230.is_usable is False

    iso_1650 = by_ts[t0 + timedelta(hours=7)]
    assert iso_1650.primary_qc_flag == "INVALID_VALUE"
    assert "CONFIRMED_EXTREME_FAULT_ISOLATED" in iso_1650.qc_detail

    fault_50k = by_ts[t0 + timedelta(hours=9)]
    assert fault_50k.primary_qc_flag == "INVALID_VALUE"
    assert "CONFIRMED_EXTREME_FAULT_CEILING" in fault_50k.qc_detail


def test_stuck_suspect_usable_vs_corroborated_stuck_confirmed() -> None:
    """STUCK_SUSPECT stays usable; STUCK_CONFIRMED requires aux + neighbor divergence."""
    station = _make_station(
        location_id=10921,
        sensor_id=12235707,
        lat=28.422681,
        lon=77.148944,
        suspect_run_hours=6,
        confirmed_run_hours=12,
    )
    neighbor = _make_station(
        location_id=3410004,
        sensor_id=12238725,
        lat=28.3153,
        lon=76.9143,  # ~26 km away (< 35 km)
    )
    t0 = datetime(2026, 3, 1, 0, 30, tzinfo=UTC)
    hours = [t0 + timedelta(hours=i) for i in range(12)]
    raw = [_raw_obs(ts, 88.0, location_id=10921, sensor_id=12235707) for ts in hours]

    # Case 1: Only neighbor varies (no aux) -> MUST stay STUCK_SUSPECT & usable!
    neighbor_map = {ts: float(50 + idx * 12) for idx, ts in enumerate(hours)}
    rows_suspect = build_canonical_pm25_observations(
        station=station,
        raw_observations=raw,
        qc_cfg=QCConfig(),
        window_start_utc=t0 - timedelta(minutes=30),
        window_end_utc=t0 + timedelta(hours=12),
        aux_series=None,
        neighbor_series={neighbor.location_id: (neighbor, neighbor_map)},
    )
    assert all(r.primary_qc_flag == "STUCK_SUSPECT" for r in rows_suspect)
    assert all(r.is_usable and r.pm25_clean == 88.0 for r in rows_suspect)

    # Case 2: Both co-located pm10 AND neighbor pm25 vary -> STUCK_CONFIRMED!
    aux_series = {"pm10": {ts: float(120 + idx * 15) for idx, ts in enumerate(hours)}}
    rows_confirmed = build_canonical_pm25_observations(
        station=station,
        raw_observations=raw,
        qc_cfg=QCConfig(),
        window_start_utc=t0 - timedelta(minutes=30),
        window_end_utc=t0 + timedelta(hours=12),
        aux_series=aux_series,
        neighbor_series={neighbor.location_id: (neighbor, neighbor_map)},
    )
    validate_canonical_openaq_rows(rows_confirmed)
    assert all(r.primary_qc_flag == "STUCK_CONFIRMED" for r in rows_confirmed)
    assert all(
        (not r.is_usable) and r.pm25_clean is None and r.pm25_raw == 88.0 for r in rows_confirmed
    )
