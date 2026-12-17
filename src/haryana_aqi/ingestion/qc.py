"""Station-aware quality control rules and contiguous `:30Z` grid materialization."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel

from haryana_aqi.config import QCConfig, StationSpec
from haryana_aqi.discovery.openaq_coverage import haversine_km
from haryana_aqi.ingestion.openaq_client import RawOpenAQObservation
from haryana_aqi.timestamps import align_observation_to_weather_hour_utc, ensure_utc

QC_PRECEDENCE: tuple[str, ...] = (
    "MISSING_HOUR",
    "NULL_MEASUREMENT",
    "DUPLICATE_CONFLICT",
    "INVALID_VALUE",
    "EXTREME_UNRESOLVED",
    "STUCK_CONFIRMED",
    "STUCK_SUSPECT",
    "VALID",
)
_PRECEDENCE_RANK: dict[str, int] = {flag: idx for idx, flag in enumerate(QC_PRECEDENCE)}


class CanonicalOpenAQObservation(BaseModel):
    """Canonical hourly PM2.5 row on the `:30Z` UTC grid with separated QC flags."""

    location_id: int
    sensor_id: int
    canonical_timestamp_utc: datetime
    weather_join_timestamp_utc: datetime
    units: str = "ug/m3"
    pm25_raw: float | None
    pm25_clean: float | None
    qc_flags: list[str]
    primary_qc_flag: str
    qc_detail: str = ""
    is_usable: bool
    ingested_at_utc: datetime


class AuxPollutantObservation(BaseModel):
    """Long-format co-located pollutant observation (never pivoted into PM2.5 table)."""

    location_id: int
    sensor_id: int
    parameter: str
    units: str
    canonical_timestamp_utc: datetime
    raw_value: float | None
    clean_value: float | None
    qc_flag: str
    is_usable: bool
    ingested_at_utc: datetime


def _align_start_to_minute(start_utc: datetime, target_minute: int) -> datetime:
    base = ensure_utc(start_utc).replace(second=0, microsecond=0)
    candidate = base.replace(minute=target_minute)
    if candidate < base:
        candidate += timedelta(hours=1)
    return candidate


def _in_failed_window(ts: datetime, failed_windows: Sequence[tuple[datetime, datetime]]) -> bool:
    return any(ensure_utc(w_start) <= ts < ensure_utc(w_end) for w_start, w_end in failed_windows)


def _is_isolated_spike(
    ts: datetime,
    val: float,
    raw_map: dict[datetime, float | None],
    *,
    review_ceiling: float,
    qc_cfg: QCConfig,
) -> bool:
    """Detect isolated single/two-hour discontinuity spikes surrounded by low readings."""
    pre_vals = [
        raw_map.get(ts - timedelta(hours=1)),
        raw_map.get(ts - timedelta(hours=2)),
    ]
    post_vals = [
        raw_map.get(ts + timedelta(hours=1)),
        raw_map.get(ts + timedelta(hours=2)),
    ]

    def _low_jump(v: float | None) -> bool:
        if v is None or not math.isfinite(v) or v > qc_cfg.isolated_neighbor_max_ug_m3:
            return False
        return (val / max(v, 1.0)) >= qc_cfg.isolated_jump_ratio

    has_low_pre = any(_low_jump(v) for v in pre_vals)
    has_low_post = any(_low_jump(v) for v in post_vals)
    if has_low_pre and has_low_post:
        return True

    # Handle 2-hour adjacent fault where +1h is also > review_ceiling and +2h collapses low.
    next1 = raw_map.get(ts + timedelta(hours=1))
    next2 = raw_map.get(ts + timedelta(hours=2))
    prev1 = raw_map.get(ts - timedelta(hours=1))
    if has_low_pre and next1 is not None and next1 > review_ceiling and _low_jump(next2):
        return True
    return bool(
        has_low_post
        and prev1 is not None
        and prev1 > review_ceiling
        and _low_jump(raw_map.get(ts - timedelta(hours=2)))
    )


def _has_aux_divergence(
    run_timestamps: Sequence[datetime],
    aux_series: Mapping[str, Mapping[datetime, float | None]] | None,
    qc_cfg: QCConfig,
) -> bool:
    if not aux_series:
        return False
    checks = (("pm10", qc_cfg.stuck_pm10_min_std), ("no2", qc_cfg.stuck_no2_min_std))
    for param, min_std in checks:
        param_map = aux_series.get(param)
        if not param_map:
            continue
        vals = [
            v for ts in run_timestamps if (v := param_map.get(ts)) is not None and math.isfinite(v)
        ]
        if len(vals) >= qc_cfg.stuck_min_aux_obs and statistics.pstdev(vals) >= min_std:
            return True
    return False


def _has_neighbor_divergence(
    station: StationSpec,
    run_timestamps: Sequence[datetime],
    neighbor_series: Mapping[int, tuple[StationSpec, Mapping[datetime, float | None]]] | None,
    qc_cfg: QCConfig,
) -> bool:
    if not neighbor_series:
        return False
    for n_id, (n_spec, n_map) in neighbor_series.items():
        if n_id == station.location_id:
            continue
        dist = haversine_km(station.latitude, station.longitude, n_spec.latitude, n_spec.longitude)
        if dist > qc_cfg.stuck_neighbor_radius_km:
            continue
        vals = [v for ts in run_timestamps if (v := n_map.get(ts)) is not None and math.isfinite(v)]
        if len(vals) < qc_cfg.stuck_min_neighbor_obs:
            continue
        val_std = statistics.pstdev(vals)
        val_rng = max(vals) - min(vals)
        if (
            val_std >= qc_cfg.stuck_neighbor_pm25_min_std
            or val_rng >= qc_cfg.stuck_neighbor_pm25_min_range
        ):
            return True
    return False


def _select_primary_flag(flags: Sequence[str]) -> str:
    return min(flags, key=lambda f: _PRECEDENCE_RANK.get(f, len(QC_PRECEDENCE)))


def build_canonical_pm25_observations(
    *,
    station: StationSpec,
    raw_observations: Sequence[RawOpenAQObservation],
    qc_cfg: QCConfig,
    window_start_utc: datetime,
    window_end_utc: datetime,
    failed_chunk_windows: Sequence[tuple[datetime, datetime]] = (),
    aux_series: Mapping[str, Mapping[datetime, float | None]] | None = None,
    neighbor_series: Mapping[int, tuple[StationSpec, Mapping[datetime, float | None]]]
    | None = None,
    canonical_minute_utc: int = 30,
    ingested_at_utc: datetime | None = None,
) -> list[CanonicalOpenAQObservation]:
    """Materialize contiguous `:30Z` grid for one primary PM2.5 sensor with station-aware QC."""
    ingested_ts = ensure_utc(ingested_at_utc or datetime.now(UTC))
    win_start = ensure_utc(window_start_utc)
    win_end = ensure_utc(window_end_utc)

    canonical_raw = [
        obs
        for obs in raw_observations
        if obs.location_id == station.location_id
        and obs.sensor_id == station.primary_pm25_sensor_id
        and obs.raw_period_end_utc.minute == canonical_minute_utc
    ]
    if not canonical_raw:
        return []

    grouped: dict[datetime, list[RawOpenAQObservation]] = {}
    for obs in canonical_raw:
        ts = ensure_utc(obs.raw_period_end_utc).replace(second=0, microsecond=0)
        grouped.setdefault(ts, []).append(obs)

    first_obs_ts = min(grouped)
    grid_start = _align_start_to_minute(max(win_start, first_obs_ts), canonical_minute_utc)
    if grid_start >= win_end:
        return []

    # Step 1: Resolve raw values, absent hours, nulls, and duplicate conflicts on the grid.
    grid_hours: list[datetime] = []
    cursor = grid_start
    while cursor < win_end:
        if cursor in grouped or not _in_failed_window(cursor, failed_chunk_windows):
            grid_hours.append(cursor)
        cursor += timedelta(hours=1)

    resolved_raw: dict[datetime, float | None] = {}
    base_flags: dict[datetime, list[str]] = {}
    base_details: dict[datetime, str] = {}

    for ts in grid_hours:
        recs = grouped.get(ts)
        if not recs:
            resolved_raw[ts] = None
            base_flags[ts] = ["MISSING_HOUR"]
            base_details[ts] = "Absent from canonical :30Z OpenAQ response"
            continue

        raw_vals = [r.raw_value for r in recs]
        finite_vals = [v for v in raw_vals if v is not None and math.isfinite(v)]
        has_null = any(v is None or not math.isfinite(v) for v in raw_vals)

        if len(recs) > 1:
            if not finite_vals:
                resolved_raw[ts] = None
                base_flags[ts] = ["NULL_MEASUREMENT"]
                base_details[ts] = "Duplicate null measurements"
                continue
            first_v = finite_vals[0]
            values_differ = any(
                not math.isclose(v, first_v, rel_tol=0.0, abs_tol=1e-6) for v in finite_vals[1:]
            )
            if values_differ or has_null:
                resolved_raw[ts] = None
                base_flags[ts] = ["DUPLICATE_CONFLICT"]
                base_details[ts] = f"Conflicting duplicate raw values: {raw_vals}"
                continue
            resolved_raw[ts] = first_v
            base_flags[ts] = []
            base_details[ts] = ""
        else:
            val = raw_vals[0]
            if val is None or not math.isfinite(val):
                resolved_raw[ts] = None
                base_flags[ts] = ["NULL_MEASUREMENT"]
                base_details[ts] = "OpenAQ returned null/NaN value"
            else:
                resolved_raw[ts] = val
                base_flags[ts] = []
                base_details[ts] = ""

    # Step 2: Range & spike continuity classification.
    for ts in grid_hours:
        if base_flags[ts]:
            continue
        val = resolved_raw[ts]
        assert val is not None
        if val < qc_cfg.negative_floor_ug_m3:
            base_flags[ts].append("INVALID_VALUE")
            base_details[ts] = f"NEGATIVE_SENTINEL ({val} < {qc_cfg.negative_floor_ug_m3})"
        elif val > station.qc.hard_fault_ceiling:
            base_flags[ts].append("INVALID_VALUE")
            base_details[ts] = (
                f"CONFIRMED_EXTREME_FAULT_CEILING ({val} > {station.qc.hard_fault_ceiling})"
            )
        elif val > station.qc.review_ceiling:
            if _is_isolated_spike(
                ts,
                val,
                resolved_raw,
                review_ceiling=station.qc.review_ceiling,
                qc_cfg=qc_cfg,
            ):
                base_flags[ts].append("INVALID_VALUE")
                base_details[ts] = f"CONFIRMED_EXTREME_FAULT_ISOLATED ({val})"
            else:
                base_flags[ts].append("EXTREME_UNRESOLVED")
                base_details[ts] = (
                    f"Exceeds provisional review_ceiling={station.qc.review_ceiling} "
                    "without isolated collapse"
                )

    # Step 3: Station-aware stuck-sensor detection with strict corroboration.
    idx = 0
    while idx < len(grid_hours):
        ts0 = grid_hours[idx]
        v0 = resolved_raw[ts0]
        if (
            v0 is None
            or not math.isfinite(v0)
            or v0 < qc_cfg.negative_floor_ug_m3
            or v0 > station.qc.review_ceiling
            or "DUPLICATE_CONFLICT" in base_flags[ts0]
        ):
            idx += 1
            continue

        run_indices = [idx]
        j = idx + 1
        while j < len(grid_hours):
            ts_j = grid_hours[j]
            v_j = resolved_raw[ts_j]
            if (
                int((ts_j - grid_hours[j - 1]).total_seconds()) == 3600
                and v_j is not None
                and math.isfinite(v_j)
                and math.isclose(v_j, v0, rel_tol=0.0, abs_tol=1e-6)
                and not base_flags[ts_j]
            ):
                run_indices.append(j)
                j += 1
            else:
                break

        run_len = len(run_indices)
        if run_len >= station.qc.suspect_run_hours:
            run_ts = [grid_hours[k] for k in run_indices]
            is_confirmed = (
                run_len >= station.qc.confirmed_run_hours
                and _has_aux_divergence(run_ts, aux_series, qc_cfg)
                and _has_neighbor_divergence(station, run_ts, neighbor_series, qc_cfg)
            )
            stuck_flag = "STUCK_CONFIRMED" if is_confirmed else "STUCK_SUSPECT"
            stuck_note = (
                f"Confirmed {run_len}h flatline ({v0}) with aux+neighbor divergence"
                if is_confirmed
                else f"Suspect {run_len}h flatline ({v0}); retained usable pending corroboration"
            )
            for k in run_indices:
                ts_k = grid_hours[k]
                base_flags[ts_k].append(stuck_flag)
                base_details[ts_k] = stuck_note
        idx = j

    # Step 4: Finalize qc_flags, primary_qc_flag, pm25_clean, and is_usable by strict precedence.
    output: list[CanonicalOpenAQObservation] = []
    for ts in grid_hours:
        flags = base_flags[ts] if base_flags[ts] else ["VALID"]
        primary = _select_primary_flag(flags)
        raw_val = resolved_raw[ts]

        if primary in {"MISSING_HOUR", "NULL_MEASUREMENT", "DUPLICATE_CONFLICT", "INVALID_VALUE"}:
            clean_val: float | None = None
            usable = False
        elif primary == "EXTREME_UNRESOLVED":
            usable = station.qc.keep_unresolved_extreme
            clean_val = raw_val if usable else None
        elif primary == "STUCK_CONFIRMED":
            clean_val = None
            usable = False
        else:
            # VALID or STUCK_SUSPECT
            clean_val = raw_val
            usable = True

        output.append(
            CanonicalOpenAQObservation(
                location_id=station.location_id,
                sensor_id=station.primary_pm25_sensor_id,
                canonical_timestamp_utc=ts,
                weather_join_timestamp_utc=align_observation_to_weather_hour_utc(ts),
                units="ug/m3",
                pm25_raw=raw_val,
                pm25_clean=clean_val,
                qc_flags=flags,
                primary_qc_flag=primary,
                qc_detail=base_details[ts],
                is_usable=usable,
                ingested_at_utc=ingested_ts,
            )
        )

    return output
