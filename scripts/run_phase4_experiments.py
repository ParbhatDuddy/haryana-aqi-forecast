"""Reproducible Phase 4 training and evaluation runner script."""

from __future__ import annotations

from pathlib import Path

from haryana_aqi.models.report import generate_phase4_artifacts


def main() -> None:
    """Execute Phase 4 baselines, LightGBM quantile models, and sensitivity experiments."""
    summary, md_path, json_path = generate_phase4_artifacts(
        feature_parquet_path=Path("data/features/pm25_features.parquet"),
        model_output_dir=Path("data/models/phase_4"),
        reports_dir=Path("reports/phase_4"),
    )
    ho = summary["holdout"]
    print(f"Phase 4 complete | Holdout eval rows: {ho['eval_rows']:,}")
    print(f"  Persistence MAE: {ho['baselines']['persistence']['overall']['mae']:.2f}")
    print(f"  Exp A MAE:       {ho['models']['exp_a_core_research']['overall']['mae']:.2f}")
    print(f"  Exp B MAE:       {ho['models']['exp_b_weather_proxy']['overall']['mae']:.2f}")
    print(f"Report: {md_path}")
    print(f"JSON:   {json_path}")


if __name__ == "__main__":
    main()
