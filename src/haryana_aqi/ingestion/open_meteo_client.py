"""Open-Meteo Archive (ERA5), Operational Forecast, and CAMS Air Quality clients."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast

import httpx
from pydantic import BaseModel, Field

from haryana_aqi.config import OpenMeteoConfig
from haryana_aqi.http_base import CachedHttpClient
from haryana_aqi.timestamps import ensure_utc

ARCHIVE_WEATHER_VARS = (
    "temperature_2m,relative_humidity_2m,surface_pressure,"
    "precipitation,wind_speed_10m,wind_direction_10m,boundary_layer_height"
)
CAMS_AIR_QUALITY_VARS = "pm2_5,pm10,nitrogen_dioxide,ozone"


class ArchiveWeatherRecord(BaseModel):
    """Hourly ERA5 historical weather observation in UTC."""

    location_id: int
    timestamp_utc: datetime
    temperature_2m_c: float | None = None
    relative_humidity_2m_pct: float | None = None
    surface_pressure_hpa: float | None = None
    precipitation_mm: float | None = None
    wind_speed_10m_ms: float | None = None
    wind_direction_10m_deg: float | None = None
    boundary_layer_height_m: float | None = None
    ingested_at_utc: datetime


class OperationalForecastRecord(BaseModel):
    """Hourly Open-Meteo /v1/forecast snapshot keyed by client `retrieved_at_utc`."""

    location_id: int
    retrieved_at_utc: datetime
    valid_time_utc: datetime
    lead_hours: int = Field(ge=0)
    temperature_2m_c: float | None = None
    relative_humidity_2m_pct: float | None = None
    surface_pressure_hpa: float | None = None
    precipitation_mm: float | None = None
    wind_speed_10m_ms: float | None = None
    wind_direction_10m_deg: float | None = None
    boundary_layer_height_m: float | None = None


class CamsAirQualityRecord(BaseModel):
    """Hourly Open-Meteo CAMS air quality observation/forecast in ug/m3."""

    location_id: int
    timestamp_utc: datetime
    pm2_5_ug_m3: float | None = None
    pm10_ug_m3: float | None = None
    nitrogen_dioxide_ug_m3: float | None = None
    ozone_ug_m3: float | None = None
    source_mode: Literal["historical", "operational_forecast"]
    retrieved_at_utc: datetime


def _parse_iso_utc(raw_ts: str) -> datetime:
    cleaned = raw_ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    return ensure_utc(dt)


def _as_float(val: object) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    return None


def _iter_date_chunks(start_d: date, end_d: date, chunk_days: int) -> list[tuple[date, date]]:
    chunks: list[tuple[date, date]] = []
    cursor = start_d
    while cursor <= end_d:
        nxt = min(cursor + timedelta(days=chunk_days - 1), end_d)
        chunks.append((cursor, nxt))
        cursor = nxt + timedelta(days=1)
    return chunks


class OpenMeteoIngestionClient:
    """Client for Open-Meteo Archive, Forecast, and CAMS Air Quality APIs."""

    def __init__(
        self,
        config: OpenMeteoConfig,
        cache_dir: Path,
        *,
        manifest_path: Path | None = None,
        archive_http_client: httpx.Client | None = None,
        forecast_http_client: httpx.Client | None = None,
        air_quality_http_client: httpx.Client | None = None,
        refresh: bool = False,
        min_request_interval_seconds: float | None = None,
        on_retry: Callable[[int, int, int | None, float], None] | None = None,
    ) -> None:
        self._config = config
        rpm = min(config.rate_limit_per_minute, 300)
        self._archive = CachedHttpClient(
            source="open_meteo_archive",
            base_url=config.archive_url,
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            safe_requests_per_minute=rpm,
            http_client=archive_http_client,
            refresh=refresh,
            min_request_interval_seconds=min_request_interval_seconds,
            on_retry=on_retry,
        )
        self._forecast = CachedHttpClient(
            source="open_meteo_forecast",
            base_url=config.forecast_url,
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            safe_requests_per_minute=rpm,
            http_client=forecast_http_client,
            refresh=refresh,
            min_request_interval_seconds=min_request_interval_seconds,
            on_retry=on_retry,
        )
        self._cams = CachedHttpClient(
            source="open_meteo_cams",
            base_url=config.air_quality_url,
            cache_dir=cache_dir,
            manifest_path=manifest_path,
            safe_requests_per_minute=rpm,
            http_client=air_quality_http_client,
            refresh=refresh,
            min_request_interval_seconds=min_request_interval_seconds,
            on_retry=on_retry,
        )

    def set_on_retry(self, callback: Callable[[int, int, int | None, float], None] | None) -> None:
        """Attach or clear live retry callback across Archive, Forecast, and CAMS clients."""
        self._archive.set_on_retry(callback)
        self._forecast.set_on_retry(callback)
        self._cams.set_on_retry(callback)

    def __enter__(self) -> OpenMeteoIngestionClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close all Open-Meteo HTTP clients."""
        self._archive.close()
        self._forecast.close()
        self._cams.close()

    def fetch_archive_weather(
        self,
        *,
        location_id: int,
        latitude: float,
        longitude: float,
        start_date: date,
        end_date: date,
        chunk_days: int = 180,
        ingested_at_utc: datetime | None = None,
    ) -> list[ArchiveWeatherRecord]:
        """Fetch historical ERA5 weather in UTC using `start_date`/`end_date` chunks."""
        if end_date < start_date:
            return []
        ingested_ts = ensure_utc(ingested_at_utc or datetime.now(UTC))
        out: list[ArchiveWeatherRecord] = []

        for c_start, c_end in _iter_date_chunks(start_date, end_date, chunk_days):
            params: dict[str, Any] = {
                "latitude": round(latitude, 6),
                "longitude": round(longitude, 6),
                "start_date": c_start.isoformat(),
                "end_date": c_end.isoformat(),
                "hourly": ARCHIVE_WEATHER_VARS,
                "wind_speed_unit": self._config.wind_speed_unit,
                "timezone": self._config.default_timezone,
            }
            payload = self._archive.get_json("", params)
            hourly = cast(dict[str, list[Any]], payload.get("hourly", {}))
            times = cast(list[str], hourly.get("time", []))
            for idx, ts_str in enumerate(times):
                out.append(
                    ArchiveWeatherRecord(
                        location_id=location_id,
                        timestamp_utc=_parse_iso_utc(ts_str),
                        temperature_2m_c=_as_float(hourly.get("temperature_2m", [])[idx])
                        if idx < len(hourly.get("temperature_2m", []))
                        else None,
                        relative_humidity_2m_pct=_as_float(
                            hourly.get("relative_humidity_2m", [])[idx]
                        )
                        if idx < len(hourly.get("relative_humidity_2m", []))
                        else None,
                        surface_pressure_hpa=_as_float(hourly.get("surface_pressure", [])[idx])
                        if idx < len(hourly.get("surface_pressure", []))
                        else None,
                        precipitation_mm=_as_float(hourly.get("precipitation", [])[idx])
                        if idx < len(hourly.get("precipitation", []))
                        else None,
                        wind_speed_10m_ms=_as_float(hourly.get("wind_speed_10m", [])[idx])
                        if idx < len(hourly.get("wind_speed_10m", []))
                        else None,
                        wind_direction_10m_deg=_as_float(hourly.get("wind_direction_10m", [])[idx])
                        if idx < len(hourly.get("wind_direction_10m", []))
                        else None,
                        boundary_layer_height_m=_as_float(
                            hourly.get("boundary_layer_height", [])[idx]
                        )
                        if idx < len(hourly.get("boundary_layer_height", []))
                        else None,
                        ingested_at_utc=ingested_ts,
                    )
                )
        return out

    def fetch_operational_forecast(
        self,
        *,
        location_id: int,
        latitude: float,
        longitude: float,
        forecast_days: int = 3,
        past_days: int = 0,
        retrieved_at_utc: datetime | None = None,
    ) -> list[OperationalForecastRecord]:
        """Fetch live `/v1/forecast` snapshot keyed by `retrieved_at_utc` (never issue_time)."""
        if not 1 <= forecast_days <= 7:
            raise ValueError("forecast_days must be in 1..7 for Open-Meteo /v1/forecast")
        retrieved_ts = ensure_utc(retrieved_at_utc or datetime.now(UTC)).replace(
            second=0, microsecond=0
        )
        retrieved_hour = retrieved_ts.replace(minute=0)
        params: dict[str, Any] = {
            "latitude": round(latitude, 6),
            "longitude": round(longitude, 6),
            "past_days": past_days,
            "forecast_days": forecast_days,
            "hourly": ARCHIVE_WEATHER_VARS,
            "wind_speed_unit": self._config.wind_speed_unit,
            "timezone": self._config.default_timezone,
        }
        payload = self._forecast.get_json("", params, bypass_cache=True)
        hourly = cast(dict[str, list[Any]], payload.get("hourly", {}))
        times = cast(list[str], hourly.get("time", []))

        out: list[OperationalForecastRecord] = []
        for idx, ts_str in enumerate(times):
            valid_ts = _parse_iso_utc(ts_str)
            lead_h = int((valid_ts - retrieved_hour).total_seconds() // 3600)
            if lead_h < 0:
                continue
            out.append(
                OperationalForecastRecord(
                    location_id=location_id,
                    retrieved_at_utc=retrieved_ts,
                    valid_time_utc=valid_ts,
                    lead_hours=lead_h,
                    temperature_2m_c=_as_float(hourly.get("temperature_2m", [])[idx])
                    if idx < len(hourly.get("temperature_2m", []))
                    else None,
                    relative_humidity_2m_pct=_as_float(hourly.get("relative_humidity_2m", [])[idx])
                    if idx < len(hourly.get("relative_humidity_2m", []))
                    else None,
                    surface_pressure_hpa=_as_float(hourly.get("surface_pressure", [])[idx])
                    if idx < len(hourly.get("surface_pressure", []))
                    else None,
                    precipitation_mm=_as_float(hourly.get("precipitation", [])[idx])
                    if idx < len(hourly.get("precipitation", []))
                    else None,
                    wind_speed_10m_ms=_as_float(hourly.get("wind_speed_10m", [])[idx])
                    if idx < len(hourly.get("wind_speed_10m", []))
                    else None,
                    wind_direction_10m_deg=_as_float(hourly.get("wind_direction_10m", [])[idx])
                    if idx < len(hourly.get("wind_direction_10m", []))
                    else None,
                    boundary_layer_height_m=_as_float(hourly.get("boundary_layer_height", [])[idx])
                    if idx < len(hourly.get("boundary_layer_height", []))
                    else None,
                )
            )
        return out

    def _parse_cams_payload(
        self,
        *,
        location_id: int,
        payload: dict[str, Any],
        source_mode: Literal["historical", "operational_forecast"],
        retrieved_at_utc: datetime,
    ) -> list[CamsAirQualityRecord]:
        hourly = cast(dict[str, list[Any]], payload.get("hourly", {}))
        times = cast(list[str], hourly.get("time", []))
        out: list[CamsAirQualityRecord] = []
        for idx, ts_str in enumerate(times):
            out.append(
                CamsAirQualityRecord(
                    location_id=location_id,
                    timestamp_utc=_parse_iso_utc(ts_str),
                    pm2_5_ug_m3=_as_float(hourly.get("pm2_5", [])[idx])
                    if idx < len(hourly.get("pm2_5", []))
                    else None,
                    pm10_ug_m3=_as_float(hourly.get("pm10", [])[idx])
                    if idx < len(hourly.get("pm10", []))
                    else None,
                    nitrogen_dioxide_ug_m3=_as_float(hourly.get("nitrogen_dioxide", [])[idx])
                    if idx < len(hourly.get("nitrogen_dioxide", []))
                    else None,
                    ozone_ug_m3=_as_float(hourly.get("ozone", [])[idx])
                    if idx < len(hourly.get("ozone", []))
                    else None,
                    source_mode=source_mode,
                    retrieved_at_utc=retrieved_at_utc,
                )
            )
        return out

    def fetch_cams_historical(
        self,
        *,
        location_id: int,
        latitude: float,
        longitude: float,
        start_date: date,
        end_date: date,
        chunk_days: int = 180,
        retrieved_at_utc: datetime | None = None,
    ) -> list[CamsAirQualityRecord]:
        """Fetch historical CAMS hourly data via `start_date`/`end_date` chunks."""
        if end_date < start_date:
            return []
        ret_ts = ensure_utc(retrieved_at_utc or datetime.now(UTC))
        out: list[CamsAirQualityRecord] = []
        for c_start, c_end in _iter_date_chunks(start_date, end_date, chunk_days):
            params: dict[str, Any] = {
                "latitude": round(latitude, 6),
                "longitude": round(longitude, 6),
                "start_date": c_start.isoformat(),
                "end_date": c_end.isoformat(),
                "hourly": CAMS_AIR_QUALITY_VARS,
                "timezone": self._config.default_timezone,
            }
            payload = self._cams.get_json("", params)
            out.extend(
                self._parse_cams_payload(
                    location_id=location_id,
                    payload=payload,
                    source_mode="historical",
                    retrieved_at_utc=ret_ts,
                )
            )
        return out

    def fetch_cams_operational(
        self,
        *,
        location_id: int,
        latitude: float,
        longitude: float,
        forecast_days: int = 5,
        past_days: int = 0,
        retrieved_at_utc: datetime | None = None,
    ) -> list[CamsAirQualityRecord]:
        """Fetch operational CAMS forecast (strictly `forecast_days` in 1..5)."""
        if not 1 <= forecast_days <= 5:
            raise ValueError(
                "CAMS operational forecast_days must be in 1..5 "
                "(>=6 days pads trailing hours with nulls)."
            )
        if not 0 <= past_days <= 92:
            raise ValueError("CAMS past_days must be in 0..92.")
        ret_ts = ensure_utc(retrieved_at_utc or datetime.now(UTC))
        params: dict[str, Any] = {
            "latitude": round(latitude, 6),
            "longitude": round(longitude, 6),
            "past_days": past_days,
            "forecast_days": forecast_days,
            "hourly": CAMS_AIR_QUALITY_VARS,
            "timezone": self._config.default_timezone,
        }
        payload = self._cams.get_json("", params, bypass_cache=True)
        return self._parse_cams_payload(
            location_id=location_id,
            payload=payload,
            source_mode="operational_forecast",
            retrieved_at_utc=ret_ts,
        )
