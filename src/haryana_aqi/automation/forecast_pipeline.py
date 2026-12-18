"""Daily 72-hour forecast, yesterday scorecard, staleness, and size-guard pipeline."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import lightgbm as lgb  # type: ignore[import-untyped]
import numpy as np

from haryana_aqi.config import CpcbBreakpoint, StationsConfig
from haryana_aqi.evaluation.aqi import pm25_to_cpcb_category
from haryana_aqi.models.metrics import enforce_non_crossing
from haryana_aqi.models.trainer import EXPERIMENT_CONFIGS, SEASON_TO_INT

_lgb: Any = lgb
_IST = ZoneInfo("Asia/Kolkata")


def _cpcb_color(value: float, breakpoints: Sequence[CpcbBreakpoint]) -> str:
    clamped = max(0.0, float(value))
    for bp in breakpoints:
        if bp.pm25_max is None or clamped <= bp.pm25_max:
            return bp.color
    return breakpoints[-1].color


def _ist_season(dt_ist: datetime) -> str:
    m = dt_ist.month
    if m in (12, 1, 2):
        return "Winter (DJF)"
    if m in (3, 4, 5):
        return "Summer (MAM)"
    if m in (6, 7, 8, 9):
        return "Monsoon (JJAS)"
    return "Post-Monsoon (ON)"


def check_data_staleness(
    *,
    latest_obs_utc: datetime | None,
    reference_utc: datetime,
    max_staleness_hours: float = 24.0,
) -> tuple[bool, float | None]:
    """Return (is_fresh, age_hours) checking if latest usable obs is within threshold."""
    if latest_obs_utc is None:
        return False, None
    age_h = (reference_utc - latest_obs_utc).total_seconds() / 3600.0
    return age_h <= max_staleness_hours, round(age_h, 2)


def check_payload_size(paths: Sequence[Path], *, max_bytes: int = 5 * 1024 * 1024) -> int:
    """Return total byte size of `paths`; raise ValueError if exceeding `max_bytes`."""
    total = sum(p.stat().st_size for p in paths if p.exists())
    if total > max_bytes:
        raise ValueError(
            f"Published payload size {total:,} bytes exceeds limit {max_bytes:,} bytes"
        )
    return total


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    """Return (distance_km, bearing_deg from (lat1,lon1) toward (lat2,lon2))."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    dist = r * 2.0 * math.asin(min(1.0, math.sqrt(a)))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    bearing = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return dist, bearing


