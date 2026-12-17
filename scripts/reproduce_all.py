"""One-command end-to-end reproduction from local DuckDB cache through Phase 6 MLflow."""

from __future__ import annotations

import argparse
from pathlib import Path

from haryana_aqi.config import load_config, load_stations_config
from haryana_aqi.evaluation.report import generate_phase5_artifacts
from haryana_aqi.features.report import generate_phase3_artifacts
from haryana_aqi.models.report import generate_phase4_artifacts
from haryana_aqi.tracking import log_phase4_phase5_to_mlflow


def reproduce_pipeline(*, tracking_only: bool = False) -> None:
    """Reproduce Phase 3->6 from local cache, or log existing artifacts to MLflow."""
    app_cfg = load_config()
    stations_cfg = load_stations_config()
    feature_parquet = Path("data/features/pm25_features.parquet")
    model_dir = Path("data/models/phase_4")
    p4_reports = Path("reports/phase_4")
    p5_reports = Path("reports/phase_5")
    docs_eval = Path("docs/evaluation_results.md")

    if not tracking_only:
        generate_phase3_artifacts(
            db_path=app_cfg.paths.duckdb_path,
            stations_cfg=stations_cfg,
            output_parquet_path=feature_parquet,
            reports_dir=Path("reports/phase_3"),
            leakage_audit_path=Path("docs/leakage_audit.md"),
        )
        generate_phase4_artifacts(
            feature_parquet_path=feature_parquet,
            model_output_dir=model_dir,
            reports_dir=p4_reports,
        )
        generate_phase5_artifacts(
            feature_parquet_path=feature_parquet,
            phase4_summary_path=p4_reports / "evaluation_summary.json",
            model_dir=model_dir,
            breakpoints=app_cfg.cpcb_pm25_breakpoints,
            docs_report_path=docs_eval,
            docs_figures_dir=Path("docs/figures"),
            reports_dir=p5_reports,
        )

    registry = log_phase4_phase5_to_mlflow(
        mlruns_dir=Path("mlruns"),
        phase4_summary_path=p4_reports / "evaluation_summary.json",
        phase5_summary_path=p5_reports / "evaluation_summary.json",
        model_dir=model_dir,
        registry_json_path=Path("reports/phase_6/experiment_registry.json"),
        docs_eval_path=docs_eval,
    )
    print(f"MLflow runs logged: {list(registry['runs'].keys())}")
    print("Registry saved: reports/phase_6/experiment_registry.json")


def main() -> None:
    """CLI entrypoint for one-command reproduction."""
    parser = argparse.ArgumentParser(description="Reproduce Phase 3-6 from local cache.")
    parser.add_argument(
        "--tracking-only",
        action="store_true",
        help="Skip retraining and log existing Phase 4/5 artifacts to MLflow.",
    )
    args = parser.parse_args()
    reproduce_pipeline(tracking_only=bool(args.tracking_only))


if __name__ == "__main__":
    main()
