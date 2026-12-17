"""OpenAQ API v3 station discovery, chunked hourly audit, and station recommendation."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal, cast

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from haryana_aqi.config import AppConfig, CityTarget, OpenAQConfig
from haryana_aqi.progress import NullProgressReporter, ProgressReporter
from haryana_aqi.timestamps import (
    ensure_utc,
    format_ist,
    normalize_hourly_records,
    parse_period_end_utc,
)

logger = logging.getLogger("haryana_aqi.discovery")

_EARTH_RADIUS_KM = 6371.0088
_RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})

ProviderTier = Literal["reference", "low_cost_research", "legacy"]

_HARYANA_CITY_SUBREGION: dict[str, str] = {
    "ambala": "north_haryana",
    "panchkula": "chandigarh_tricity",
    "yamunanagar": "north_haryana",
    "yamuna nagar": "north_haryana",
    "kurukshetra": "north_haryana",
    "kaithal": "north_haryana",
    "karnal": "north_haryana",
    "jind": "central_west_haryana",
    "hisar": "central_west_haryana",
    "sirsa": "central_west_haryana",
    "panipat": "central_west_haryana",
    "rohtak": "central_west_haryana",
    "sonipat": "haryana_ncr",
    "murthal": "haryana_ncr",
    "gurugram": "haryana_ncr",
    "ggn": "haryana_ncr",
    "manesar": "haryana_ncr",
    "panchgaon": "haryana_ncr",
    "gwal pahari": "haryana_ncr",
    "faridabad": "haryana_ncr",
    "ballabgarh": "haryana_ncr",
}

_HARYANA_CANONICAL_CITY: dict[str, str] = {
    "ambala": "Ambala",
    "panchkula": "Panchkula",
    "yamunanagar": "Yamunanagar",
    "yamuna nagar": "Yamunanagar",
    "kurukshetra": "Kurukshetra",
    "kaithal": "Kaithal",
    "karnal": "Karnal",
    "jind": "Jind",
    "hisar": "Hisar",
    "sirsa": "Sirsa",
    "panipat": "Panipat",
    "rohtak": "Rohtak",
    "sonipat": "Sonipat",
    "murthal": "Sonipat",
    "gurugram": "Gurugram",
    "ggn": "Gurugram",
    "manesar": "Gurugram",
    "panchgaon": "Gurugram",
    "gwal pahari": "Gurugram",
    "faridabad": "Faridabad",
    "ballabgarh": "Faridabad",
}


class OpenAQAuthError(RuntimeError):
    """Raised when OpenAQ rejects credentials or lacks an API key."""


class OpenAQRequestError(RuntimeError):
    """Raised when an OpenAQ API request fails after configured retries."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_count: int = 0,
        endpoint: str = "",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_count = retry_count
        self.endpoint = endpoint


class OpenAQDatetime(BaseModel):
    """OpenAQ v3 UTC/local timestamp pair."""

    model_config = ConfigDict(extra="ignore")

    utc: datetime
    local: str | None = None


class OpenAQParameter(BaseModel):
    """OpenAQ parameter descriptor."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: int
    name: str
    units: str = ""
    display_name: str | None = Field(default=None, alias="displayName")


class OpenAQSensorSummary(BaseModel):
    """Sensor metadata nested under an OpenAQ location."""

    model_config = ConfigDict(extra="ignore")

    id: int
    name: str = ""
    parameter: OpenAQParameter


class OpenAQNamedEntity(BaseModel):
    """Generic id/name reference for country, owner, or provider."""

    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    name: str = "unknown"


class OpenAQCoordinates(BaseModel):
    """WGS84 coordinates for a monitoring location."""

    model_config = ConfigDict(extra="ignore")

    latitude: float
    longitude: float


class OpenAQLocation(BaseModel):
    """OpenAQ v3 monitoring location payload."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: int
    name: str
    locality: str | None = None
    timezone: str | None = None
    country: OpenAQNamedEntity | None = None
    owner: OpenAQNamedEntity | None = None
    provider: OpenAQNamedEntity | None = None
    is_mobile: bool = Field(default=False, alias="isMobile")
    is_monitor: bool | None = Field(default=None, alias="isMonitor")
    coordinates: OpenAQCoordinates
    sensors: list[OpenAQSensorSummary] = Field(default_factory=list[OpenAQSensorSummary])
    datetime_first: OpenAQDatetime | None = Field(default=None, alias="datetimeFirst")
    datetime_last: OpenAQDatetime | None = Field(default=None, alias="datetimeLast")


class OpenAQPeriod(BaseModel):
    """OpenAQ measurement aggregation period."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    label: str | None = None
    interval: str | None = None
    datetime_from: OpenAQDatetime | None = Field(default=None, alias="datetimeFrom")
    datetime_to: OpenAQDatetime | None = Field(default=None, alias="datetimeTo")


class OpenAQHourRecord(BaseModel):
    """OpenAQ `/v3/sensors/{id}/hours` entry (exclusive period-ending UTC)."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    value: float | None = None
    parameter: OpenAQParameter | None = None
    period: OpenAQPeriod | None = None
    datetime_from: OpenAQDatetime | None = Field(default=None, alias="datetimeFrom")
    datetime_to: OpenAQDatetime | None = Field(default=None, alias="datetimeTo")

    def period_end_utc(self) -> datetime | None:
        """Return exact period-ending UTC timestamp preserving minute precision (`:00` or `:30`)."""
        dt_from: datetime | None = None
        dt_to: datetime | None = None
        if self.datetime_to is not None:
            dt_to = self.datetime_to.utc
        elif self.period is not None and self.period.datetime_to is not None:
            dt_to = self.period.datetime_to.utc

        if self.datetime_from is not None:
            dt_from = self.datetime_from.utc
        elif self.period is not None and self.period.datetime_from is not None:
            dt_from = self.period.datetime_from.utc

        return parse_period_end_utc(dt_from, dt_to)


class FailedChunkDetail(BaseModel):
    """Details of one failed 90-day hourly query window."""

    sensor_id: int
    chunk_start_utc: datetime
    chunk_end_utc: datetime
    error_code: int | None
    retry_count: int
    error_message: str


class ChunkedHoursResult(BaseModel):
    """Result of chunked `/sensors/{id}/hours` retrieval across 90-day windows."""

    records: list[OpenAQHourRecord]
    total_chunks: int
    completed_chunks: int
    failed_chunks: list[FailedChunkDetail] = Field(default_factory=list[FailedChunkDetail])


class StationCandidate(BaseModel):
    """Deduplicated OpenAQ location with both proximity and administrative jurisdiction."""

    location_id: int
    name: str
    locality: str | None
    latitude: float
    longitude: float
    is_mobile: bool
    is_monitor: bool | None
    owner_name: str
    provider_name: str
    provider_reliability_tier: ProviderTier
    jurisdiction_state: str
    jurisdiction_city: str
    jurisdiction_subregion: str
    available_pollutants: list[str]
    pm25_sensor_ids: list[int]
    primary_pm25_sensor_id: int
    nearest_target_city: str
    nearest_subregion: str
    nearest_distance_km: float
    covered_target_cities: list[str]
    metadata_first_utc: datetime | None
    metadata_last_utc: datetime | None
    metadata_span_days: float


class StationAuditMetrics(BaseModel):
    """Measured hourly coverage, outages, timestamp alignment, and quality metrics."""

    location_id: int
    name: str
    jurisdiction_state: str
    jurisdiction_city: str
    jurisdiction_subregion: str
    provider_reliability_tier: ProviderTier
    nearest_target_city: str
    nearest_subregion: str
    nearest_distance_km: float
    covered_target_cities: list[str]
    latitude: float
    longitude: float
    owner_name: str
    provider_name: str
    primary_pm25_sensor_id: int
    available_pollutants: list[str]
    canonical_minute_utc: int = 30
    raw_records_count: int = 0
    raw_first_utc: datetime | None = None
    raw_last_utc: datetime | None = None
    duplicate_timestamp_count: int = 0
    duplicate_value_conflict_count: int = 0
    offset_collision_count: int = 0
    offset_records_excluded_count: int = 0
    actual_first_utc: datetime | None
    actual_last_utc: datetime | None
    actual_first_ist: str | None
    actual_last_ist: str | None
    span_days: float
    span_years: float
    recent_gap_days: float | None
    total_grid_hours: int
    observed_hours: int
    missing_hours: int
    overall_missing_pct: float
    monthly_missing_pct: dict[str, float]
    median_monthly_missing_pct: float
    max_monthly_missing_pct: float
    num_outages: int
    median_outage_hours: float
    p95_outage_hours: float
    max_outage_hours: int
    out_of_range_hours: int
    out_of_range_pct: float
    stuck_sensor_hours: int
    stuck_sensor_pct: float
    usable_hours: int
    usable_pct: float
    stubble_season_completeness_pct: dict[str, float]
    stubble_seasons_ge_50pct: int
    stubble_seasons_ge_75pct: int
    meets_strict_target: bool
    quality_score: float
    recommendation_reason: str = ""


