"""Reproducible Phase 5 evaluation runner script."""

from __future__ import annotations

from pathlib import Path

from haryana_aqi.config import load_config
from haryana_aqi.evaluation.report import generate_phase5_artifacts


def main() -> None:
    """Run Phase 5 evaluation, AQI accuracy, ablations, and SVG plots."""
    app_cfg = load_config()
    summary, md_path, json_path, charts = generate_phase5_artifacts(
        feature_parquet_path=Path("data/features/pm25_features.parquet"),
        phase4_summary_path=Path("reports/phase_4/evaluation_summary.json"),
        model_dir=Path("data/models/phase_4"),
        breakpoints=app_cfg.cpcb_pm25_breakpoints,
    )
    aqi_a = summary["aqi_overall"]["exp_a_core_research"]
    print(f"Phase 5 evaluation complete | Report: {md_path}")
    print(
        f"  Exp A CPCB AQI Exact Acc: {aqi_a['exact_accuracy']:.3f} | "
        f"+/-1 Acc: {aqi_a['within_one_accuracy']:.3f} | "
        f"Severe Recall: {aqi_a['severe_recall']}"
    )
    print(f"  JSON: {json_path} | Plots: {len(charts)}")


if __name__ == "__main__":
    main()
