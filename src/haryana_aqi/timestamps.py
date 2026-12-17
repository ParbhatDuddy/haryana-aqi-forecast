"""Canonical UTC/IST timestamp handling and weather alignment helpers.

OpenAQ v3 `/sensors/{id}/hours` endpoints return exclusive period-ending
timestamps (`[datetimeFrom, datetimeTo)`). In India (`Asia/Kolkata`, UTC+05:30):

- CPCB / HSPCB / DPCC / UPPCB / CPCC sensors aggregate on IST clock hours, so
  `period.datetimeTo.utc` ends at `:30:00Z` (e.g. `2025-02-18T20:30:00Z` equals
  `2025-02-19 02:00:00+05:30 IST`, covering `01:00-02:00 IST`).
- Prior to 2024-10-23T15:00Z, non-CPCB sensors in India (e.g. AirNow, Clarity,
  AirGradient) emitted overlapping `:00:00Z` and `:30:00Z` rolling 1-hour windows;
  after 2024-10-23T15:00Z, all India sensors emit `:30:00Z` IST-aligned hours.

To preserve raw semantics without silent overwrites:
1. Original UTC minutes (`:00` vs `:30`) are preserved when parsing records.
2. Exact duplicate timestamps are detected and averaged deterministically only
   when needed, recording exact duplicate/conflict counts.
3. Mixed `:00Z`/`:30Z` windows select one canonical hourly grid per provider/sensor
   (`:30Z` for CPCB or dominant continuous `:30Z` streams; `:00Z` when `:00Z` is
   the dominant continuous stream), recording excluded offset collisions.
4. Hourly UTC weather (`:00Z`, e.g. Open-Meteo) joins to CPCB `:30Z` targets via
   `floor_utc_hour` (`20:30Z -> 20:00Z`), which falls at the midpoint of the
   `[19:30Z, 20:30Z)` PM2.5 interval and strictly satisfies `weather_ts <= obs_end_utc`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class NormalizedHourlySeries:
    """Result of deterministic deduplication and provider-aware grid selection."""

    values_by_hour: dict[datetime, float | None]
    canonical_minute_utc: int
    raw_records_count: int
    raw_first_utc: datetime | None
    raw_last_utc: datetime | None
    duplicate_timestamp_count: int
    duplicate_value_conflict_count: int
    offset_collision_count: int
    offset_records_excluded_count: int


def ensure_utc(dt: datetime) -> datetime:
    """Return timezone-aware UTC datetime."""
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return aware


def parse_period_end_utc(
    datetime_from: datetime | None,
    datetime_to: datetime | None,
) -> datetime | None:
    """Parse OpenAQ period-ending UTC timestamp preserving minute precision (`:00` or `:30`)."""
    if datetime_to is not None:
        return ensure_utc(datetime_to).replace(second=0, microsecond=0)
    if datetime_from is not None:
        return (ensure_utc(datetime_from) + timedelta(hours=1)).replace(second=0, microsecond=0)
    return None


def format_ist(dt_utc: datetime | None, tz_name: str = "Asia/Kolkata") -> str | None:
    """Format UTC timestamp in IST (`Asia/Kolkata`) preserving exact hour/minute."""
    if dt_utc is None:
        return None
    return ensure_utc(dt_utc).astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d %H:%M IST")


def align_observation_to_weather_hour_utc(period_end_utc: datetime) -> datetime:
    """Map an observation's period-end UTC timestamp to the leakage-safe UTC weather hour.

    For `:30Z` IST-aligned hours (e.g. `20:30Z` covering `19:30Z..20:30Z`), returns
    `20:00Z` (midpoint of the 1h PM2.5 window, strictly `<= period_end_utc`).
    For `:00Z` UTC-aligned hours, returns `period_end_utc` unchanged.
    """
    utc_dt = ensure_utc(period_end_utc)
    return utc_dt.replace(minute=0, second=0, microsecond=0)


def normalize_hourly_records(
    timestamped_values: Sequence[tuple[datetime, float | None]],
    *,
    provider_name: str,
) -> NormalizedHourlySeries:
    """Deduplicate exact timestamps and select canonical hourly grid without silent overwrites."""
    if not timestamped_values:
        return NormalizedHourlySeries(
            values_by_hour={},
            canonical_minute_utc=30 if provider_name.lower() == "cpcb" else 0,
            raw_records_count=0,
            raw_first_utc=None,
            raw_last_utc=None,
            duplicate_timestamp_count=0,
            duplicate_value_conflict_count=0,
            offset_collision_count=0,
            offset_records_excluded_count=0,
        )

    grouped: dict[datetime, list[float | None]] = {}
    raw_timestamps: list[datetime] = []
    for raw_ts, val in timestamped_values:
        ts = ensure_utc(raw_ts).replace(second=0, microsecond=0)
        raw_timestamps.append(ts)
        grouped.setdefault(ts, []).append(val)

    raw_first_utc = min(raw_timestamps)
    raw_last_utc = max(raw_timestamps)

    deduped: dict[datetime, float | None] = {}
    duplicate_timestamp_count = 0
    duplicate_value_conflict_count = 0

    for ts, vals in grouped.items():
        if len(vals) > 1:
            duplicate_timestamp_count += len(vals) - 1
        finite_vals = [v for v in vals if v is not None and math.isfinite(v)]
        if not finite_vals:
            deduped[ts] = None
            continue
        first_v = finite_vals[0]
        if any(not math.isclose(v, first_v, rel_tol=0.0, abs_tol=1e-6) for v in finite_vals[1:]):
            duplicate_value_conflict_count += 1
            deduped[ts] = sum(finite_vals) / len(finite_vals)
        else:
            deduped[ts] = first_v

    minute_counts: dict[int, int] = {}
    for ts in deduped:
        minute_counts[ts.minute] = minute_counts.get(ts.minute, 0) + 1

    # Provider-aware canonical grid selection:
    # - CPCB sensors align to IST hours (:30Z).
    # - Non-CPCB sensors pick whichever hourly offset (:30 or :00) has wider/more recent
    #   coverage so dual pre-2024-10-23 OpenAQ aggregations never collide silently.
    if provider_name.lower() == "cpcb":
        canonical_minute = 30 if minute_counts.get(30, 0) >= minute_counts.get(0, 0) else 0
    else:
        count_30 = minute_counts.get(30, 0)
        count_00 = minute_counts.get(0, 0)
        if count_30 == 0 and count_00 > 0:
            canonical_minute = 0
        elif count_00 == 0 and count_30 > 0:
            canonical_minute = 30
        else:
            last_30 = max((ts for ts in deduped if ts.minute == 30), default=raw_first_utc)
            last_00 = max((ts for ts in deduped if ts.minute == 0), default=raw_first_utc)
            if count_30 > count_00 or (last_30 > last_00 and count_30 >= count_00 * 0.5):
                canonical_minute = 30
            else:
                canonical_minute = 0

    canonical_values: dict[datetime, float | None] = {}
    off_grid_hours: set[datetime] = set()
    offset_records_excluded_count = 0

    for ts, val in deduped.items():
        if ts.minute == canonical_minute:
            canonical_values[ts] = val
        else:
            offset_records_excluded_count += 1
            off_grid_hours.add(ts.replace(minute=0))

    canonical_hours = {ts.replace(minute=0) for ts in canonical_values}
    offset_collision_count = len(canonical_hours & off_grid_hours)

    return NormalizedHourlySeries(
        values_by_hour=canonical_values,
        canonical_minute_utc=canonical_minute,
        raw_records_count=len(timestamped_values),
        raw_first_utc=raw_first_utc,
        raw_last_utc=raw_last_utc,
        duplicate_timestamp_count=duplicate_timestamp_count,
        duplicate_value_conflict_count=duplicate_value_conflict_count,
        offset_collision_count=offset_collision_count,
        offset_records_excluded_count=offset_records_excluded_count,
    )
