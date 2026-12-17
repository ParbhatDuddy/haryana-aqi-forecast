"""MLflow local file-store experiment tracking and model versioning."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import mlflow  # type: ignore[import-untyped]

_mlflow: Any = mlflow


def _get_git_short_sha() -> str:
    """Return short git SHA if available, else 'nogit'."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        sha = res.stdout.strip()
        return sha if sha else "nogit"
    except Exception:
        return "nogit"


def build_model_version(
    experiment_name: str,
    *,
    timestamp_utc: datetime | None = None,
    git_sha: str | None = None,
) -> str:
    """Build deterministic version string: haryana-pm25-<exp>-v<YYYYMMDD>-<sha>."""
    dt = timestamp_utc or datetime.now(UTC)
    sha = git_sha or _get_git_short_sha()
    return f"haryana-pm25-{experiment_name}-v{dt.strftime('%Y%m%d')}-{sha}"


def log_phase4_phase5_to_mlflow(
    *,
    mlruns_dir: Path,
    phase4_summary_path: Path,
    phase5_summary_path: Path,
    model_dir: Path,
    registry_json_path: Path,
    docs_eval_path: Path | None = None,
    experiment_name: str = "haryana_aqi_forecast",
) -> dict[str, Any]:
    """Log Phase 4/5 metrics, params, and model artifacts to a local MLflow file store."""
    mlruns_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "true")
    tracking_uri = mlruns_dir.resolve().as_uri()
    _mlflow.set_tracking_uri(tracking_uri)
    _mlflow.set_experiment(experiment_name)

    p4 = json.loads(phase4_summary_path.read_text(encoding="utf-8"))
    p5 = json.loads(phase5_summary_path.read_text(encoding="utf-8"))

    lgbm_params: dict[str, Any] = p4.get("lgbm_params", {})
    exp_configs: dict[str, Any] = p4.get("experiments", {})
    ho_models: dict[str, Any] = p5.get("holdout_models", {})
    aqi_ov: dict[str, Any] = p5.get("aqi_overall", {})
    ho_split: dict[str, Any] = p5.get("holdout_split", {})

    now_utc = datetime.now(UTC)
    logged_runs: dict[str, Any] = {}

    for exp_key in ("exp_a_core_research", "exp_b_weather_proxy"):
        if exp_key not in ho_models:
            continue
        version = build_model_version(exp_key, timestamp_utc=now_utc)
        ov = ho_models[exp_key]["overall"]
        aqi = aqi_ov.get(exp_key, {})
        feat_list = exp_configs.get(exp_key, {}).get("features", [])

        with _mlflow.start_run(run_name=version) as run:
            _mlflow.set_tag("model_version", version)
            _mlflow.set_tag("experiment_key", exp_key)
            _mlflow.set_tag("architecture", str(p4.get("model_architecture", "lgbm_quantile")))
            _mlflow.set_tag("holdout_split", str(ho_split.get("name", "holdout")))

            params_to_log: dict[str, Any] = {
                "model_version": version,
                "experiment_key": exp_key,
                "feature_count": len(feat_list),
                "uses_future_weather_proxy": bool(
                    exp_configs.get(exp_key, {}).get("uses_future_weather_proxy", False)
                ),
                "holdout_train_end_utc": str(ho_split.get("train_end_utc", "")),
                "holdout_eval_start_utc": str(ho_split.get("eval_start_utc", "")),
                **{f"lgbm_{k}": v for k, v in lgbm_params.items()},
            }
            _mlflow.log_params(params_to_log)

            metrics_to_log: dict[str, float] = {
                "holdout_mae": float(ov["mae"]),
                "holdout_rmse": float(ov["rmse"]),
                "holdout_pinball_q10": float(ov["pinball_q10"]),
                "holdout_pinball_q50": float(ov["pinball_q50"]),
                "holdout_pinball_q90": float(ov["pinball_q90"]),
                "holdout_coverage_80": float(ov["coverage_80"]),
                "holdout_interval_width": float(ov["mean_interval_width"]),
            }
            if ov.get("skill_vs_persistence") is not None:
                metrics_to_log["holdout_skill_vs_persistence"] = float(ov["skill_vs_persistence"])
            if aqi:
                metrics_to_log["cpcb_exact_accuracy"] = float(aqi["exact_accuracy"])
                metrics_to_log["cpcb_within_one_accuracy"] = float(aqi["within_one_accuracy"])
                if aqi.get("severe_recall") is not None:
                    metrics_to_log["cpcb_severe_recall"] = float(aqi["severe_recall"])
                if aqi.get("severe_precision") is not None:
                    metrics_to_log["cpcb_severe_precision"] = float(aqi["severe_precision"])
            _mlflow.log_metrics(metrics_to_log)

            logged_artifacts: list[str] = []
            for qtag in ("q10", "q50", "q90"):
                mpath = model_dir / f"{exp_key}_{qtag}.txt"
                if mpath.exists():
                    _mlflow.log_artifact(str(mpath), artifact_path="models")
                    logged_artifacts.append(str(mpath))

            cfg_path = model_dir / "experiment_config.json"
            if cfg_path.exists():
                _mlflow.log_artifact(str(cfg_path), artifact_path="config")
            if phase5_summary_path.exists():
                _mlflow.log_artifact(str(phase5_summary_path), artifact_path="reports")
            if docs_eval_path is not None and docs_eval_path.exists():
                _mlflow.log_artifact(str(docs_eval_path), artifact_path="reports")

            logged_runs[exp_key] = {
                "run_id": str(run.info.run_id),
                "model_version": version,
                "metrics": metrics_to_log,
                "artifact_paths": logged_artifacts,
            }

    registry = {
        "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tracking_store_type": "mlflow_local_file_store",
        "experiment_name": experiment_name,
        "recommended_production_candidate": "exp_a_core_research",
        "runs": logged_runs,
    }
    registry_json_path.parent.mkdir(parents=True, exist_ok=True)
    registry_json_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return registry
