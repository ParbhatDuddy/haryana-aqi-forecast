"""NASA FIRMS Area CSV ingestion client with deterministic SP/NRT 1-to-1 matching."""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field, SecretStr

from haryana_aqi.config import FirmsIngestionConfig, NasaFirmsConfig
from haryana_aqi.http_base import ApiAuthError, CachedHttpClient
from haryana_aqi.timestamps import ensure_utc


class FirmsAvailabilityWindow(BaseModel):
    """Availability metadata returned by `/api/data_availability/csv`."""

    data_id: str
    min_date: date
    max_date: date


class FirmsRawDetection(BaseModel):
    """Immutable raw VIIRS fire detection preserving SP and NRT independently."""

    product_source: str
    product_tier: Literal["SP", "NRT"]
    satellite: str
    instrument: str
    acq_date: date
    acq_time_utc: str
    acq_datetime_utc: datetime
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    bright_ti4: float = Field(gt=0.0)
    bright_ti5: float = Field(gt=0.0)
    scan: float = Field(ge=0.0)
    track: float = Field(ge=0.0)
    frp: float = Field(ge=0.0)
    confidence: str
    version: str
    daynight: str
    ingested_at_utc: datetime


class FirmsCanonicalDetection(BaseModel):
    """Deduplicated canonical fire detection preferring SP over NRT within tolerance."""

    satellite: str
    acq_datetime_utc: datetime
    canonical_lat: float = Field(ge=-90.0, le=90.0)
    canonical_lon: float = Field(ge=-180.0, le=180.0)
    product_source: str
    product_tier: Literal["SP", "NRT"]
    matched_nrt_flag: bool
    source_provenance: str
    bright_ti4: float
    bright_ti5: float
    frp: float
    confidence: str
    version: str
    daynight: str
    ingested_at_utc: datetime


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_r_m = 6_371_000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * earth_r_m * math.asin(math.sqrt(a))


def _parse_acq_datetime_utc(acq_date_str: str, acq_time_str: str) -> tuple[date, str, datetime]:
    d = date.fromisoformat(acq_date_str.strip())
    hhmm = acq_time_str.strip().zfill(4)
    hour = int(hhmm[:2])
    minute = int(hhmm[2:4])
    dt = datetime(d.year, d.month, d.day, hour, minute, 0, tzinfo=UTC)
    return d, hhmm, dt


def _product_tier(source: str) -> Literal["SP", "NRT"]:
    return "SP" if source.upper().endswith("_SP") else "NRT"


def plan_firms_date_chunks(
    *,
    start_date: date,
    end_date: date,
    sp_source: str,
    nrt_source: str,
    sp_max_date: date | None,
    day_range: int = 5,
) -> list[tuple[str, date, int]]:
    """Split `[start_date, end_date]` into `<= 5`-day `(source, chunk_start, days)` calls."""
    if end_date < start_date:
        return []
    chunks: list[tuple[str, date, int]] = []

    def _emit_range(src: str, r_start: date, r_end: date) -> None:
        cursor = r_start
        while cursor <= r_end:
            span = min(day_range, (r_end - cursor).days + 1)
            chunks.append((src, cursor, span))
            cursor = cursor + timedelta(days=span)

    if sp_max_date is None or end_date <= sp_max_date:
        if sp_max_date is None:
            _emit_range(nrt_source, start_date, end_date)
        else:
            _emit_range(sp_source, start_date, end_date)
    elif start_date > sp_max_date:
        _emit_range(nrt_source, start_date, end_date)
    else:
        _emit_range(sp_source, start_date, sp_max_date)
        _emit_range(nrt_source, sp_max_date + timedelta(days=1), end_date)
    return chunks


