"""Offline unit tests for Phase 6 MLflow local file-store tracking."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import mlflow  # type: ignore[import-untyped]

from haryana_aqi.tracking import build_model_version, log_phase4_phase5_to_mlflow


def test_build_model_version_format() -> None:
    """Verify deterministic model version string format."""
    dt = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    v = build_model_version("exp_a_core_research", timestamp_utc=dt, git_sha="abc1234")
    assert v == "haryana-pm25-exp_a_core_research-v20261217-abc1234"


def test_log_phase4_phase5_to_mlflow_local_store(tmp_path: Path) -> None:
    """Verify MLflow file store logging, artifact capture, and registry JSON."""
    model_dir = tmp_path / "models"
    model_dir.mkdir()
    for exp in ("exp_a_core_research", "exp_b_weather_proxy"):
        for q in ("q10", "q50", "q90"):
            (model_dir / f"{exp}_{q}.txt").write_text("dummy_booster", encoding="utf-8")
    (model_dir / "experiment_config.json").write_text("{}", encoding="utf-8")

    p4_path = tmp_path / "p4.json"
    p4_path.write_text(
        json.dumps(
            {
                "model_architecture": "shared_multi_station_multi_horizon_lgbm_quantile",
                "lgbm_params": {"learning_rate": 0.05, "num_leaves": 63},
                "experiments": {
                    "exp_a_core_research": {
                        "features": ["location_id", "horizon_hours"],
                        "uses_future_weather_proxy": False,
                    },
                    "exp_b_weather_proxy": {
                        "features": ["location_id", "horizon_hours", "target_temp_2m_c"],
                        "uses_future_weather_proxy": True,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    p5_path = tmp_path / "p5.json"
    p5_path.write_text(
        json.dumps(
            {
                "holdout_split": {
                    "name": "holdout_test",
                    "train_end_utc": "2026-10-11T23:30:00+00:00",
                    "eval_start_utc": "2026-10-15T00:30:00+00:00",
                },
                "holdout_models": {
                    "exp_a_core_research": {
                        "overall": {
                            "mae": 36.7,
                            "rmse": 59.5,
                            "pinball_q10": 7.4,
                            "pinball_q50": 18.3,
                            "pinball_q90": 12.0,
                            "coverage_80": 0.67,
                            "mean_interval_width": 85.9,
                            "skill_vs_persistence": 0.159,
                        }
                    },
                    "exp_b_weather_proxy": {
                        "overall": {
                            "mae": 36.0,
                            "rmse": 58.2,
                            "pinball_q10": 7.3,
                            "pinball_q50": 18.0,
                            "pinball_q90": 11.8,
                            "coverage_80": 0.65,
                            "mean_interval_width": 84.0,
                            "skill_vs_persistence": 0.173,
                        }
                    },
                },
                "aqi_overall": {
                    "exp_a_core_research": {
                        "exact_accuracy": 0.474,
                        "within_one_accuracy": 0.860,
                        "severe_recall": 0.183,
                        "severe_precision": 0.598,
                    },
                    "exp_b_weather_proxy": {
                        "exact_accuracy": 0.482,
                        "within_one_accuracy": 0.873,
                        "severe_recall": 0.192,
                        "severe_precision": 0.584,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    docs_eval = tmp_path / "evaluation_results.md"
    docs_eval.write_text("# Eval", encoding="utf-8")

    mlruns_dir = tmp_path / "mlruns"
    reg_path = tmp_path / "experiment_registry.json"
    registry = log_phase4_phase5_to_mlflow(
        mlruns_dir=mlruns_dir,
        phase4_summary_path=p4_path,
        phase5_summary_path=p5_path,
        model_dir=model_dir,
        registry_json_path=reg_path,
        docs_eval_path=docs_eval,
        experiment_name="test_exp",
    )
    assert reg_path.exists()
    assert "exp_a_core_research" in registry["runs"]
    assert "exp_b_weather_proxy" in registry["runs"]

    mlflow.set_tracking_uri(mlruns_dir.resolve().as_uri())
    run_id = registry["runs"]["exp_a_core_research"]["run_id"]
    run_data = mlflow.get_run(run_id)
    assert run_data.data.metrics["holdout_mae"] == 36.7
    assert run_data.data.metrics["cpcb_exact_accuracy"] == 0.474
