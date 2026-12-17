"""Daily 72h forecast & scorecard runner script for GitHub Actions and local use."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

from haryana_aqi.automation import generate_daily_forecast_artifacts
from haryana_aqi.config import load_config, load_stations_config


def main() -> None:
    """Generate 72h forecast JSON, scorecard JSON, and fire hotspots JSON."""
    parser = argparse.ArgumentParser(description="Generate daily 72h AQI forecast JSON.")
    parser.add_argument("--output-dir", type=Path, default=Path("data/published"))
    parser.add_argument("--previous-forecast", type=Path, default=None)
    parser.add_argument("--max-staleness-hours", type=float, default=24.0)
    parser.add_argument("--max-size-mb", type=float, default=5.0)
    parser.add_argument("--allow-stale", action="store_true")
    args = parser.parse_args()

    app_cfg = load_config()
    stations_cfg = load_stations_config()
    ref_utc = None if args.allow_stale else datetime.now(UTC)

    payload, paths = generate_daily_forecast_artifacts(
        db_path=app_cfg.paths.duckdb_path,
        stations_cfg=stations_cfg,
        breakpoints=app_cfg.cpcb_pm25_breakpoints,
        model_dir=Path("data/models/phase_4"),
        output_dir=args.output_dir,
        previous_forecast_path=args.previous_forecast,
        max_staleness_hours=args.max_staleness_hours,
        max_payload_bytes=int(args.max_size_mb * 1024 * 1024),
        reference_utc=ref_utc,
    )
    stale = payload["staleness_check"]
    print(
        f"Issued: {payload['issued_at_utc']} | Stations: {len(payload['stations'])} | "
        f"Fresh: {stale['is_fresh']} (age={stale['age_hours']}h)"
    )
    for p in paths:
        print(f"  wrote {p} ({p.stat().st_size:,} bytes)")
    if not args.allow_stale and not stale["is_fresh"]:
        raise SystemExit(
            f"Data staleness check failed: age={stale['age_hours']}h > "
            f"limit={stale['max_staleness_hours']}h"
        )


if __name__ == "__main__":
    main()