class FailedSensorAudit(BaseModel):
    """Recorded failure details when a sensor audit fails on one or more chunks."""

    location_id: int
    station_name: str
    jurisdiction_city: str
    jurisdiction_state: str
    nearest_target_city: str
    nearest_subregion: str
    sensor_id: int
    error_code: int | None
    retry_count: int
    successful_chunks: int = 0
    total_chunks: int = 0
    failed_chunks: list[FailedChunkDetail] = Field(default_factory=list[FailedChunkDetail])
    error_message: str
    failed_at_utc: datetime
    failed_at_ist: str


class CityCoverageAudit(BaseModel):
    """Discovery summary per configured target city (by proximity radius and jurisdiction)."""

    city: str
    state: str
    subregion: str
    search_radius_m: int
    locations_found: int
    pm25_station_ids: list[int]
    audited_station_ids: list[int]
    failed_station_ids: list[int] = Field(default_factory=list[int])


class CoverageReportResult(BaseModel):
    """Complete Phase 0 coverage discovery summary."""

    generated_at_utc: datetime
    generated_at_ist: str
    display_timezone: str
    target_cities_count: int
    discovered_pm25_stations_count: int
    audited_stations_count: int
    audited_with_data_count: int = 0
    audited_zero_obs_count: int = 0
    failed_audits_count: int = 0
    strict_qualifying_count: int
    city_summaries: list[CityCoverageAudit]
    discovered_stations: list[StationCandidate]
    audited_stations: list[StationAuditMetrics]
    failed_audits: list[FailedSensorAudit] = Field(default_factory=list[FailedSensorAudit])
    recommended_stations: list[StationAuditMetrics]
    fallback_stations: list[StationAuditMetrics]
    notes: list[str]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two WGS84 coordinates in kilometers."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * _EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return float(sorted_values[lower])
    weight = rank - lower
    return float(sorted_values[lower]) * (1.0 - weight) + float(sorted_values[upper]) * weight


def _parse_int_header(headers: httpx.Headers, key: str) -> int | None:
    raw = headers.get(key)
    if raw is None:
        return None
    try:
        return int(float(raw.strip()))
    except ValueError:
        return None


def _parse_retry_after_seconds(headers: httpx.Headers) -> float | None:
    raw = headers.get("retry-after")
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        return max(float(stripped), 0.5)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(stripped)
    except TypeError, ValueError:
        return None
    aware = ensure_utc(dt)
    return max((aware - datetime.now(UTC)).total_seconds(), 0.5)


def classify_station_jurisdiction(
    loc: OpenAQLocation,
    nearest_city: CityTarget,
) -> tuple[str, str, str, ProviderTier]:
    """Classify (state, city, subregion, provider_tier) from owner/provider/name metadata.

    Never relies solely on nearest city-center distance when explicit agency or municipal
    markers exist (e.g., DPCC stations near Sonipat/Faridabad/Gurugram borders stay Delhi).
    """
    owner = (loc.owner.name if loc.owner else "").strip().lower()
    provider = (loc.provider.name if loc.provider else "").strip().lower()
    name = loc.name.lower()
    locality = (loc.locality or "").lower()
    combined = f"{name} {locality} {owner}"

    if provider in {"caaqm", "stateair newdelhi"}:
        tier: ProviderTier = "legacy"
    elif provider in {"cpcb", "airnow"}:
        tier = "reference"
    else:
        tier = "low_cost_research"

    # 1. Explicit state pollution control board / municipal agency rules
    if "delhi pollution control committee" in owner or "- dpcc" in name:
        return ("Delhi", "Delhi", "delhi_ncr", tier)
    if "chandigarh pollution control committee" in owner or "- cpcc" in name:
        return ("Chandigarh", "Chandigarh", "chandigarh_tricity", tier)
    if "h.p. state pollution control board" in owner or "- hppcb" in name or "baddi" in name:
        return ("Himachal Pradesh", "Baddi", "chandigarh_tricity", tier)
    if "uttar pradesh pollution control board" in owner or "- uppcb" in name:
        if "ghaziabad" in name or "modinagar" in name or "loni" in name:
            return ("Uttar Pradesh", "Ghaziabad", "delhi_ncr", tier)
        if "baghpat" in name:
            return ("Uttar Pradesh", "Baghpat", "delhi_ncr", tier)
        return ("Uttar Pradesh", "Noida", "delhi_ncr", tier)

    # 2. Explicit Haryana agency or Haryana city/locality markers
    if "haryana state pollution control board" in owner or "- hspcb" in name:
        for token, canonical in _HARYANA_CANONICAL_CITY.items():
            if token in combined:
                return ("Haryana", canonical, _HARYANA_CITY_SUBREGION[token], tier)
        return ("Haryana", nearest_city.name, nearest_city.subregion, tier)

    # Known Haryana IMD / IITM / Clarity / AirGradient locations near Gurugram
    for token, canonical in _HARYANA_CANONICAL_CITY.items():
        if token in combined:
            return ("Haryana", canonical, _HARYANA_CITY_SUBREGION[token], tier)

    if loc.id == 3024966:  # Clarity NASA GSFC Rutgers Calib. N8 at Panchgaon, Gurugram
        return ("Haryana", "Gurugram", "haryana_ncr", tier)

    # 3. Explicit UP city markers (e.g. IMD Sector-62 Noida or AirGradient Noida/Ghaziabad)
    if "ghaziabad" in combined or "vasundhara" in combined or "loni" in combined:
        return ("Uttar Pradesh", "Ghaziabad", "delhi_ncr", tier)
    if "noida" in combined:
        return ("Uttar Pradesh", "Noida", "delhi_ncr", tier)
    if "chandigarh" in combined:
        return ("Chandigarh", "Chandigarh", "chandigarh_tricity", tier)

    # 4. Explicit Delhi markers (IMD, IITM, AirNow, AirGradient in Delhi)
    if (
        "delhi" in combined
        or "igi airport" in combined
        or "civil lines" in combined
        or "vasant kunj" in combined
        or "anand lok" in combined
        or "gk1" in combined
        or "air check" in name
    ):
        return ("Delhi", "Delhi", "delhi_ncr", tier)

    return (nearest_city.state, nearest_city.name, nearest_city.subregion, tier)


