"""Reproducible Phase 2 EDA runner script.

Core logic lives in `haryana_aqi.eda`; this script loads configuration, runs
DuckDB analysis against `data/aqi.duckdb`, and writes reports/figures under
`reports/phase_2/`.
"""

from __future__ import annotations

from pathlib import Path

from haryana_aqi.config import load_config, load_stations_config
from haryana_aqi.eda import generate_phase2_artifacts


def main() -> None:
    """Execute Phase 2 EDA and print output artifact paths."""
    app_cfg = load_config()
    stations_cfg = load_stations_config()
    db_path = app_cfg.paths.duckdb_path
    reports_dir = Path("reports/phase_2")
    summary, md_path, json_path, chart_paths = generate_phase2_artifacts(
        db_path=db_path,
        stations_cfg=stations_cfg,
        reports_dir=reports_dir,
    )
    print(f"Generated Phase 2 EDA report: {md_path}")
    print(f"Generated Phase 2 EDA summary JSON: {json_path}")
    print(f"Generated {len(chart_paths)} SVG figures in {reports_dir / 'figures'}")
    print(f"Stations analyzed: {len(summary.station_coverage)}")


if __name__ == "__main__":
    main()