def match_sp_and_nrt(
    raw_detections: list[FirmsRawDetection],
    *,
    tolerance_meters: float = 500.0,
) -> list[FirmsCanonicalDetection]:
    """Deterministically deduplicate SP and NRT detections 1-to-1 within `(satellite, acq_dt)`.

    Sorting candidate `(sp, nrt)` edges by `(distance_m, sp_lat, sp_lon, nrt_lat, nrt_lon,
    -sp_frp, -nrt_frp)` makes matching 100% order-independent.
    """
    within_tier_dedup: dict[
        tuple[str, datetime, float, float, Literal["SP", "NRT"]], FirmsRawDetection
    ] = {}
    for det in raw_detections:
        key = (det.satellite, det.acq_datetime_utc, det.latitude, det.longitude, det.product_tier)
        prev = within_tier_dedup.get(key)
        if prev is None or (det.frp, det.version) > (prev.frp, prev.version):
            within_tier_dedup[key] = det

    buckets: dict[tuple[str, datetime], dict[Literal["SP", "NRT"], list[FirmsRawDetection]]] = {}
    for det in within_tier_dedup.values():
        b = buckets.setdefault((det.satellite, det.acq_datetime_utc), {"SP": [], "NRT": []})
        b[det.product_tier].append(det)

    canonical: list[FirmsCanonicalDetection] = []
    for (_sat, _acq_dt), group in sorted(buckets.items()):
        sp_list = sorted(group["SP"], key=lambda d: (d.latitude, d.longitude, -d.frp))
        nrt_list = sorted(group["NRT"], key=lambda d: (d.latitude, d.longitude, -d.frp))

        edges: list[tuple[float, float, float, float, float, float, float, int, int]] = []
        for i, sp in enumerate(sp_list):
            for j, nrt in enumerate(nrt_list):
                dist = _haversine_meters(sp.latitude, sp.longitude, nrt.latitude, nrt.longitude)
                if dist <= tolerance_meters:
                    edges.append(
                        (
                            dist,
                            sp.latitude,
                            sp.longitude,
                            nrt.latitude,
                            nrt.longitude,
                            -sp.frp,
                            -nrt.frp,
                            i,
                            j,
                        )
                    )
        edges.sort()

        matched_sp: dict[int, FirmsRawDetection] = {}
        matched_nrt_indices: set[int] = set()
        for edge in edges:
            i, j = edge[7], edge[8]
            if i in matched_sp or j in matched_nrt_indices:
                continue
            matched_sp[i] = nrt_list[j]
            matched_nrt_indices.add(j)

        for i, sp in enumerate(sp_list):
            nrt_match = matched_sp.get(i)
            provenance = (
                f"{sp.product_source} (superseded {nrt_match.product_source})"
                if nrt_match is not None
                else sp.product_source
            )
            canonical.append(
                FirmsCanonicalDetection(
                    satellite=sp.satellite,
                    acq_datetime_utc=sp.acq_datetime_utc,
                    canonical_lat=sp.latitude,
                    canonical_lon=sp.longitude,
                    product_source=sp.product_source,
                    product_tier="SP",
                    matched_nrt_flag=nrt_match is not None,
                    source_provenance=provenance,
                    bright_ti4=sp.bright_ti4,
                    bright_ti5=sp.bright_ti5,
                    frp=sp.frp,
                    confidence=sp.confidence,
                    version=sp.version,
                    daynight=sp.daynight,
                    ingested_at_utc=sp.ingested_at_utc,
                )
            )

        for j, nrt in enumerate(nrt_list):
            if j in matched_nrt_indices:
                continue
            canonical.append(
                FirmsCanonicalDetection(
                    satellite=nrt.satellite,
                    acq_datetime_utc=nrt.acq_datetime_utc,
                    canonical_lat=nrt.latitude,
                    canonical_lon=nrt.longitude,
                    product_source=nrt.product_source,
                    product_tier="NRT",
                    matched_nrt_flag=False,
                    source_provenance=nrt.product_source,
                    bright_ti4=nrt.bright_ti4,
                    bright_ti5=nrt.bright_ti5,
                    frp=nrt.frp,
                    confidence=nrt.confidence,
                    version=nrt.version,
                    daynight=nrt.daynight,
                    ingested_at_utc=nrt.ingested_at_utc,
                )
            )

    canonical.sort(
        key=lambda c: (c.acq_datetime_utc, c.satellite, c.canonical_lat, c.canonical_lon)
    )
    return canonical


