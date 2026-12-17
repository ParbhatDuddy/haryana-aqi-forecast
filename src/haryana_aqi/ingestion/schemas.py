"""Dataset-level schema, uniqueness, monotonicity, and timezone validators."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import UTC, datetime

from haryana_aqi.ingestion.firms_client import FirmsCanonicalDetection, FirmsRawDetection
from haryana_aqi.ingestion.open_meteo_client import (
    ArchiveWeatherRecord,
    CamsAirQualityRecord,
    OperationalForecastRecord,
)
from haryana_aqi.ingestion.openaq_client import RawOpenAQObservation
from haryana_aqi.ingestion.qc import AuxPollutantObservation, CanonicalOpenAQObservation


def _require_utc(dt_name: str, dt_val: object) -> None:
    if (
        not isinstance(dt_val, datetime)
        or dt_val.tzinfo is None
        or dt_val.utcoffset() != UTC.utcoffset(dt_val)
    ):
        raise ValueError(f"{dt_name} must be timezone-aware UTC datetime, got {dt_val!r}")


def validate_canonical_openaq_rows(rows: Sequence[CanonicalOpenAQObservation]) -> None:
    """Validate units (`ug/m3`), UTC tz, unique PKs, monotonic time per sensor, and QC bounds."""
    seen_pks: set[tuple[int, int, object]] = set()
    last_ts_by_sensor: dict[tuple[int, int], datetime] = {}

    for row in rows:
        _require_utc("canonical_timestamp_utc", row.canonical_timestamp_utc)
        _require_utc("weather_join_timestamp_utc", row.weather_join_timestamp_utc)
        if row.units != "ug/m3":
            raise ValueError(f"Expected PM2.5 units 'ug/m3', got {row.units!r}")
        if not row.qc_flags:
            raise ValueError("qc_flags must be non-empty")

        pk = (row.location_id, row.sensor_id, row.canonical_timestamp_utc)
        if pk in seen_pks:
            raise ValueError(f"Duplicate canonical OpenAQ primary key: {pk}")
        seen_pks.add(pk)

        sensor_key = (row.location_id, row.sensor_id)
        prev_ts = last_ts_by_sensor.get(sensor_key)
        if prev_ts is not None and row.canonical_timestamp_utc <= prev_ts:
            raise ValueError(
                f"Non-monotonic timestamp for {sensor_key}: "
                f"{row.canonical_timestamp_utc} <= {prev_ts}"
            )
        last_ts_by_sensor[sensor_key] = row.canonical_timestamp_utc

        if row.is_usable and (row.pm25_clean is None or not math.isfinite(row.pm25_clean)):
            raise ValueError(f"is_usable=True requires finite pm25_clean at {pk}")
        if not row.is_usable and row.pm25_clean is not None:
            raise ValueError(f"is_usable=False requires pm25_clean=None at {pk}")


def validate_raw_openaq_rows(rows: Sequence[RawOpenAQObservation]) -> None:
    """Validate UTC timestamps and uniqueness on raw OpenAQ records."""
    seen: set[tuple[int, object, str]] = set()
    for row in rows:
        _require_utc("raw_period_end_utc", row.raw_period_end_utc)
        pk = (row.sensor_id, row.raw_period_end_utc, row.raw_record_hash)
        if pk in seen:
            raise ValueError(f"Duplicate raw OpenAQ primary key: {pk}")
        seen.add(pk)


def validate_aux_pollutant_rows(rows: Sequence[AuxPollutantObservation]) -> None:
    """Validate long-format co-located pollutant rows."""
    seen: set[tuple[int, int, str, object]] = set()
    for row in rows:
        _require_utc("canonical_timestamp_utc", row.canonical_timestamp_utc)
        pk = (row.location_id, row.sensor_id, row.parameter, row.canonical_timestamp_utc)
        if pk in seen:
            raise ValueError(f"Duplicate aux pollutant PK: {pk}")
        seen.add(pk)


def validate_archive_weather_rows(rows: Sequence[ArchiveWeatherRecord]) -> None:
    """Validate ERA5 archive weather rows (UTC, uniqueness, physical bounds)."""
    seen: set[tuple[int, object]] = set()
    for row in rows:
        _require_utc("timestamp_utc", row.timestamp_utc)
        pk = (row.location_id, row.timestamp_utc)
        if pk in seen:
            raise ValueError(f"Duplicate archive weather PK: {pk}")
        seen.add(pk)
        if row.relative_humidity_2m_pct is not None and not (
            0.0 <= row.relative_humidity_2m_pct <= 100.0
        ):
            raise ValueError(f"Invalid RH% at {pk}: {row.relative_humidity_2m_pct}")
        if row.wind_speed_10m_ms is not None and row.wind_speed_10m_ms < 0.0:
            raise ValueError(f"Negative wind speed at {pk}: {row.wind_speed_10m_ms}")


def validate_operational_forecast_rows(rows: Sequence[OperationalForecastRecord]) -> None:
    """Validate /v1/forecast rows keyed by `(location_id, retrieved_at_utc, valid_time_utc)`."""
    seen: set[tuple[int, object, object]] = set()
    for row in rows:
        _require_utc("retrieved_at_utc", row.retrieved_at_utc)
        _require_utc("valid_time_utc", row.valid_time_utc)
        pk = (row.location_id, row.retrieved_at_utc, row.valid_time_utc)
        if pk in seen:
            raise ValueError(f"Duplicate forecast PK: {pk}")
        seen.add(pk)


def validate_cams_rows(rows: Sequence[CamsAirQualityRecord]) -> None:
    """Validate CAMS air quality rows."""
    seen: set[tuple[int, object, str]] = set()
    for row in rows:
        _require_utc("timestamp_utc", row.timestamp_utc)
        pk = (row.location_id, row.timestamp_utc, row.source_mode)
        if pk in seen:
            raise ValueError(f"Duplicate CAMS PK: {pk}")
        seen.add(pk)


def validate_firms_raw_rows(rows: Sequence[FirmsRawDetection]) -> None:
    """Validate raw FIRMS rows."""
    seen: set[tuple[str, str, object, float, float, str]] = set()
    for row in rows:
        _require_utc("acq_datetime_utc", row.acq_datetime_utc)
        pk = (
            row.product_source,
            row.satellite,
            row.acq_datetime_utc,
            row.latitude,
            row.longitude,
            row.version,
        )
        if pk in seen:
            raise ValueError(f"Duplicate FIRMS raw PK: {pk}")
        seen.add(pk)


def validate_firms_canonical_rows(rows: Sequence[FirmsCanonicalDetection]) -> None:
    """Validate deduplicated canonical FIRMS detections."""
    seen: set[tuple[str, object, float, float]] = set()
    for row in rows:
        _require_utc("acq_datetime_utc", row.acq_datetime_utc)
        pk = (row.satellite, row.acq_datetime_utc, row.canonical_lat, row.canonical_lon)
        if pk in seen:
            raise ValueError(f"Duplicate FIRMS canonical PK: {pk}")
        seen.add(pk)