class OpenAQDiscoveryClient:
    """Rate-limit-aware, disk-cached OpenAQ API v3 client for Phase 0 discovery."""

    def __init__(
        self,
        api_key: SecretStr,
        config: OpenAQConfig,
        cache_dir: Path,
        *,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        min_request_interval_seconds: float | None = None,
        refresh: bool = False,
    ) -> None:
        raw_key = api_key.get_secret_value().strip()
        if not raw_key:
            raise OpenAQAuthError("OPENAQ_API_KEY is empty. Register at explore.openaq.org.")
        self._api_key = raw_key
        self._config = config
        self._cache_dir = cache_dir
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            base_url=config.base_url.rstrip("/"),
            timeout=config.timeout_seconds,
        )
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._jitter = jitter_fn
        self._min_interval = (
            60.0 / config.safe_requests_per_minute
            if min_request_interval_seconds is None
            else min_request_interval_seconds
        )
        self._refresh = refresh
        self._last_request_ts: float | None = None
        self._requests_made = 0

    def __enter__(self) -> OpenAQDiscoveryClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client when owned by this instance."""
        if self._owns_client:
            self._client.close()

    @property
    def requests_made(self) -> int:
        """Return total live HTTP requests executed by this client instance."""
        return self._requests_made

    def _cache_path(self, endpoint: str, params: dict[str, Any]) -> Path:
        canonical = json.dumps(
            {"endpoint": endpoint, "params": sorted(params.items())},
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        slug = endpoint.strip("/").replace("/", "_")
        return self._cache_dir / f"{slug}_{digest}.json"

    def _pace_request(self) -> None:
        if self._min_interval <= 0.0 or self._last_request_ts is None:
            return
        elapsed = self._monotonic() - self._last_request_ts
        remaining = self._min_interval - elapsed
        if remaining > 0.0:
            self._sleep(remaining)

    def _compute_backoff_delay(
        self,
        attempt: int,
        *,
        status_code: int | None = None,
        headers: httpx.Headers | None = None,
    ) -> float:
        if headers is not None:
            retry_after = _parse_retry_after_seconds(headers)
            if retry_after is not None:
                return retry_after
            if status_code == 429:
                reset_sec = _parse_int_header(headers, "x-ratelimit-reset")
                if reset_sec is not None:
                    return float(max(reset_sec + 1, 1))

        base_capped = min(
            self._config.backoff_base_seconds * (2**attempt),
            self._config.max_backoff_seconds,
        )
        jitter = max(self._jitter(0.0, base_capped * 0.25), 0.0)
        return min(max(base_capped + jitter, 0.5), self._config.max_backoff_seconds)

    def _get_json(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        cache_path = self._cache_path(endpoint, params)
        if not self._refresh and cache_path.exists():
            try:
                cached_raw: object = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(cached_raw, dict):
                    cached_map = cast(dict[str, object], cached_raw)
                    cached_payload = cached_map.get("payload")
                    if isinstance(cached_payload, dict):
                        return cast(dict[str, Any], cached_payload)
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Ignoring corrupt cache file %s (%s); re-fetching.", cache_path, exc)

        headers = {"X-API-Key": self._api_key, "Accept": "application/json"}
        url = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        if self._client.base_url == httpx.URL(""):
            url = f"{self._config.base_url.rstrip('/')}{url}"

        last_exc: Exception | None = None
        for attempt in range(self._config.max_retries + 1):
            self._pace_request()
            try:
                self._last_request_ts = self._monotonic()
                response = self._client.get(url, params=params, headers=headers)
                self._requests_made += 1
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt >= self._config.max_retries:
                    raise OpenAQRequestError(
                        f"OpenAQ transport error on {endpoint} after {attempt} retries: {exc}",
                        status_code=None,
                        retry_count=attempt,
                        endpoint=endpoint,
                    ) from exc
                delay = self._compute_backoff_delay(attempt)
                logger.warning(
                    "OpenAQ transport error on %s (attempt %d/%d): %s; sleeping %.2fs",
                    endpoint,
                    attempt + 1,
                    self._config.max_retries + 1,
                    exc,
                    delay,
                )
                self._sleep(delay)
                continue

            if response.status_code in (401, 403):
                raise OpenAQAuthError(
                    f"OpenAQ authentication failed (HTTP {response.status_code}). "
                    "Verify OPENAQ_API_KEY in .env."
                )

            if response.status_code in _RETRYABLE_STATUS_CODES:
                if attempt >= self._config.max_retries:
                    raise OpenAQRequestError(
                        f"OpenAQ HTTP {response.status_code} on {endpoint} after {attempt} retries",
                        status_code=response.status_code,
                        retry_count=attempt,
                        endpoint=endpoint,
                    )
                delay = self._compute_backoff_delay(
                    attempt, status_code=response.status_code, headers=response.headers
                )
                logger.warning(
                    "OpenAQ HTTP %d on %s (attempt %d/%d); retrying in %.2fs",
                    response.status_code,
                    endpoint,
                    attempt + 1,
                    self._config.max_retries + 1,
                    delay,
                )
                self._sleep(delay)
                continue

            if response.status_code >= 400:
                raise OpenAQRequestError(
                    f"OpenAQ HTTP {response.status_code} on {endpoint}: {response.text[:300]}",
                    status_code=response.status_code,
                    retry_count=attempt,
                    endpoint=endpoint,
                )

            remaining = _parse_int_header(response.headers, "x-ratelimit-remaining")
            reset_sec = _parse_int_header(response.headers, "x-ratelimit-reset")
            if remaining is not None and remaining <= 2:
                pause = float(reset_sec + 1 if reset_sec is not None else 5)
                logger.info("OpenAQ rate-limit remaining=%d; pausing %.1fs", remaining, pause)
                self._sleep(max(pause, 1.0))

            payload_raw: object = response.json()
            if not isinstance(payload_raw, dict):
                raise OpenAQRequestError(
                    f"Unexpected JSON root type on {endpoint}",
                    status_code=response.status_code,
                    retry_count=attempt,
                    endpoint=endpoint,
                )
            payload = cast(dict[str, Any], payload_raw)

            cache_record: dict[str, Any] = {
                "endpoint": endpoint,
                "params": params,
                "cached_at_utc": datetime.now(UTC).isoformat(),
                "payload": payload,
            }
            tmp_path = cache_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(cache_record, indent=2), encoding="utf-8")
            tmp_path.replace(cache_path)
            return payload

        raise OpenAQRequestError(
            f"OpenAQ request failed on {endpoint}: {last_exc}",
            status_code=None,
            retry_count=self._config.max_retries,
            endpoint=endpoint,
        )

    def fetch_locations_near(
        self,
        latitude: float,
        longitude: float,
        radius_m: int,
        *,
        parameters_id: int | None = None,
    ) -> list[OpenAQLocation]:
        """Fetch all OpenAQ locations within `radius_m` (max 25,000 m) of coordinates."""
        effective_radius = min(radius_m, self._config.max_radius_m)
        limit = self._config.max_limit
        page = 1
        locations: list[OpenAQLocation] = []

        while True:
            params: dict[str, Any] = {
                "coordinates": f"{latitude:.4f},{longitude:.4f}",
                "radius": effective_radius,
                "limit": limit,
                "page": page,
            }
            if parameters_id is not None:
                params["parameters_id"] = parameters_id
            payload = self._get_json("/locations", params)
            raw_results: object = payload.get("results", [])
            if not isinstance(raw_results, list) or not raw_results:
                break

            items = cast(list[object], raw_results)
            for item in items:
                locations.append(OpenAQLocation.model_validate(item))

            if len(items) < limit:
                break
            page += 1

        return locations

    def _fetch_single_hours_window(
        self,
        sensor_id: int,
        *,
        window_start_utc: datetime,
        window_end_utc: datetime,
        max_pages: int,
    ) -> list[OpenAQHourRecord]:
        """Fetch all pages within a single date window, avoiding duplicate page loops."""
        limit = self._config.max_limit
        page = 1
        records: list[OpenAQHourRecord] = []
        seen_in_window: set[datetime] = set()

        from_iso = ensure_utc(window_start_utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        to_iso = ensure_utc(window_end_utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        while page <= max_pages:
            params: dict[str, Any] = {
                "datetime_from": from_iso,
                "datetime_to": to_iso,
                "limit": limit,
                "page": page,
            }
            payload = self._get_json(f"/sensors/{sensor_id}/hours", params)
            raw_results: object = payload.get("results", [])
            if not isinstance(raw_results, list) or not raw_results:
                break

            items = cast(list[object], raw_results)
            new_timestamps_in_page = 0
            for item in items:
                parsed = OpenAQHourRecord.model_validate(item)
                records.append(parsed)
                ts = parsed.period_end_utc()
                if ts is not None and ts not in seen_in_window:
                    seen_in_window.add(ts)
                    new_timestamps_in_page += 1

            if len(items) < limit or new_timestamps_in_page == 0:
                break
            page += 1

        return records

    def fetch_sensor_hours_chunked(
        self,
        sensor_id: int,
        *,
        datetime_from: datetime,
        datetime_to: datetime,
        chunk_days: int = 90,
        max_pages_per_chunk: int = 10,
        max_failed_chunks: int = 3,
    ) -> ChunkedHoursResult:
        """Fetch sensor hourly averages split into `chunk_days` windows to avoid 408 timeouts."""
        start_utc = ensure_utc(datetime_from)
        end_utc = ensure_utc(datetime_to)
        if end_utc <= start_utc:
            return ChunkedHoursResult(records=[], total_chunks=0, completed_chunks=0)

        windows: list[tuple[datetime, datetime]] = []
        cursor = start_utc
        step = timedelta(days=chunk_days)
        while cursor < end_utc:
            nxt = min(cursor + step, end_utc)
            windows.append((cursor, nxt))
            cursor = nxt

        merged_records: list[OpenAQHourRecord] = []
        seen_boundary_keys: set[tuple[datetime, float | None]] = set()
        failed_chunks: list[FailedChunkDetail] = []
        completed_chunks = 0

        for w_start, w_end in windows:
            try:
                chunk_recs = self._fetch_single_hours_window(
                    sensor_id,
                    window_start_utc=w_start,
                    window_end_utc=w_end,
                    max_pages=max_pages_per_chunk,
                )
            except OpenAQRequestError as exc:
                failed_chunks.append(
                    FailedChunkDetail(
                        sensor_id=sensor_id,
                        chunk_start_utc=w_start,
                        chunk_end_utc=w_end,
                        error_code=exc.status_code,
                        retry_count=exc.retry_count,
                        error_message=str(exc),
                    )
                )
                logger.warning(
                    "Sensor %d chunk %s..%s failed [code=%s, retries=%d]: %s",
                    sensor_id,
                    w_start.strftime("%Y-%m-%d"),
                    w_end.strftime("%Y-%m-%d"),
                    exc.status_code,
                    exc.retry_count,
                    exc,
                )
                if len(failed_chunks) >= max_failed_chunks:
                    break
                continue

            completed_chunks += 1
            for rec in chunk_recs:
                ts = rec.period_end_utc()
                # Deduplicate cross-chunk boundary records if an inclusive API edge returns
                # the exact boundary timestamp from the prior chunk.
                if ts is not None and ts in (w_start, w_end):
                    key = (ts, rec.value)
                    if key in seen_boundary_keys:
                        continue
                    seen_boundary_keys.add(key)
                merged_records.append(rec)

        return ChunkedHoursResult(
            records=merged_records,
            total_chunks=len(windows),
            completed_chunks=completed_chunks,
            failed_chunks=failed_chunks,
        )

    def fetch_sensor_hours(
        self,
        sensor_id: int,
        *,
        datetime_from: datetime,
        datetime_to: datetime,
        max_pages: int = 30,
        chunk_days: int = 90,
    ) -> list[OpenAQHourRecord]:
        """Fetch hourly averages across date bounds; raise if any chunk fails."""
        result = self.fetch_sensor_hours_chunked(
            sensor_id,
            datetime_from=datetime_from,
            datetime_to=datetime_to,
            chunk_days=chunk_days,
            max_pages_per_chunk=max_pages,
            max_failed_chunks=1,
        )
        if result.failed_chunks:
            first_fail = result.failed_chunks[0]
            raise OpenAQRequestError(
                first_fail.error_message,
                status_code=first_fail.error_code,
                retry_count=first_fail.retry_count,
                endpoint=f"/sensors/{sensor_id}/hours",
            )
        return result.records


def build_station_candidates(
    city_locations: dict[str, list[OpenAQLocation]],
    cities: Sequence[CityTarget],
    *,
    pm25_parameter_id: int = 2,
) -> list[StationCandidate]:
    """Deduplicate discovered locations and attach proximity plus jurisdiction metadata."""
    by_id: dict[int, OpenAQLocation] = {}
    for locs in city_locations.values():
        for loc in locs:
            by_id[loc.id] = loc

    candidates: list[StationCandidate] = []
    for loc in by_id.values():
        pm25_ids = [
            sensor.id
            for sensor in loc.sensors
            if sensor.parameter.id == pm25_parameter_id or sensor.parameter.name.lower() == "pm25"
        ]
        if not pm25_ids:
            continue

        pollutants = sorted({sensor.parameter.name.lower() for sensor in loc.sensors})
        distances = [
            (
                haversine_km(
                    loc.coordinates.latitude,
                    loc.coordinates.longitude,
                    city.latitude,
                    city.longitude,
                ),
                city,
            )
            for city in cities
        ]
        distances.sort(key=lambda pair: pair[0])
        nearest_dist_km, nearest_city = distances[0]
        covered = [
            city.name for dist_km, city in distances if dist_km <= (city.search_radius_m / 1000.0)
        ]

        jur_state, jur_city, jur_subregion, tier = classify_station_jurisdiction(loc, nearest_city)

        first_utc = ensure_utc(loc.datetime_first.utc) if loc.datetime_first else None
        last_utc = ensure_utc(loc.datetime_last.utc) if loc.datetime_last else None
        span_days = (
            max((last_utc - first_utc).total_seconds() / 86400.0, 0.0)
            if first_utc is not None and last_utc is not None
            else 0.0
        )

        candidates.append(
            StationCandidate(
                location_id=loc.id,
                name=loc.name,
                locality=loc.locality,
                latitude=loc.coordinates.latitude,
                longitude=loc.coordinates.longitude,
                is_mobile=loc.is_mobile,
                is_monitor=loc.is_monitor,
                owner_name=loc.owner.name if loc.owner else "unknown",
                provider_name=loc.provider.name if loc.provider else "unknown",
                provider_reliability_tier=tier,
                jurisdiction_state=jur_state,
                jurisdiction_city=jur_city,
                jurisdiction_subregion=jur_subregion,
                available_pollutants=pollutants,
                pm25_sensor_ids=sorted(pm25_ids),
                primary_pm25_sensor_id=sorted(pm25_ids)[0],
                nearest_target_city=nearest_city.name,
                nearest_subregion=nearest_city.subregion,
                nearest_distance_km=round(nearest_dist_km, 2),
                covered_target_cities=covered,
                metadata_first_utc=first_utc,
                metadata_last_utc=last_utc,
                metadata_span_days=round(span_days, 1),
            )
        )

    candidates.sort(key=lambda c: (-c.metadata_span_days, c.nearest_distance_km, c.location_id))
    return candidates


def select_candidates_for_audit(
    candidates: Sequence[StationCandidate],
    config: AppConfig,
    *,
    reference_utc: datetime,
) -> list[StationCandidate]:
    """Select active, jurisdiction-balanced stationary candidates for hourly audit.

    Excludes stale metadata-only stations from consuming the audit budget when
    `exclude_stale_from_audit` is enabled.
    """
    disc_cfg = config.coverage_discovery

    def _is_active(cand: StationCandidate) -> bool:
        return (
            cand.metadata_last_utc is not None
            and (reference_utc - cand.metadata_last_utc).days <= disc_cfg.stale_metadata_days
        )

    eligible = [
        c
        for c in candidates
        if not c.is_mobile
        and c.metadata_span_days >= disc_cfg.min_metadata_span_days
        and (not disc_cfg.exclude_stale_from_audit or _is_active(c))
    ]
    if not eligible:
        eligible = [
            c
            for c in candidates
            if not c.is_mobile and (not disc_cfg.exclude_stale_from_audit or _is_active(c))
        ]
    if not eligible:
        eligible = [c for c in candidates if not c.is_mobile]

    def _rank_key(cand: StationCandidate) -> tuple[int, int, int, float, int, float]:
        is_ref = 1 if cand.provider_reliability_tier == "reference" else 0
        is_active = 1 if _is_active(cand) else 0
        is_local = 1 if cand.nearest_distance_km <= 20.0 else 0
        return (
            is_active,
            is_ref,
            is_local,
            min(cand.metadata_span_days, 2500.0),
            len(cand.available_pollutants),
            -cand.nearest_distance_km,
        )

    selected_ids: set[int] = set()
    selected: list[StationCandidate] = []
    by_id = {c.location_id: c for c in eligible}

    # Pass 0: always include explicitly prioritized stations when present & eligible.
    for pid in disc_cfg.priority_location_ids:
        if len(selected) >= disc_cfg.max_stations_to_audit:
            break
        cand = by_id.get(pid)
        if cand is not None and cand.location_id not in selected_ids:
            selected_ids.add(cand.location_id)
            selected.append(cand)

    # Pass 1: group by jurisdiction_city (not raw nearest center) so border DPCC stations
    # do not consume Gurugram/Faridabad/Sonipat Haryana slots.
    by_jur_city: dict[str, list[StationCandidate]] = {}
    for cand in eligible:
        by_jur_city.setdefault(cand.jurisdiction_city, []).append(cand)

    for city in config.regions.cities:
        city_cands = sorted(by_jur_city.get(city.name, []), key=_rank_key, reverse=True)
        taken_for_city = sum(1 for c in selected if c.jurisdiction_city == city.name)
        for cand in city_cands:
            if len(selected) >= disc_cfg.max_stations_to_audit:
                break
            if taken_for_city >= disc_cfg.max_candidates_per_city:
                break
            if cand.location_id not in selected_ids:
                selected_ids.add(cand.location_id)
                selected.append(cand)
                taken_for_city += 1

    # Pass 2: include active multi-year non-CPCB benchmarks (`AirNow`, `Clarity`, `AirGradient`).
    non_cpcb_active = sorted(
        (
            c
            for c in eligible
            if c.provider_name.lower() != "cpcb" and _is_active(c) and c.metadata_span_days >= 700.0
        ),
        key=_rank_key,
        reverse=True,
    )
    for cand in non_cpcb_active:
        if len(selected) >= disc_cfg.max_stations_to_audit:
            break
        if cand.location_id not in selected_ids:
            selected_ids.add(cand.location_id)
            selected.append(cand)

    # Pass 3: fill remaining audit budget favoring underrepresented jurisdiction cities first.
    city_counts: dict[str, int] = {}
    for cand in selected:
        city_counts[cand.jurisdiction_city] = city_counts.get(cand.jurisdiction_city, 0) + 1

    if len(selected) < disc_cfg.max_stations_to_audit:
        remaining = [c for c in eligible if c.location_id not in selected_ids]
        remaining.sort(
            key=lambda c: (
                -city_counts.get(c.jurisdiction_city, 0),
                *_rank_key(c),
            ),
            reverse=True,
        )
        for cand in remaining:
            if len(selected) >= disc_cfg.max_stations_to_audit:
                break
            cap = 8 if cand.jurisdiction_city == "Delhi" else 5
            if city_counts.get(cand.jurisdiction_city, 0) >= cap:
                continue
            selected_ids.add(cand.location_id)
            city_counts[cand.jurisdiction_city] = city_counts.get(cand.jurisdiction_city, 0) + 1
            selected.append(cand)

    return selected


def _count_stuck_hours(
    ordered_hours: Sequence[datetime],
    values_by_hour: dict[datetime, float | None],
    *,
    min_run_hours: int,
    low_bound: float,
    high_bound: float,
) -> int:
    """Count hours belonging to flatlined runs of >= `min_run_hours` identical valid readings."""
    stuck_total = 0
    run_length = 0
    prev_val: float | None = None

    for hour in ordered_hours:
        val = values_by_hour.get(hour)
        is_valid = val is not None and math.isfinite(val) and low_bound <= val <= high_bound
        if not is_valid:
            if run_length >= min_run_hours:
                stuck_total += run_length
            run_length = 0
            prev_val = None
            continue

        assert val is not None
        if prev_val is not None and math.isclose(val, prev_val, rel_tol=0.0, abs_tol=1e-6):
            run_length += 1
        else:
            if run_length >= min_run_hours:
                stuck_total += run_length
            run_length = 1
            prev_val = val

    if run_length >= min_run_hours:
        stuck_total += run_length
    return stuck_total


def analyze_hourly_coverage(
    candidate: StationCandidate,
    records: Sequence[OpenAQHourRecord],
    config: AppConfig,
    *,
    reference_utc: datetime,
) -> StationAuditMetrics:
    """Compute completeness, monthly missingness, outages, and timestamp collision metrics."""
    disc_cfg = config.coverage_discovery
    tz_name = config.project.display_timezone

    timestamped_values: list[tuple[datetime, float | None]] = []
    for rec in records:
        ts = rec.period_end_utc()
        if ts is not None:
            timestamped_values.append((ts, rec.value))

    normalized = normalize_hourly_records(timestamped_values, provider_name=candidate.provider_name)
    values_by_hour = normalized.values_by_hour

    observed_timestamps = sorted(
        ts for ts, val in values_by_hour.items() if val is not None and math.isfinite(val)
    )
    if not observed_timestamps:
        return StationAuditMetrics(
            location_id=candidate.location_id,
            name=candidate.name,
            jurisdiction_state=candidate.jurisdiction_state,
            jurisdiction_city=candidate.jurisdiction_city,
            jurisdiction_subregion=candidate.jurisdiction_subregion,
            provider_reliability_tier=candidate.provider_reliability_tier,
            nearest_target_city=candidate.nearest_target_city,
            nearest_subregion=candidate.nearest_subregion,
            nearest_distance_km=candidate.nearest_distance_km,
            covered_target_cities=candidate.covered_target_cities,
            latitude=candidate.latitude,
            longitude=candidate.longitude,
            owner_name=candidate.owner_name,
            provider_name=candidate.provider_name,
            primary_pm25_sensor_id=candidate.primary_pm25_sensor_id,
            available_pollutants=candidate.available_pollutants,
            canonical_minute_utc=normalized.canonical_minute_utc,
            raw_records_count=normalized.raw_records_count,
            raw_first_utc=normalized.raw_first_utc,
            raw_last_utc=normalized.raw_last_utc,
            duplicate_timestamp_count=normalized.duplicate_timestamp_count,
            duplicate_value_conflict_count=normalized.duplicate_value_conflict_count,
            offset_collision_count=normalized.offset_collision_count,
            offset_records_excluded_count=normalized.offset_records_excluded_count,
            actual_first_utc=None,
            actual_last_utc=None,
            actual_first_ist=None,
            actual_last_ist=None,
            span_days=0.0,
            span_years=0.0,
            recent_gap_days=None,
            total_grid_hours=0,
            observed_hours=0,
            missing_hours=0,
            overall_missing_pct=100.0,
            monthly_missing_pct={},
            median_monthly_missing_pct=100.0,
            max_monthly_missing_pct=100.0,
            num_outages=0,
            median_outage_hours=0.0,
            p95_outage_hours=0.0,
            max_outage_hours=0,
            out_of_range_hours=0,
            out_of_range_pct=0.0,
            stuck_sensor_hours=0,
            stuck_sensor_pct=0.0,
            usable_hours=0,
            usable_pct=0.0,
            stubble_season_completeness_pct={},
            stubble_seasons_ge_50pct=0,
            stubble_seasons_ge_75pct=0,
            meets_strict_target=False,
            quality_score=0.0,
            recommendation_reason="No hourly PM2.5 measurements returned in audit window.",
        )

    first_utc = observed_timestamps[0]
    last_utc = observed_timestamps[-1]
    total_grid_hours = int((last_utc - first_utc).total_seconds() // 3600) + 1
    ordered_hours = [first_utc + timedelta(hours=i) for i in range(total_grid_hours)]

    observed_hours = len(observed_timestamps)
    missing_hours = total_grid_hours - observed_hours
    overall_missing_pct = round((missing_hours / total_grid_hours) * 100.0, 2)

    monthly_totals: dict[str, int] = {}
    monthly_missing: dict[str, int] = {}
    stubble_totals: dict[str, int] = {}
    stubble_observed: dict[str, int] = {}

    outage_lengths: list[int] = []
    current_outage = 0
    out_of_range_hours = 0

    for hour in ordered_hours:
        val = values_by_hour.get(hour)
        month_key = hour.strftime("%Y-%m")
        monthly_totals[month_key] = monthly_totals.get(month_key, 0) + 1

        is_present = val is not None and math.isfinite(val)
        if not is_present:
            monthly_missing[month_key] = monthly_missing.get(month_key, 0) + 1
            current_outage += 1
        else:
            assert val is not None
            if val < disc_cfg.impossible_low_ug_m3 or val > disc_cfg.impossible_high_ug_m3:
                out_of_range_hours += 1
            if current_outage > 0:
                outage_lengths.append(current_outage)
                current_outage = 0

        if hour.month in disc_cfg.stubble_months:
            season_key = f"{hour.year}-OctNov"
            stubble_totals[season_key] = stubble_totals.get(season_key, 0) + 1
            if is_present:
                stubble_observed[season_key] = stubble_observed.get(season_key, 0) + 1

    if current_outage > 0:
        outage_lengths.append(current_outage)

    monthly_missing_pct = {
        m: round((monthly_missing.get(m, 0) / total) * 100.0, 2)
        for m, total in sorted(monthly_totals.items())
    }
    monthly_vals_sorted = sorted(monthly_missing_pct.values())
    median_monthly_missing = round(_percentile(monthly_vals_sorted, 50.0), 2)
    max_monthly_missing = round(max(monthly_vals_sorted), 2) if monthly_vals_sorted else 100.0

    sorted_outages = sorted(float(x) for x in outage_lengths)
    median_outage = round(_percentile(sorted_outages, 50.0), 1)
    p95_outage = round(_percentile(sorted_outages, 95.0), 1)
    max_outage = max(outage_lengths) if outage_lengths else 0

    stuck_hours = _count_stuck_hours(
        ordered_hours,
        values_by_hour,
        min_run_hours=disc_cfg.stuck_sensor_consecutive_hours,
        low_bound=disc_cfg.impossible_low_ug_m3,
        high_bound=disc_cfg.impossible_high_ug_m3,
    )
    out_of_range_pct = round((out_of_range_hours / max(observed_hours, 1)) * 100.0, 2)
    stuck_pct = round((stuck_hours / max(observed_hours, 1)) * 100.0, 2)

    usable_hours = max(observed_hours - out_of_range_hours - stuck_hours, 0)
    usable_pct = round((usable_hours / total_grid_hours) * 100.0, 2)

    stubble_completeness: dict[str, float] = {}
    for season_key, total in sorted(stubble_totals.items()):
        if total >= 480:
            pct = (stubble_observed.get(season_key, 0) / total) * 100.0
            stubble_completeness[season_key] = round(pct, 2)

    stubble_ge_50 = sum(1 for pct in stubble_completeness.values() if pct >= 50.0)
    stubble_ge_75 = sum(1 for pct in stubble_completeness.values() if pct >= 75.0)

    span_days = round((last_utc - first_utc).total_seconds() / 86400.0, 1)
    span_years = round(span_days / 365.25, 2)
    recent_gap_days = round(max((reference_utc - last_utc).total_seconds() / 86400.0, 0.0), 1)

    meets_strict = (
        span_years >= disc_cfg.target_min_years
        and stubble_ge_50 >= disc_cfg.min_stubble_seasons
        and recent_gap_days <= 30.0
        and usable_pct >= 65.0
    )

    reliability_bonus = 6.0 if candidate.provider_reliability_tier == "reference" else -6.0
    quality_score = round(
        usable_pct
        - 0.5 * median_outage
        - 0.08 * min(max_outage, 250)
        + 2.5 * min(span_years, 3.0)
        + 1.5 * min(len(candidate.available_pollutants), 6)
        + reliability_bonus,
        2,
    )

    return StationAuditMetrics(
        location_id=candidate.location_id,
        name=candidate.name,
        jurisdiction_state=candidate.jurisdiction_state,
        jurisdiction_city=candidate.jurisdiction_city,
        jurisdiction_subregion=candidate.jurisdiction_subregion,
        provider_reliability_tier=candidate.provider_reliability_tier,
        nearest_target_city=candidate.nearest_target_city,
        nearest_subregion=candidate.nearest_subregion,
        nearest_distance_km=candidate.nearest_distance_km,
        covered_target_cities=candidate.covered_target_cities,
        latitude=candidate.latitude,
        longitude=candidate.longitude,
        owner_name=candidate.owner_name,
        provider_name=candidate.provider_name,
        primary_pm25_sensor_id=candidate.primary_pm25_sensor_id,
        available_pollutants=candidate.available_pollutants,
        canonical_minute_utc=normalized.canonical_minute_utc,
        raw_records_count=normalized.raw_records_count,
        raw_first_utc=normalized.raw_first_utc,
        raw_last_utc=normalized.raw_last_utc,
        duplicate_timestamp_count=normalized.duplicate_timestamp_count,
        duplicate_value_conflict_count=normalized.duplicate_value_conflict_count,
        offset_collision_count=normalized.offset_collision_count,
        offset_records_excluded_count=normalized.offset_records_excluded_count,
        actual_first_utc=first_utc,
        actual_last_utc=last_utc,
        actual_first_ist=format_ist(first_utc, tz_name),
        actual_last_ist=format_ist(last_utc, tz_name),
        span_days=span_days,
        span_years=span_years,
        recent_gap_days=recent_gap_days,
        total_grid_hours=total_grid_hours,
        observed_hours=observed_hours,
        missing_hours=missing_hours,
        overall_missing_pct=overall_missing_pct,
        monthly_missing_pct=monthly_missing_pct,
        median_monthly_missing_pct=median_monthly_missing,
        max_monthly_missing_pct=max_monthly_missing,
        num_outages=len(outage_lengths),
        median_outage_hours=median_outage,
        p95_outage_hours=p95_outage,
        max_outage_hours=max_outage,
        out_of_range_hours=out_of_range_hours,
        out_of_range_pct=out_of_range_pct,
        stuck_sensor_hours=stuck_hours,
        stuck_sensor_pct=stuck_pct,
        usable_hours=usable_hours,
        usable_pct=usable_pct,
        stubble_season_completeness_pct=stubble_completeness,
        stubble_seasons_ge_50pct=stubble_ge_50,
        stubble_seasons_ge_75pct=stubble_ge_75,
        meets_strict_target=meets_strict,
        quality_score=quality_score,
    )


def recommend_stations(
    audited: Sequence[StationAuditMetrics],
    config: AppConfig,
) -> tuple[list[StationAuditMetrics], list[StationAuditMetrics]]:
    """Recommend 4-8 quality-first, jurisdiction-balanced stations (reference-grade preferred)."""
    disc_cfg = config.coverage_discovery

    tier1_ref = sorted(
        (
            s
            for s in audited
            if s.meets_strict_target and s.provider_reliability_tier == "reference"
        ),
        key=lambda s: s.quality_score,
        reverse=True,
    )
    tier2_ref = sorted(
        (
            s
            for s in audited
            if not s.meets_strict_target
            and s.provider_reliability_tier == "reference"
            and s.stubble_seasons_ge_50pct >= disc_cfg.min_stubble_seasons
            and s.recent_gap_days is not None
            and s.recent_gap_days <= 30.0
            and s.usable_pct >= 75.0
            and s.span_years >= 1.0
        ),
        key=lambda s: s.quality_score,
        reverse=True,
    )
    tier1_low_cost = sorted(
        (
            s
            for s in audited
            if s.meets_strict_target and s.provider_reliability_tier != "reference"
        ),
        key=lambda s: s.quality_score,
        reverse=True,
    )

    recommended: list[StationAuditMetrics] = []
    chosen_ids: set[int] = set()
    covered_cities: set[str] = set()
    seen_subregions: set[str] = set()

    def _add_station(station: StationAuditMetrics, reason: str) -> None:
        chosen_ids.add(station.location_id)
        covered_cities.add(station.jurisdiction_city)
        seen_subregions.add(station.jurisdiction_subregion)
        recommended.append(station.model_copy(update={"recommendation_reason": reason}))

    def _fill_group(pool: Sequence[StationAuditMetrics], label: str) -> None:
        for station in pool:
            if len(recommended) >= disc_cfg.recommend_max_stations:
                break
            if (
                station.location_id not in chosen_ids
                and station.jurisdiction_subregion not in seen_subregions
            ):
                _add_station(
                    station,
                    f"{label} Best in {station.jurisdiction_subregion} "
                    f"({station.jurisdiction_city}; {station.span_years:.2f}y, "
                    f"{station.usable_pct:.1f}% usable).",
                )
        for station in pool:
            if len(recommended) >= disc_cfg.recommend_max_stations:
                break
            if (
                station.location_id not in chosen_ids
                and station.jurisdiction_city not in covered_cities
            ):
                _add_station(
                    station,
                    f"{label} Adds {station.jurisdiction_city} ({station.jurisdiction_state}) "
                    f"({station.span_years:.2f}y, {station.usable_pct:.1f}% usable).",
                )
        for station in pool:
            if len(recommended) >= disc_cfg.recommend_max_stations:
                break
            if station.location_id not in chosen_ids:
                _add_station(
                    station,
                    f"{label} High-reliability {station.jurisdiction_city} monitor "
                    f"(score {station.quality_score:.1f}).",
                )

    _fill_group(tier1_ref, "[Tier 1 Ref >=2y]")
    _fill_group(tier2_ref, "[Tier 2 Ref <2y, 2 stubble seasons]")
    if len(recommended) < disc_cfg.recommend_min_stations:
        _fill_group(tier1_low_cost, "[Tier 1 Low-Cost >=2y]")

    fallbacks = sorted(
        (s for s in audited if s.location_id not in chosen_ids and s.observed_hours > 0),
        key=lambda s: s.quality_score,
        reverse=True,
    )[:6]
    return recommended, fallbacks


def render_coverage_markdown(report: CoverageReportResult) -> str:
    """Render human-readable Markdown coverage discovery report."""
    lines: list[str] = [
        "# Phase 0 OpenAQ v3 Coverage Discovery Report",
        "",
        f"- **Generated (UTC):** `{report.generated_at_utc.strftime('%Y-%m-%d %H:%M UTC')}`",
        f"- **Generated (IST):** `{report.generated_at_ist}`",
        f"- **Target Cities Searched:** {report.target_cities_count} (25 km radius each)",
        f"- **Unique PM2.5 Stations Discovered:** {report.discovered_pm25_stations_count}",
        f"- **Stations Audited Successfully:** {report.audited_stations_count} "
        f"({report.audited_with_data_count} with data, "
        f"{report.audited_zero_obs_count} zero-observation)",
        f"- **Failed Sensor Audits (API / Transport Errors):** {report.failed_audits_count}",
        (
            "- **Stations Meeting Strict 2y + 2-Stubble-Season Target:** "
            f"{report.strict_qualifying_count}"
        ),
        "",
        "## Recommended Stations (4-8 Target)",
        "",
    ]

    if report.recommended_stations:
        header = (
            "| ID | Station | Jurisdiction (State) | Subregion | Tier | "
            "Span (yrs) | Usable % | Med/Max Outage (h) | Stubble Seasons | Rationale |"
        )
        divider = "| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :---: | :--- | :--- |"
        lines.extend([header, divider])
        for st in report.recommended_stations:
            stubble_str = ", ".join(
                f"{k}: {v:.0f}%" for k, v in st.stubble_season_completeness_pct.items()
            )
            jur_col = f"{st.jurisdiction_city} ({st.jurisdiction_state})"
            lines.append(
                f"| {st.location_id} | {st.name} | {jur_col} "
                f"| {st.jurisdiction_subregion} | {st.provider_reliability_tier} "
                f"| {st.span_years:.2f} | {st.usable_pct:.1f}% "
                f"| {st.median_outage_hours:.0f} / {st.max_outage_hours} "
                f"| {stubble_str or 'none'} | {st.recommendation_reason} |"
            )
    else:
        lines.append(
            "_No audited stations met recommendation quality criteria. "
            "See fallback candidates below._"
        )

    lines.extend(["", "## City-Level Discovery Summary", ""])
    lines.extend(
        [
            (
                "| City | State | Subregion | Radius (m) | PM2.5 Stations Found | "
                "Audited IDs | Failed IDs |"
            ),
            "| :--- | :--- | :--- | ---: | ---: | :--- | :--- |",
        ]
    )
    for c in report.city_summaries:
        audited_ids = ", ".join(str(sid) for sid in c.audited_station_ids) or "-"
        failed_ids = ", ".join(str(sid) for sid in c.failed_station_ids) or "-"
        lines.append(
            f"| {c.city} | {c.state} | {c.subregion} | {c.search_radius_m} "
            f"| {c.locations_found} | {audited_ids} | {failed_ids} |"
        )

    lines.extend(["", "## Audited Station Metrics", ""])
    if report.audited_stations:
        audit_header = (
            "| ID | Station | Jurisdiction | Tier | Grid | First (IST) | Last (IST) | "
            "Missing % | Med/Max Mo Miss % | Stuck % | Collisions/Dups | Strict |"
        )
        audit_divider = (
            "| ---: | :--- | :--- | :--- | :---: | :--- | :--- | ---: | :---: | "
            "---: | :---: | :---: |"
        )
        lines.extend([audit_header, audit_divider])
        for st in report.audited_stations:
            grid_lbl = f":{st.canonical_minute_utc:02d}Z"
            mo_col = f"{st.median_monthly_missing_pct:.1f}% / {st.max_monthly_missing_pct:.1f}%"
            col_dup = f"{st.offset_collision_count}/{st.duplicate_timestamp_count}"
            lines.append(
                f"| {st.location_id} | {st.name} "
                f"| {st.jurisdiction_city} ({st.jurisdiction_state}) "
                f"| {st.provider_reliability_tier} | {grid_lbl} "
                f"| {st.actual_first_ist or '-'} | {st.actual_last_ist or '-'} "
                f"| {st.overall_missing_pct:.1f}% | {mo_col} "
                f"| {st.stuck_sensor_pct:.2f}% | {col_dup} "
                f"| {'Yes' if st.meets_strict_target else 'No'} |"
            )
    else:
        lines.append("_No stations audited successfully._")

    lines.extend(["", "## Failed Sensor Audits", ""])
    if report.failed_audits:
        lines.append(
            "These sensors failed one or more 90-day chunks after retries; they are **not** "
            "counted as inactive or zero-observation sensors."
        )
        lines.append("")
        fail_header = (
            "| Location ID | Station | Jurisdiction | Sensor ID | Chunks OK/Total | "
            "Error Code | Retries | Failed At (IST) | Error Detail |"
        )
        fail_divider = "| ---: | :--- | :--- | ---: | :---: | :---: | ---: | :--- | :--- |"
        lines.extend([fail_header, fail_divider])
        for f in report.failed_audits:
            err_code = str(f.error_code) if f.error_code is not None else "transport"
            chunks_col = f"{f.successful_chunks}/{f.total_chunks}"
            lines.append(
                f"| {f.location_id} | {f.station_name} "
                f"| {f.jurisdiction_city} ({f.jurisdiction_state}) "
                f"| {f.sensor_id} | {chunks_col} | {err_code} | {f.retry_count} "
                f"| {f.failed_at_ist} | {f.error_message} |"
            )
    else:
        lines.append("_None - all attempted 90-day chunks completed without request exhaustion._")

    failed_ids_set = {f.location_id for f in report.failed_audits}
    inactive_discovered = [
        c
        for c in report.discovered_stations
        if c.location_id not in failed_ids_set
        and (
            c.is_mobile
            or c.metadata_last_utc is None
            or (report.generated_at_utc - c.metadata_last_utc).days > 45
        )
    ]
    zero_obs_audited = [s for s in report.audited_stations if s.observed_hours == 0]
    unreliable_audited = [
        s
        for s in report.audited_stations
        if s.observed_hours > 0
        and (
            s.usable_pct < 75.0
            or s.max_outage_hours >= 168
            or s.stuck_sensor_pct >= 5.0
            or (s.recent_gap_days is not None and s.recent_gap_days > 30.0)
        )
    ]

    lines.extend(["", "## Inactive, Zero-Observation & Unreliable Sensors", ""])
    inactive_summary = ", ".join(
        f"{c.location_id} ({c.name}, "
        f"last={c.metadata_last_utc.strftime('%Y-%m-%d') if c.metadata_last_utc else 'none'})"
        for c in inactive_discovered[:20]
    )
    if len(inactive_discovered) > 20:
        inactive_summary += " ..."
    lines.append(
        f"- **Inactive / Mobile / Stale Metadata ({len(inactive_discovered)} "
        f"of {report.discovered_pm25_stations_count} discovered, excluded from audit budget):** "
        f"{inactive_summary or 'none'}"
    )
    zero_summary = ", ".join(
        f"{s.location_id} ({s.name}, {s.jurisdiction_city})" for s in zero_obs_audited
    )
    lines.append(
        f"- **Audited with Zero Hourly Observations (HTTP 200 Empty, "
        f"{len(zero_obs_audited)}):** {zero_summary or 'none'}"
    )
    if unreliable_audited:
        for st in unreliable_audited:
            flags: list[str] = []
            if st.recent_gap_days is not None and st.recent_gap_days > 30.0:
                flags.append(f"stale ({st.recent_gap_days:.0f}d gap)")
            if st.usable_pct < 75.0:
                flags.append(f"low usable ({st.usable_pct:.1f}%)")
            if st.max_outage_hours >= 168:
                flags.append(f"long outage ({st.max_outage_hours}h)")
            if st.stuck_sensor_pct >= 5.0:
                flags.append(f"stuck ({st.stuck_sensor_pct:.1f}%)")
            lines.append(
                f"- **{st.location_id} ({st.name}, {st.jurisdiction_city}):** {', '.join(flags)}"
            )

    if report.notes:
        lines.extend(["", "## Notes & Caveats", ""])
        for note in report.notes:
            lines.append(f"- {note}")

    lines.append("")
    return "\n".join(lines)


def discover_and_evaluate_coverage(
    client: OpenAQDiscoveryClient,
    config: AppConfig,
    *,
    now_utc: datetime | None = None,
    output_md: Path | None = None,
    output_json: Path | None = None,
    progress: ProgressReporter | None = None,
) -> CoverageReportResult:
    """Run end-to-end Phase 0 OpenAQ station discovery, chunked hourly audit, and reporting."""
    reporter = progress or NullProgressReporter()
    disc_cfg = config.coverage_discovery
    if now_utc is None:
        reference_utc = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        query_end_utc = reference_utc.replace(hour=0) + timedelta(days=1)
    else:
        reference_utc = ensure_utc(now_utc).replace(minute=0, second=0, microsecond=0)
        query_end_utc = reference_utc
    query_start_utc = query_end_utc - timedelta(days=disc_cfg.audit_lookback_days)

    city_locations: dict[str, list[OpenAQLocation]] = {}
    reporter.start_task(
        "discover_cities",
        source="OpenAQ Discovery",
        operation="Scanning city locations",
        total=len(config.regions.cities),
    )
    for city in config.regions.cities:
        logger.info("Discovering OpenAQ PM2.5 locations near %s...", city.name)
        locs = client.fetch_locations_near(
            city.latitude,
            city.longitude,
            city.search_radius_m,
            parameters_id=config.apis.openaq.pm25_parameter_id,
        )
        city_locations[city.name] = locs
        reporter.advance(
            "discover_cities",
            station=city.name,
            fetched=len(locs),
            processed=len(locs),
        )
    reporter.finish_task("discover_cities")

    candidates = build_station_candidates(
        city_locations,
        config.regions.cities,
        pm25_parameter_id=config.apis.openaq.pm25_parameter_id,
    )
    to_audit = select_candidates_for_audit(candidates, config, reference_utc=reference_utc)
    skipped_candidates = max(len(candidates) - len(to_audit), 0)

    audited_metrics: list[StationAuditMetrics] = []
    failed_audits: list[FailedSensorAudit] = []
    reporter.start_task(
        "audit_stations",
        source="OpenAQ Audit",
        operation="Auditing 90d hourly chunks",
        total=len(to_audit),
    )
    if skipped_candidates > 0:
        reporter.advance("audit_stations", step=0, skipped=skipped_candidates)

    for cand in to_audit:
        logger.info(
            "Auditing hourly history for station %d (%s, %s [%s])...",
            cand.location_id,
            cand.name,
            cand.jurisdiction_city,
            cand.jurisdiction_state,
        )
        effective_start = query_start_utc
        if cand.metadata_first_utc is not None:
            meta_day = ensure_utc(cand.metadata_first_utc).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            if meta_day > effective_start:
                effective_start = meta_day

        chunk_res = client.fetch_sensor_hours_chunked(
            cand.primary_pm25_sensor_id,
            datetime_from=effective_start,
            datetime_to=query_end_utc,
            chunk_days=disc_cfg.chunk_days,
            max_pages_per_chunk=disc_cfg.max_pages_per_chunk,
            max_failed_chunks=disc_cfg.max_failed_chunks_per_sensor,
        )
        date_span = f"{effective_start:%Y-%m-%d}..{query_end_utc:%Y-%m-%d}"
        st_label = f"{cand.location_id} ({cand.jurisdiction_city})"
        if chunk_res.failed_chunks:
            failed_utc = datetime.now(UTC)
            first_fail = chunk_res.failed_chunks[0]
            logger.error(
                "Hourly audit incomplete for station %d sensor %d (%s): "
                "%d/%d chunks succeeded, %d failed [first code=%s, retries=%d]; continuing.",
                cand.location_id,
                cand.primary_pm25_sensor_id,
                cand.name,
                chunk_res.completed_chunks,
                chunk_res.total_chunks,
                len(chunk_res.failed_chunks),
                first_fail.error_code,
                first_fail.retry_count,
            )
            failed_audits.append(
                FailedSensorAudit(
                    location_id=cand.location_id,
                    station_name=cand.name,
                    jurisdiction_city=cand.jurisdiction_city,
                    jurisdiction_state=cand.jurisdiction_state,
                    nearest_target_city=cand.nearest_target_city,
                    nearest_subregion=cand.nearest_subregion,
                    sensor_id=cand.primary_pm25_sensor_id,
                    error_code=first_fail.error_code,
                    retry_count=sum(fc.retry_count for fc in chunk_res.failed_chunks),
                    successful_chunks=chunk_res.completed_chunks,
                    total_chunks=chunk_res.total_chunks,
                    failed_chunks=chunk_res.failed_chunks,
                    error_message=first_fail.error_message,
                    failed_at_utc=failed_utc,
                    failed_at_ist=format_ist(failed_utc, config.project.display_timezone) or "",
                )
            )
            reporter.advance(
                "audit_stations",
                station=st_label,
                date_range=date_span,
                retry_status=f"failed HTTP {first_fail.error_code}",
                fetched=len(chunk_res.records),
                failed=1,
                retries=sum(fc.retry_count for fc in chunk_res.failed_chunks),
            )
            continue

        audited_metrics.append(
            analyze_hourly_coverage(cand, chunk_res.records, config, reference_utc=reference_utc)
        )
        reporter.advance(
            "audit_stations",
            station=st_label,
            date_range=date_span,
            fetched=len(chunk_res.records),
            processed=1,
        )
    reporter.finish_task("audit_stations")

    audited_metrics.sort(key=lambda s: s.quality_score, reverse=True)
    audited_ids_set = {s.location_id for s in audited_metrics}
    failed_ids_set = {f.location_id for f in failed_audits}
    with_data_count = sum(1 for s in audited_metrics if s.observed_hours > 0)
    zero_obs_count = sum(1 for s in audited_metrics if s.observed_hours == 0)

    city_summaries = [
        CityCoverageAudit(
            city=city.name,
            state=city.state,
            subregion=city.subregion,
            search_radius_m=city.search_radius_m,
            locations_found=len(city_locations.get(city.name, [])),
            pm25_station_ids=sorted({loc.id for loc in city_locations.get(city.name, [])}),
            audited_station_ids=sorted(
                {loc.id for loc in city_locations.get(city.name, []) if loc.id in audited_ids_set}
            ),
            failed_station_ids=sorted(
                {loc.id for loc in city_locations.get(city.name, []) if loc.id in failed_ids_set}
            ),
        )
        for city in config.regions.cities
    ]

    recommended, fallbacks = recommend_stations(audited_metrics, config)
    strict_count = sum(1 for s in audited_metrics if s.meets_strict_target)

    notes: list[str] = [
        "OpenAQ v3 hourly timestamps follow exclusive period-ending UTC convention. "
        "CPCB stations in India aggregate on IST clock hours (:30Z UTC, e.g. 20:30Z = 02:00 IST); "
        "original :30Z vs :00Z minutes are preserved without blind truncation.",
        "Pre-2024-10-23 non-CPCB dual-grid windows (:00Z and :30Z) are resolved by selecting "
        "one canonical grid per sensor without silent overwrites; collision counts are reported.",
        "Leakage-safe weather alignment rule: CPCB :30Z IST-hour observations join to UTC-hourly "
        "weather at floor_utc_hour (weather_ts <= obs_end_utc, midpoint of the 1h PM2.5 window).",
        f"Hourly queries use {disc_cfg.chunk_days}-day windows to prevent OpenAQ 408 timeouts.",
        f"Stuck sensor rule: >= {disc_cfg.stuck_sensor_consecutive_hours} "
        "consecutive identical finite PM2.5 readings.",
        f"Range check: flags values < {disc_cfg.impossible_low_ug_m3} or "
        f"> {disc_cfg.impossible_high_ug_m3} ug/m3.",
    ]
    if failed_audits:
        notes.append(
            f"{len(failed_audits)} sensor audit(s) had failed 90-day chunk(s) and were excluded "
            "from coverage percentages rather than fabricated as zero observations."
        )
    if len(recommended) < disc_cfg.recommend_min_stations:
        notes.append(
            f"Only {len(recommended)} audited station(s) satisfied recommendation criteria; "
            "review fallback candidates before approving Phase 1 list."
        )

    report = CoverageReportResult(
        generated_at_utc=reference_utc,
        generated_at_ist=format_ist(reference_utc, config.project.display_timezone) or "",
        display_timezone=config.project.display_timezone,
        target_cities_count=len(config.regions.cities),
        discovered_pm25_stations_count=len(candidates),
        audited_stations_count=len(audited_metrics),
        audited_with_data_count=with_data_count,
        audited_zero_obs_count=zero_obs_count,
        failed_audits_count=len(failed_audits),
        strict_qualifying_count=strict_count,
        city_summaries=city_summaries,
        discovered_stations=candidates,
        audited_stations=audited_metrics,
        failed_audits=failed_audits,
        recommended_stations=recommended,
        fallback_stations=fallbacks,
        notes=notes,
    )

    md_path = output_md or config.paths.coverage_report_path
    json_path = output_json or config.paths.coverage_summary_json
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_coverage_markdown(report), encoding="utf-8")
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    return report
