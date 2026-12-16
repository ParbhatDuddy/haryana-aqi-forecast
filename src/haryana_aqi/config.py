"""Typed configuration and environment secret loading."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, cast
from zoneinfo import ZoneInfo

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ProjectConfig(BaseModel):
    """Top-level project metadata and timezone rules."""

    name: str
    display_name: str
    disclaimer: str
    storage_timezone: Literal["UTC"] = "UTC"
    display_timezone: str = "Asia/Kolkata"
    random_seed: int = 42

    @field_validator("display_timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        ZoneInfo(value)
        return value


class PathsConfig(BaseModel):
    """Project artifact and raw cache locations."""

    raw_data_dir: Path
    discovery_cache_dir: Path
    coverage_report_path: Path
    coverage_summary_json: Path


class OpenAQConfig(BaseModel):
    """Verified OpenAQ API v3 settings and rate limits."""

    base_url: str
    pm25_parameter_id: int = 2
    max_radius_m: int = Field(default=25000, le=25000, gt=0)
    max_limit: int = Field(default=1000, le=1000, gt=0)
    rate_limit_per_minute: int = 60
    rate_limit_per_hour: int = 2000
    safe_requests_per_minute: int = Field(default=45, gt=0, le=60)
    timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=5, ge=0)
    backoff_base_seconds: float = Field(default=1.5, gt=0)
    max_backoff_seconds: float = Field(default=30.0, gt=0)
    timestamp_convention: Literal["period_ending_utc"] = "period_ending_utc"


class OpenMeteoConfig(BaseModel):
    """Open-Meteo endpoint configuration."""

    archive_url: str
    forecast_url: str
    air_quality_url: str
    default_timezone: Literal["UTC"] = "UTC"
    wind_speed_unit: Literal["ms", "kmh"] = "ms"
    rate_limit_per_minute: int = 600
    rate_limit_per_hour: int = 5000
    rate_limit_per_day: int = 10000


class NasaFirmsConfig(BaseModel):
    """NASA FIRMS Area CSV API settings."""

    area_csv_base_url: str
    availability_csv_base_url: str
    max_day_range: int = Field(default=5, ge=1, le=5)
    rate_limit_transactions_per_10min: int = 5000
    archive_sources: list[str]
    nrt_sources: list[str]


class ApisConfig(BaseModel):
    """External data source API specifications."""

    openaq: OpenAQConfig
    open_meteo: OpenMeteoConfig
    nasa_firms: NasaFirmsConfig


class CpcbBreakpoint(BaseModel):
    """Single CPCB National AQI PM2.5 breakpoint interval."""

    category: str
    aqi_min: int = Field(ge=0, le=500)
    aqi_max: int = Field(ge=0, le=500)
    pm25_min: float = Field(ge=0.0)
    pm25_max: float | None = None
    color: str

    @model_validator(mode="after")
    def _validate_bounds(self) -> CpcbBreakpoint:
        if self.aqi_max < self.aqi_min:
            raise ValueError("aqi_max must be >= aqi_min")
        if self.pm25_max is not None and self.pm25_max <= self.pm25_min:
            raise ValueError("pm25_max must be > pm25_min")
        return self


class CoverageDiscoveryConfig(BaseModel):
    """Thresholds and budgets for Phase 0 station coverage discovery."""

    search_radius_m: int = Field(default=25000, gt=0, le=25000)
    target_min_years: float = Field(default=2.0, gt=0)
    min_metadata_span_days: int = Field(default=365, ge=0)
    audit_lookback_days: int = Field(default=900, gt=0)
    stubble_months: list[int] = Field(default_factory=lambda: [10, 11])
    min_stubble_seasons: int = Field(default=2, ge=1)
    max_candidates_per_city: int = Field(default=3, ge=1)
    max_stations_to_audit: int = Field(default=45, ge=1)
    max_pages_per_sensor: int = Field(default=30, ge=1)
    stuck_sensor_consecutive_hours: int = Field(default=6, ge=2)
    impossible_low_ug_m3: float = 0.0
    impossible_high_ug_m3: float = 1000.0
    recommend_min_stations: int = Field(default=4, ge=1)
    recommend_max_stations: int = Field(default=8, ge=1)

    @model_validator(mode="after")
    def _validate_recommend_bounds(self) -> CoverageDiscoveryConfig:
        if self.recommend_max_stations < self.recommend_min_stations:
            raise ValueError("recommend_max_stations must be >= recommend_min_stations")
        for month in self.stubble_months:
            if not 1 <= month <= 12:
                raise ValueError(f"Invalid stubble month: {month}")
        return self


class CityTarget(BaseModel):
    """Target city center and OpenAQ search radius."""

    name: str
    state: str
    subregion: str
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    search_radius_m: int = Field(default=25000, gt=0, le=25000)


class RegionsConfig(BaseModel):
    """Collection of regional target cities."""

    cities: list[CityTarget] = Field(min_length=1)


class AppConfig(BaseModel):
    """Combined validated application configuration."""

    project: ProjectConfig
    paths: PathsConfig
    apis: ApisConfig
    cpcb_pm25_breakpoints: list[CpcbBreakpoint] = Field(min_length=6)
    coverage_discovery: CoverageDiscoveryConfig
    regions: RegionsConfig


class EnvSettings(BaseSettings):
    """Environment secrets loaded from `.env` or process environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openaq_api_key: SecretStr | None = None
    firms_map_key: SecretStr | None = None

    def active_secret_values(self) -> list[str]:
        """Return non-empty secret strings for log redaction."""
        values: list[str] = []
        for field in (self.openaq_api_key, self.firms_map_key):
            if field is not None:
                raw = field.get_secret_value().strip()
                if raw:
                    values.append(raw)
        return values

    def has_openaq_key(self) -> bool:
        """Return True when a non-empty OpenAQ API key is configured."""
        return self.openaq_api_key is not None and bool(
            self.openaq_api_key.get_secret_value().strip()
        )

    def has_firms_key(self) -> bool:
        """Return True when a non-empty NASA FIRMS MAP_KEY is configured."""
        return self.firms_map_key is not None and bool(
            self.firms_map_key.get_secret_value().strip()
        )


def _load_yaml(path: Path) -> dict[str, object]:
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    loaded: object = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    mapping = cast(dict[object, object], loaded)
    return {str(k): v for k, v in mapping.items()}


def load_config(
    settings_path: Path = Path("configs/settings.yaml"),
    regions_path: Path = Path("configs/regions.yaml"),
) -> AppConfig:
    """Load and validate settings and region definitions from YAML files."""
    settings_data = _load_yaml(settings_path)
    regions_data = _load_yaml(regions_path)
    return AppConfig.model_validate({**settings_data, "regions": regions_data})


def load_env_settings(env_file: Path | None = Path(".env")) -> EnvSettings:
    """Load environment secrets safely without printing or logging raw values."""
    values: dict[str, str] = {}
    if env_file is not None and env_file.exists():
        raw_env = dotenv_values(env_file)
        for key, val in raw_env.items():
            if val is not None:
                values[key.lower()] = val
    for env_key in ("OPENAQ_API_KEY", "FIRMS_MAP_KEY"):
        if env_key in os.environ:
            values[env_key.lower()] = os.environ[env_key]
    return EnvSettings.model_validate(values)