def _build_latest_station_context(
    *,
    con: duckdb.DuckDBPyConnection,
    stations_cfg: StationsConfig,
    issue_ts: datetime,
) -> dict[int, dict[str, Any]]:
    """Compute point-in-time Exp A issue features at `issue_ts` for all core_target stations."""
    target_stations = [s for s in stations_cfg.stations if s.role == "core_target"]
    ctx: dict[int, dict[str, Any]] = {}

    # Preload 168h canonical observations <= issue_ts
    start_168 = issue_ts - timedelta(hours=168)
    obs_rows = con.execute(
        """
        SELECT location_id, canonical_timestamp_utc, pm25_clean, is_usable
        FROM openaq_canonical_observations
        WHERE canonical_timestamp_utc >= ?
          AND canonical_timestamp_utc <= ?
        """,
        [start_168, issue_ts],
    ).fetchall()

    obs_map: dict[tuple[int, datetime], float] = {}
    by_loc_vals: dict[int, list[tuple[datetime, float]]] = {}
    by_ts_other: dict[datetime, list[tuple[int, float]]] = {}
    for loc, ts, val, usable in obs_rows:
        if usable and val is not None:
            fv = float(val)
            il = int(loc)
            obs_map[(il, ts)] = fv
            by_loc_vals.setdefault(il, []).append((ts, fv))
            by_ts_other.setdefault(ts, []).append((il, fv))

    # Preload N20 bounds & 72h detections <= issue_ts
    b_row = con.execute(
        "SELECT MIN(acq_datetime_utc), MAX(acq_datetime_utc) "
        "FROM firms_fire_detections WHERE satellite = 'N20'"
    ).fetchone()
    min_acq = b_row[0] if b_row else None
    max_acq = b_row[1] if b_row else None
    n20_active = False
    if min_acq is not None and max_acq is not None:
        shifted = max_acq - timedelta(minutes=30, microseconds=1)
        max_avail = shifted.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=90)
        n20_active = (issue_ts - timedelta(hours=72)) >= min_acq and issue_ts <= max_avail

    fire_rows = (
        con.execute(
            """
            SELECT acq_datetime_utc, canonical_lat, canonical_lon, frp
            FROM firms_fire_detections
            WHERE satellite = 'N20'
              AND acq_datetime_utc > ?
              AND acq_datetime_utc <= ?
            """,
            [issue_ts - timedelta(hours=72), issue_ts],
        ).fetchall()
        if n20_active
        else []
    )

    # Latest wind direction for upwind sector
    w_rows = con.execute(
        """
        SELECT location_id, wind_direction_10m_deg
        FROM open_meteo_archive_weather
        WHERE timestamp_utc = ?
        """,
        [issue_ts - timedelta(minutes=30)],
    ).fetchall()
    wdir_map = {int(r[0]): (float(r[1]) if r[1] is not None else None) for r in w_rows}

    for st in target_stations:
        lid = st.location_id
        lag_hours = (0, 1, 2, 3, 6, 12, 24, 48, 168)
        lags = {
            f"pm25_lag_{h}h": obs_map.get((lid, issue_ts - timedelta(hours=h))) for h in lag_hours
        }
        vals_24 = [
            v
            for ts, v in by_loc_vals.get(lid, [])
            if ts >= issue_ts - timedelta(hours=23) and ts <= issue_ts
        ]
        vals_168 = [v for _, v in by_loc_vals.get(lid, [])]
        recent_6h = sorted(
            ((ts, v) for ts, v in by_loc_vals.get(lid, []) if ts >= issue_ts - timedelta(hours=6)),
            key=lambda x: x[0],
        )
        display_cur_pm25 = recent_6h[-1][1] if recent_6h else None
        roll = {
            "pm25_roll_mean_24h": float(np.mean(vals_24)) if vals_24 else None,
            "pm25_roll_std_24h": float(np.std(vals_24, ddof=1)) if len(vals_24) >= 2 else None,
            "pm25_roll_max_24h": float(np.max(vals_24)) if vals_24 else None,
            "pm25_roll_mean_168h": float(np.mean(vals_168)) if vals_168 else None,
            "pm25_usable_frac_24h": len(vals_24) / 24.0,
        }
        nbr_0 = [v for ol, v in by_ts_other.get(issue_ts, []) if ol != lid]
        nbr_24 = [v for ol, v in by_ts_other.get(issue_ts - timedelta(hours=24), []) if ol != lid]
        spatial = {
            "neighbor_mean_pm25_0h": float(np.mean(nbr_0)) if nbr_0 else None,
            "neighbor_usable_count_0h": float(len(nbr_0)),
            "neighbor_mean_pm25_24h": float(np.mean(nbr_24)) if nbr_24 else None,
            "supporting_8118_pm25_0h": obs_map.get((8118, issue_ts)),
        }

        if not n20_active:
            fire: dict[str, float | None] = {
                "firms_n20_active": 0.0,
                "fire_count_150km_24h": None,
                "fire_frp_150km_24h": None,
                "fire_count_300km_24h": None,
                "fire_frp_300km_24h": None,
                "fire_count_300km_72h": None,
                "fire_frp_300km_72h": None,
                "upwind_fire_count_300km_24h": None,
                "upwind_fire_frp_300km_24h": None,
                "upwind_fire_count_300km_72h": None,
                "upwind_fire_frp_300km_72h": None,
            }
        else:
            c150_24 = c300_24 = c300_72 = uc24 = uc72 = 0
            f150_24 = f300_24 = f300_72 = uf24 = uf72 = 0.0
            wdir = wdir_map.get(lid)
            cut24 = issue_ts - timedelta(hours=24)
            for acq, flat, flon, frp in fire_rows:
                dist, brg = _haversine_km(st.latitude, st.longitude, float(flat), float(flon))
                if dist > 300.0:
                    continue
                fv = float(frp or 0.0)
                c300_72 += 1
                f300_72 += fv
                is_24 = acq > cut24
                if is_24:
                    c300_24 += 1
                    f300_24 += fv
                    if dist <= 150.0:
                        c150_24 += 1
                        f150_24 += fv
                if wdir is not None and abs(((brg - wdir + 540.0) % 360.0) - 180.0) <= 45.0:
                    uc72 += 1
                    uf72 += fv
                    if is_24:
                        uc24 += 1
                        uf24 += fv
            fire = {
                "firms_n20_active": 1.0,
                "fire_count_150km_24h": float(c150_24),
                "fire_frp_150km_24h": round(f150_24, 4),
                "fire_count_300km_24h": float(c300_24),
                "fire_frp_300km_24h": round(f300_24, 4),
                "fire_count_300km_72h": float(c300_72),
                "fire_frp_300km_72h": round(f300_72, 4),
                "upwind_fire_count_300km_24h": float(uc24) if wdir is not None else None,
                "upwind_fire_frp_300km_24h": round(uf24, 4) if wdir is not None else None,
                "upwind_fire_count_300km_72h": float(uc72) if wdir is not None else None,
                "upwind_fire_frp_300km_72h": round(uf72, 4) if wdir is not None else None,
            }

        ctx[lid] = {**lags, **roll, **spatial, **fire, "_display_current_pm25": display_cur_pm25}
    return ctx


