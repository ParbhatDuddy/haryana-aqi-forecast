"""OpenAQ v3 Phase 1 ingestion client preserving raw timestamps and chunk provenance."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
from pydantic import BaseModel, SecretStr

from haryana_aqi.config import OpenAQConfig
from haryana_aqi.discovery.openaq_coverage import OpenAQHourRecord, OpenAQLocation
from haryana_aqi.http_base import ApiAuthError, ApiRequestError, CachedHttpClient
from haryana_aqi.timestamps import ensure_utc

logger = logging.getLogger(__name__)


class OpenAQFailedChunk(BaseModel):
    """Failed 90-day OpenAQ chunk tracked explicitly rather than treated as missing data."""

    location_id: int
    sensor_id: int
    parameter: str
    chunk_start_utc: datetime
    chunk_end_utc: datetime
    error_code: int | None
    retry_count: int
    error_message: str


class RawOpenAQObservation(BaseModel):
    """Immutable raw hourly OpenAQ record preserving original UTC timestamps and values."""

    location_id: int
    sensor_id: int
    parameter: str
    units: str
    provider_name: str
    raw_period_start_utc: datetime | None
    raw_period_end_utc: datetime
    raw_minute_utc: int
    raw_value: float | None
    is_canonical_grid: bool
    raw_qc_flags: list[str]
    source_chunk_id: str
    raw_record_hash: str
    ingested_at_utc: datetime


class OpenAQSensorFetchResult(BaseModel):
    """Result of chunked ingestion for one sensor (distinguishing failed chunks)."""

    location_id: int
    sensor_id: int
    parameter: str
    units: str
    raw_observations: list[RawOpenAQObservation]
    total_chunks: int
    completed_chunks: int
    failed_chunks: list[OpenAQFailedChunk]

    @property
    def is_complete(self) -> bool:
        """True only when every requested chunk succeeded."""
        return len(self.failed_chunks) == 0


class OpenAQIngestionClient:
    """Rate-limited OpenAQ v3 ingestion client for approved stations."""

    def __init__(
        self,
        api_key: SecretStr,
        config: OpenAQConfig,
        cache_dir: Path,
        *,
        manifest_path: Path | None = None,
        http_client: httpx.Client | None = None,
        refresh: bool = False,
        min_request_interval_seconds: float | None = None,
        on_retry: Callable[[int, int, int | None, float], None] | None = None,
    ) -> None:
        raw_key = api_key.get_secret_value().strip()
        if not raw_key:
            raise ApiAuthError("OPENAQ_API_KEY is empty. Register at explore.openaq.org.")
        self._config = config
        self._transport = CachedHttpClient(
            source="openaq",
            base_url=config.base_url,
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            safe_requests_per_minute=config.safe_requests_per_minute,
            timeout_seconds=config.timeout_seconds,
            max_retries=config.max_retries,
            backoff_base_seconds=config.backoff_base_seconds,
            max_backoff_seconds=config.max_backoff_seconds,
            secrets=[raw_key],
            headers={"X-API-Key": raw_key, "Accept": "application/json"},
            http_client=http_client,
            refresh=refresh,
            min_request_interval_seconds=min_request_interval_seconds,
            on_retry=on_retry,
        )

    def set_on_retry(self, callback: Callable[[int, int, int | None, float], None] | None) -> None:
        """Attach or clear live retry callback."""
        self._transport.set_on_retry(callback)

    def __enter__(self) -> OpenAQIngestionClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close underlying HTTP client."""
        self._transport.close()

    def fetch_location_metadata(self, location_id: int) -> OpenAQLocation | None:
        """Fetch `/v3/locations/{location_id}` to resolve co-located pollutant sensor IDs."""
        payload = self._transport.get_json(f"/locations/{location_id}", {})
        results: object = payload.get("results", [])
        if isinstance(results, list) and results:
            return OpenAQLocation.model_validate(results[0])
        return None

    def _fetch_single_window(
        self,
        sensor_id: int,
        *,
        window_start_utc: datetime,
        window_end_utc: datetime,
        max_pages: int,
    ) -> list[OpenAQHourRecord]:
        limit = self._config.max_limit
        page = 1
        records: list[OpenAQHourRecord] = []
        seen_ts: set[datetime] = set()
        from_iso = ensure_utc(window_start_utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        to_iso = ensure_utc(window_end_utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        while page <= max_pages:
            params: dict[str, Any] = {
                "datetime_from": from_iso,
                "datetime_to": to_iso,
                "limit": limit,
                "page": page,
            }
            payload = self._transport.get_json(f"/sensors/{sensor_id}/hours", params)
            raw_results: object = payload.get("results", [])
            if not isinstance(raw_results, list) or not raw_results:
                break

            items = cast(list[object], raw_results)
            new_ts = 0
            for item in items:
                parsed = OpenAQHourRecord.model_validate(item)
                records.append(parsed)
                ts = parsed.period_end_utc()
                if ts is not None and ts not in seen_ts:
                    seen_ts.add(ts)
                    new_ts += 1

            if len(items) < limit or new_ts == 0:
                break
            page += 1

        return records

    def fetch_sensor_hours(
        self,
        *,
        location_id: int,
        sensor_id: int,
        parameter: str,
        default_units: str,
        provider_name: str,
        datetime_from: datetime,
        datetime_to: datetime,
        chunk_days: int = 90,
        max_pages_per_chunk: int = 10,
        max_failed_chunks: int = 3,
        canonical_minute_utc: int = 30,
        ingested_at_utc: datetime | None = None,
    ) -> OpenAQSensorFetchResult:
        """Fetch hourly measurements in `chunk_days` windows preserving raw timestamps."""
        start_utc = ensure_utc(datetime_from)
        end_utc = ensure_utc(datetime_to)
        ingested_ts = ensure_utc(ingested_at_utc or datetime.now(UTC))

        if end_utc <= start_utc:
            return OpenAQSensorFetchResult(
                location_id=location_id,
                sensor_id=sensor_id,
                parameter=parameter,
                units=default_units,
                raw_observations=[],
                total_chunks=0,
                completed_chunks=0,
                failed_chunks=[],
            )

        windows: list[tuple[datetime, datetime]] = []
        cursor = start_utc
        step = timedelta(days=chunk_days)
        while cursor < end_utc:
            nxt = min(cursor + step, end_utc)
            windows.append((cursor, nxt))
            cursor = nxt

        raw_obs: list[RawOpenAQObservation] = []
        failed_chunks: list[OpenAQFailedChunk] = []
        completed_chunks = 0
        seen_boundary_keys: set[tuple[datetime, float | None]] = set()
        resolved_units = default_units

        for w_start, w_end in windows:
            chunk_id = f"{w_start.strftime('%Y%m%dT%H%MZ')}_{w_end.strftime('%Y%m%dT%H%MZ')}"
            try:
                recs = self._fetch_single_window(
                    sensor_id,
                    window_start_utc=w_start,
                    window_end_utc=w_end,
                    max_pages=max_pages_per_chunk,
                )
            except ApiRequestError as exc:
                failed_chunks.append(
                    OpenAQFailedChunk(
                        location_id=location_id,
                        sensor_id=sensor_id,
                        parameter=parameter,
                        chunk_start_utc=w_start,
                        chunk_end_utc=w_end,
                        error_code=exc.status_code,
                        retry_count=exc.retry_count,
                        error_message=str(exc),
                    )
                )
                logger.warning(
                    "OpenAQ chunk failed for loc=%d sensor=%d (%s): %s",
                    location_id,
                    sensor_id,
                    chunk_id,
                    exc,
                )
                if len(failed_chunks) >= max_failed_chunks:
                    break
                continue

            completed_chunks += 1
            for rec in recs:
                end_ts = rec.period_end_utc()
                if end_ts is None:
                    continue
                if end_ts in (w_start, w_end):
                    b_key = (end_ts, rec.value)
                    if b_key in seen_boundary_keys:
                        continue
                    seen_boundary_keys.add(b_key)

                start_ts: datetime | None = None
                if rec.datetime_from is not None:
                    start_ts = ensure_utc(rec.datetime_from.utc)
                elif rec.period is not None and rec.period.datetime_from is not None:
                    start_ts = ensure_utc(rec.period.datetime_from.utc)

                units = (
                    rec.parameter.units
                    if rec.parameter is not None and rec.parameter.units
                    else default_units
                )
                if units == "µg/m³":
                    units = "ug/m3"
                resolved_units = units

                is_canonical = end_ts.minute == canonical_minute_utc
                raw_flags = [] if is_canonical else ["OFFSET_GRID_EXCLUDED"]
                hash_input = (
                    f"{sensor_id}|{end_ts.isoformat()}|{rec.value}|{parameter}|{units}"
                ).encode()
                rec_hash = hashlib.sha256(hash_input).hexdigest()[:16]

                raw_obs.append(
                    RawOpenAQObservation(
                        location_id=location_id,
                        sensor_id=sensor_id,
                        parameter=parameter,
                        units=units,
                        provider_name=provider_name,
                        raw_period_start_utc=start_ts,
                        raw_period_end_utc=end_ts,
                        raw_minute_utc=end_ts.minute,
                        raw_value=rec.value,
                        is_canonical_grid=is_canonical,
                        raw_qc_flags=raw_flags,
                        source_chunk_id=chunk_id,
                        raw_record_hash=rec_hash,
                        ingested_at_utc=ingested_ts,
                    )
                )

        return OpenAQSensorFetchResult(
            location_id=location_id,
            sensor_id=sensor_id,
            parameter=parameter,
            units=resolved_units,
            raw_observations=raw_obs,
            total_chunks=len(windows),
            completed_chunks=completed_chunks,
            failed_chunks=failed_chunks,
        )