class NasaFirmsClient:
    """Client for NASA FIRMS Data Availability and Area CSV endpoints."""

    def __init__(
        self,
        map_key: SecretStr,
        api_config: NasaFirmsConfig,
        ingestion_config: FirmsIngestionConfig,
        cache_dir: Path,
        *,
        manifest_path: Path | None = None,
        http_client: httpx.Client | None = None,
        refresh: bool = False,
        min_request_interval_seconds: float | None = None,
        on_retry: Callable[[int, int, int | None, float], None] | None = None,
    ) -> None:
        raw_key = map_key.get_secret_value().strip()
        if not raw_key:
            raise ApiAuthError("FIRMS_MAP_KEY is empty. Register at firms.modaps.eosdis.nasa.gov.")
        self._map_key = raw_key
        self._api_cfg = api_config
        self._ing_cfg = ingestion_config
        self._transport = CachedHttpClient(
            source="nasa_firms",
            base_url="https://firms.modaps.eosdis.nasa.gov",
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            safe_requests_per_minute=200,
            secrets=[raw_key],
            http_client=http_client,
            refresh=refresh,
            min_request_interval_seconds=min_request_interval_seconds,
            on_retry=on_retry,
        )

    def set_on_retry(self, callback: Callable[[int, int, int | None, float], None] | None) -> None:
        """Attach or clear live retry callback."""
        self._transport.set_on_retry(callback)

    def __enter__(self) -> NasaFirmsClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close underlying HTTP client."""
        self._transport.close()

    def fetch_availability(self, source: str) -> FirmsAvailabilityWindow | None:
        """Query `/api/data_availability/csv/[MAP_KEY]/[SOURCE]`."""
        text = self._transport.get_text(f"/api/data_availability/csv/{self._map_key}/{source}")
        reader = csv.DictReader(io.StringIO(text.strip()))
        for row in reader:
            if row.get("data_id") == source and row.get("min_date") and row.get("max_date"):
                return FirmsAvailabilityWindow(
                    data_id=source,
                    min_date=date.fromisoformat(row["min_date"].strip()),
                    max_date=date.fromisoformat(row["max_date"].strip()),
                )
        return None

    def fetch_area_csv(
        self,
        *,
        source: str,
        day_range: int,
        start_date: date,
        ingested_at_utc: datetime | None = None,
    ) -> list[FirmsRawDetection]:
        """Fetch one `<= 5`-day Area CSV window and validate against configured bbox."""
        if not 1 <= day_range <= self._api_cfg.max_day_range:
            raise ValueError(f"FIRMS day_range must be in 1..{self._api_cfg.max_day_range}")
        area = self._ing_cfg.area_param()
        endpoint = (
            f"/api/area/csv/{self._map_key}/{source}/{area}/{day_range}/{start_date.isoformat()}"
        )
        text = self._transport.get_text(endpoint)
        stripped = text.strip()
        if not stripped:
            return []

        ingested_ts = ensure_utc(ingested_at_utc or datetime.now(UTC))
        tier = _product_tier(source)
        detections: list[FirmsRawDetection] = []
        reader = csv.DictReader(io.StringIO(stripped))
        for row in reader:
            if not row.get("latitude") or not row.get("longitude"):
                continue
            lat = float(row["latitude"])
            lon = float(row["longitude"])
            if not (
                self._ing_cfg.bbox_south <= lat <= self._ing_cfg.bbox_north
                and self._ing_cfg.bbox_west <= lon <= self._ing_cfg.bbox_east
            ):
                continue
            acq_d, acq_hhmm, acq_dt = _parse_acq_datetime_utc(row["acq_date"], row["acq_time"])
            detections.append(
                FirmsRawDetection(
                    product_source=source,
                    product_tier=tier,
                    satellite=row["satellite"].strip(),
                    instrument=row["instrument"].strip(),
                    acq_date=acq_d,
                    acq_time_utc=acq_hhmm,
                    acq_datetime_utc=acq_dt,
                    latitude=lat,
                    longitude=lon,
                    bright_ti4=float(row["bright_ti4"]),
                    bright_ti5=float(row["bright_ti5"]),
                    scan=float(row["scan"]),
                    track=float(row["track"]),
                    frp=float(row["frp"]),
                    confidence=row["confidence"].strip(),
                    version=row["version"].strip(),
                    daynight=row["daynight"].strip(),
                    ingested_at_utc=ingested_ts,
                )
            )
        return detections