def build_yesterday_scorecard(
    *,
    previous_forecast_path: Path | None,
    con: duckdb.DuckDBPyConnection,
) -> dict[str, Any]:
    """Compare previous forecast JSON against realized usable observations."""
    if previous_forecast_path is None or not previous_forecast_path.exists():
        return {"available": False, "n_matched": 0, "stations": {}}

    prev = json.loads(previous_forecast_path.read_text(encoding="utf-8"))
    pairs: list[tuple[int, str, float, float, float]] = []
    for st in prev.get("stations", []):
        lid = int(st["location_id"])
        for pt in st.get("forecast_72h", []):
            pairs.append(
                (
                    lid,
                    str(pt["target_time_utc"]),
                    float(pt["q10"]),
                    float(pt["q50"]),
                    float(pt["q90"]),
                )
            )
    if not pairs:
        return {"available": False, "n_matched": 0, "stations": {}}

    min_t = min(p[1] for p in pairs)
    max_t = max(p[1] for p in pairs)
    obs_rows = con.execute(
        """
        SELECT
            location_id,
            STRFTIME(TIMEZONE('UTC', canonical_timestamp_utc), '%Y-%m-%dT%H:%M:%SZ'),
            pm25_clean
        FROM openaq_canonical_observations
        WHERE is_usable = TRUE AND pm25_clean IS NOT NULL
          AND canonical_timestamp_utc >= CAST(? AS TIMESTAMPTZ)
          AND canonical_timestamp_utc <= CAST(? AS TIMESTAMPTZ)
        """,
        [min_t, max_t],
    ).fetchall()
    obs_map = {(int(r[0]), str(r[1])): float(r[2]) for r in obs_rows}

    matched_rows: list[dict[str, Any]] = []
    by_st: dict[str, list[tuple[float, float, float, float]]] = {}
    for lid, ts_str, q10, q50, q90 in pairs:
        actual = obs_map.get((lid, ts_str))
        if actual is None:
            continue
        by_st.setdefault(str(lid), []).append((actual, q10, q50, q90))
        matched_rows.append(
            {
                "location_id": lid,
                "target_time_utc": ts_str,
                "actual_pm25": round(actual, 2),
                "q10": q10,
                "q50": q50,
                "q90": q90,
            }
        )

    if not matched_rows:
        return {"available": False, "n_matched": 0, "stations": {}}

    all_y = np.array([r["actual_pm25"] for r in matched_rows], dtype=np.float64)
    all_q10 = np.array([r["q10"] for r in matched_rows], dtype=np.float64)
    all_q50 = np.array([r["q50"] for r in matched_rows], dtype=np.float64)
    all_q90 = np.array([r["q90"] for r in matched_rows], dtype=np.float64)
    st_summary: dict[str, Any] = {}
    for lid_str, vals in by_st.items():
        y_s = np.array([v[0] for v in vals], dtype=np.float64)
        p10_s = np.array([v[1] for v in vals], dtype=np.float64)
        p50_s = np.array([v[2] for v in vals], dtype=np.float64)
        p90_s = np.array([v[3] for v in vals], dtype=np.float64)
        st_summary[lid_str] = {
            "n_matched": len(vals),
            "mae": round(float(np.mean(np.abs(y_s - p50_s))), 2),
            "coverage_80": round(float(np.mean((y_s >= p10_s) & (y_s <= p90_s))), 3),
        }

    return {
        "available": True,
        "previous_issued_at_utc": prev.get("issued_at_utc"),
        "n_matched": len(matched_rows),
        "overall_mae": round(float(np.mean(np.abs(all_y - all_q50))), 2),
        "overall_coverage_80": round(float(np.mean((all_y >= all_q10) & (all_y <= all_q90))), 3),
        "stations": st_summary,
        "series": matched_rows[:504],
    }


