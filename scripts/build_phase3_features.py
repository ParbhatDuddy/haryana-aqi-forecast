"""Reproducible Phase 3 feature-engineering runner script."""

from __future__ import annotations

from pathlib import Path

from haryana_aqi.config import load_config, load_stations_config
from haryana_aqi.features import generate_phase3_artifacts


def main() -> None:
    """Build Phase 3 feature Parquet, summary JSON, feature report, and leakage audit."""
    app_cfg = load_config()
    stations_cfg = load_stations_config()
    summary, report_path, json_path, audit_path = generate_phase3_artifacts(
        db_path=app_cfg.paths.duckdb_path,
        stations_cfg=stations_cfg,
        output_parquet_path=Path("data/features/pm25_features.parquet"),
        reports_dir=Path("reports/phase_3"),
        leakage_audit_path=Path("docs/leakage_audit.md"),
    )
    print(f"Built Phase 3 features: {summary.output_parquet_path} ({summary.total_rows:,} rows)")
    print(f"Feature report: {report_path}")
    print(f"Feature summary JSON: {json_path}")
    print(f"Leakage audit: {audit_path}")


if __name__ == "__main__":
    main()
