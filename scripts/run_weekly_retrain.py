"""Weekly retrain runner with metric gate against incumbent candidate MAE."""

from __future__ import annotations

import json
from pathlib import Path

from haryana_aqi.automation import should_promote_model
from haryana_aqi.config import load_config, load_stations_config
from haryana_aqi.features.report import generate_phase3_artifacts
from haryana_aqi.models.report import generate_phase4_artifacts


def main() -> None:
    """Rebuild features, train candidate model, and promote only if MAE does not regress."""
    app_cfg = load_config()
    stations_cfg = load_stations_config()
    registry_path = Path("reports/phase_6/experiment_registry.json")
    incumbent_mae: float | None = None
    if registry_path.exists():
        reg = json.loads(registry_path.read_text(encoding="utf-8"))
        incumbent_mae = (
            reg.get("runs", {}).get("exp_a_core_research", {}).get("metrics", {}).get("holdout_mae")
        )

    feature_pq = Path("data/features/pm25_features.parquet")
    generate_phase3_artifacts(
        db_path=app_cfg.paths.duckdb_path,
        stations_cfg=stations_cfg,
        output_parquet_path=feature_pq,
        reports_dir=Path("reports/phase_3"),
    )
    cand_dir = Path("data/models/candidate")
    summary, _, _ = generate_phase4_artifacts(
        feature_parquet_path=feature_pq,
        model_output_dir=cand_dir,
        reports_dir=Path("reports/phase_4_candidate"),
    )
    cand_mae = float(summary["holdout"]["models"]["exp_a_core_research"]["overall"]["mae"])
    promote = should_promote_model(candidate_mae=cand_mae, incumbent_mae=incumbent_mae)
    print(f"Candidate MAE={cand_mae:.4f} | Incumbent MAE={incumbent_mae} | Promote={promote}")
    if promote:
        prod_dir = Path("data/models/phase_4")
        prod_dir.mkdir(parents=True, exist_ok=True)
        for p in cand_dir.glob("*"):
            (prod_dir / p.name).write_bytes(p.read_bytes())
        print(f"Promoted candidate boosters to {prod_dir}")


if __name__ == "__main__":
    main()