def generate_daily_forecast_artifacts(
    *,
    db_path: Path,
    stations_cfg: StationsConfig,
    breakpoints: Sequence[CpcbBreakpoint],
    model_dir: Path,
    output_dir: Path,
    model_prefix: str = "exp_a_core_research",
    previous_forecast_path: Path | None = None,
    max_staleness_hours: float = 24.0,
    max_payload_bytes: int = 5 * 1024 * 1024,
    reference_utc: datetime | None = None,
) -> tuple[dict[str, Any], list[Path]]:
    """Generate 72h forecast JSON, scorecard JSON, and recent fire hotspots JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    features = EXPERIMENT_CONFIGS[model_prefix].features
    boosters = {
        q: _lgb.Booster(model_file=str(model_dir / f"{model_prefix}_{q}.txt"))
        for q in ("q10", "q50", "q90")
    }

    con = duckdb.connect(str(db_path), read_only=True)
    con.execute("SET TimeZone = 'UTC'")
    try:
        target_stations = [s for s in stations_cfg.stations if s.role == "core_target"]
        target_ids = [s.location_id for s in target_stations]
        placeholders = ", ".join(["?"] * len(target_ids))
        latest_row = con.execute(
            f"""
            SELECT MAX(canonical_timestamp_utc)
            FROM openaq_canonical_observations
            WHERE is_usable = TRUE
              AND pm25_clean IS NOT NULL
              AND location_id IN ({placeholders})
            """,
            target_ids,
        ).fetchone()
        latest_obs_utc: datetime | None = latest_row[0] if latest_row else None
        if latest_obs_utc is None:
            raise ValueError("No usable OpenAQ observations found in DuckDB")

        ref_utc = reference_utc or latest_obs_utc
        is_fresh, age_hours = check_data_staleness(
            latest_obs_utc=latest_obs_utc,
            reference_utc=ref_utc,
            max_staleness_hours=max_staleness_hours,
        )

        ctx_by_station = _build_latest_station_context(
            con=con, stations_cfg=stations_cfg, issue_ts=latest_obs_utc
        )

        station_entries: list[dict[str, Any]] = []
        for st in target_stations:
            st_ctx = ctx_by_station[st.location_id]
            mat = np.empty((72, len(features)), dtype=np.float64)
            target_times: list[datetime] = []
            for h_idx, h in enumerate(range(1, 73)):
                tgt = latest_obs_utc + timedelta(hours=h)
                target_times.append(tgt)
                dt_ist = tgt.astimezone(_IST)
                cal = {
                    "location_id": float(st.location_id),
                    "horizon_hours": float(h),
                    "target_hour_sin": math.sin(2.0 * math.pi * dt_ist.hour / 24.0),
                    "target_hour_cos": math.cos(2.0 * math.pi * dt_ist.hour / 24.0),
                    "target_dow_ist": float(dt_ist.isoweekday()),
                    "target_is_weekend": 1.0 if dt_ist.isoweekday() in (6, 7) else 0.0,
                    "target_month_ist": float(dt_ist.month),
                    "target_season_ist": float(SEASON_TO_INT[_ist_season(dt_ist)]),
                }
                for j, fname in enumerate(features):
                    val = cal.get(fname, st_ctx.get(fname))
                    mat[h_idx, j] = np.nan if val is None else float(val)

            raw10 = np.asarray(boosters["q10"].predict(mat), dtype=np.float64)
            raw50 = np.asarray(boosters["q50"].predict(mat), dtype=np.float64)
            raw90 = np.asarray(boosters["q90"].predict(mat), dtype=np.float64)
            q10_s, q50_s, q90_s, _ = enforce_non_crossing(
                np.maximum(0.0, raw10),
                np.maximum(0.0, raw50),
                np.maximum(0.0, raw90),
            )

            cur_pm25 = st_ctx.get("_display_current_pm25")
            fc_list: list[dict[str, Any]] = []
            for h_idx, tgt in enumerate(target_times):
                v10 = round(float(q10_s[h_idx]), 2)
                v50 = round(float(q50_s[h_idx]), 2)
                v90 = round(float(q90_s[h_idx]), 2)
                fc_list.append(
                    {
                        "horizon_hours": h_idx + 1,
                        "target_time_utc": tgt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "target_time_ist": tgt.astimezone(_IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"),
                        "q10": v10,
                        "q50": v50,
                        "q90": v90,
                        "aqi_category": pm25_to_cpcb_category(v50, breakpoints),
                        "aqi_color": _cpcb_color(v50, breakpoints),
                    }
                )

            station_entries.append(
                {
                    "location_id": st.location_id,
                    "name": st.name,
                    "city": st.city,
                    "state": st.state,
                    "latitude": st.latitude,
                    "longitude": st.longitude,
                    "current_pm25_ug_m3": round(float(cur_pm25), 2)
                    if cur_pm25 is not None
                    else None,
                    "current_aqi_category": (
                        pm25_to_cpcb_category(float(cur_pm25), breakpoints)
                        if cur_pm25 is not None
                        else None
                    ),
                    "current_aqi_color": (
                        _cpcb_color(float(cur_pm25), breakpoints) if cur_pm25 is not None else None
                    ),
                    "forecast_72h": fc_list,
                }
            )

        scorecard = build_yesterday_scorecard(
            previous_forecast_path=previous_forecast_path, con=con
        )
        hotspot_rows = con.execute(
            """
            SELECT canonical_lat, canonical_lon, frp,
                   STRFTIME(TIMEZONE('UTC', acq_datetime_utc), '%Y-%m-%dT%H:%M:%SZ')
            FROM firms_fire_detections
            WHERE satellite = 'N20'
              AND acq_datetime_utc > ?
              AND acq_datetime_utc <= ?
            ORDER BY frp DESC
            LIMIT 500
            """,
            [latest_obs_utc - timedelta(hours=72), latest_obs_utc],
        ).fetchall()
    finally:
        con.close()

    forecast_payload: dict[str, Any] = {
        "disclaimer": (
            "Informational portfolio forecast only — NOT an official AQI source or health advisory."
        ),
        "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "issued_at_utc": latest_obs_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "issued_at_ist": latest_obs_utc.astimezone(_IST).strftime("%Y-%m-%dT%H:%M:%S+05:30"),
        "model_candidate": model_prefix,
        "staleness_check": {
            "is_fresh": is_fresh,
            "age_hours": age_hours,
            "max_staleness_hours": max_staleness_hours,
        },
        "stations": station_entries,
    }
    hotspots_payload = {
        "issued_at_utc": latest_obs_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "satellite": "VIIRS_NOAA20",
        "lookback_hours": 72,
        "count": len(hotspot_rows),
        "hotspots": [
            {
                "lat": round(float(r[0]), 4),
                "lon": round(float(r[1]), 4),
                "frp": round(float(r[2]), 2),
                "acq_utc": str(r[3]),
            }
            for r in hotspot_rows
        ],
    }

    fc_path = output_dir / "forecast_latest.json"
    sc_path = output_dir / "scorecard.json"
    hs_path = output_dir / "fire_hotspots.json"
    fc_path.write_text(json.dumps(forecast_payload, indent=2), encoding="utf-8")
    sc_path.write_text(json.dumps(scorecard, indent=2), encoding="utf-8")
    hs_path.write_text(json.dumps(hotspots_payload, indent=2), encoding="utf-8")

    check_payload_size([fc_path, sc_path, hs_path], max_bytes=max_payload_bytes)
    return forecast_payload, [fc_path, sc_path, hs_path]
