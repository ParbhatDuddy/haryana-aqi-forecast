"""Markdown and JSON evaluation report generator for Phase 4."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from haryana_aqi.models.splits import DEFAULT_CV_FOLDS, FINAL_HOLDOUT_SPLIT, PurgedSplit
from haryana_aqi.models.trainer import DEFAULT_LGBM_PARAMS, run_phase4_experiments


def render_phase4_report(summary: dict[str, Any]) -> str:
    """Render concise, honest Phase 4 evaluation report from experiment results."""
    lines: list[str] = [
        "# Phase 4 — Baselines & LightGBM Quantile Forecasting Report",
        "",
        f"Generated (UTC): `{summary['generated_at_utc']}`  ",
        f"Architecture: `{summary['model_architecture']}` (shared across 7 CPCB core_target "
        "stations with `location_id` and `horizon_hours`; AirNow `8118` excluded as target)  ",
        f"Dataset: `{summary['feature_parquet_path']}` (`{summary['total_parquet_rows']:,}` rows)",
        "",
        "> **Retrospective Availability Note:** Exp A uses historical OpenAQ lags and FIRMS "
        "`N20` detections (`SP` + `NRT`) without historical publication-latency logs. Exp B adds "
        "historical ERA5 `issue_*` and future `target_*` archive proxy weather "
        "(`weather_is_archive_proxy=True`) — Exp B must **not** be presented as operationally "
        "available future NWP.",
        "",
        "## 1. Expanding-Window Purged CV Summary (72h Embargo)",
        "",
        "| Fold | Train Rows | Eval Rows | Persistence MAE | Climatology MAE | Exp A MAE | "
        "Exp B MAE |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for fold_name, fd in summary["cv_results"].items():
        p_mae = fd["baselines"]["persistence"]["overall"]["mae"]
        c_mae = fd["baselines"]["climatology"]["overall"]["mae"]
        a_mae = fd["models"]["exp_a_core_research"]["overall"]["mae"]
        b_mae = fd["models"]["exp_b_weather_proxy"]["overall"]["mae"]
        lines.append(
            f"| {fold_name} | {fd['train_rows']:,} | {fd['eval_rows']:,} | "
            f"{p_mae:.2f} | {c_mae:.2f} | {a_mae:.2f} | {b_mae:.2f} |"
        )

    ho = summary["holdout"]
    lines.extend(
        [
            "",
            f"## 2. Final Untouched Holdout Evaluation (`{ho['split']['name']}`)",
            "",
            f"- Train cutoff (`target_time_utc <=`): `{ho['split']['train_end_utc']}` "
            f"(`{ho['train_rows']:,}` rows)  ",
            f"- Embargo: `{ho['split']['embargo_hours']}h`  ",
            f"- Eval span (`issue_time_utc`): `{ho['split']['eval_start_utc']}` to "
            f"`{ho['split']['eval_end_utc']}` (`{ho['eval_rows']:,}` rows)",
            "",
            "### 2.1 Overall Baselines & Models",
            "",
            "| Model / Experiment | n | MAE | RMSE | Pinball q10 | Pinball q50 | Pinball q90 | "
            "80% Cov | Width | Skill vs Pers | Raw Crossings |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for bname, bdata in ho["baselines"].items():
        ov = bdata["overall"]
        if ov["n_obs"] == 0:
            lines.append(
                f"| baseline:{bname} | 0 | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | 0 |"
            )
        else:
            lines.append(
                f"| baseline:{bname} | {ov['n_obs']:,} | {ov['mae']:.2f} | {ov['rmse']:.2f} | "
                f"{ov['pinball_q10']:.2f} | {ov['pinball_q50']:.2f} | {ov['pinball_q90']:.2f} | "
                f"{ov['coverage_80']:.3f} | {ov['mean_interval_width']:.1f} | - | "
                f"{ov['raw_crossing_count']} |"
            )

    for mname, mdata in ho["models"].items():
        ov = mdata["overall"]
        sk = (
            f"{ov['skill_vs_persistence']:+.3f}"
            if ov["skill_vs_persistence"] is not None
            else "N/A"
        )
        rc = mdata.get("raw_crossing_count_before_repair", ov["raw_crossing_count"])
        lines.append(
            f"| {mname} | {ov['n_obs']:,} | {ov['mae']:.2f} | {ov['rmse']:.2f} | "
            f"{ov['pinball_q10']:.2f} | {ov['pinball_q50']:.2f} | {ov['pinball_q90']:.2f} | "
            f"{ov['coverage_80']:.3f} | {ov['mean_interval_width']:.1f} | {sk} | {rc:,} |"
        )

    lines.extend(
        [
            "",
            "### 2.2 Holdout Breakdown by Horizon (MAE / Skill vs Persistence)",
            "",
            "| Horizon (h) | Persistence MAE | Exp A MAE | Exp A Skill | Exp B MAE | Exp B Skill |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    pers_h = ho["baselines"]["persistence"]["by_horizon"]
    exp_a_h = ho["models"]["exp_a_core_research"]["by_horizon"]
    exp_b_h = ho["models"]["exp_b_weather_proxy"]["by_horizon"]
    for h_str in sorted(exp_a_h.keys(), key=int):
        pm = pers_h[h_str]["mae"]
        am = exp_a_h[h_str]["mae"]
        ask = exp_a_h[h_str]["skill_vs_persistence"]
        bm = exp_b_h[h_str]["mae"]
        bsk = exp_b_h[h_str]["skill_vs_persistence"]
        lines.append(f"| {h_str} | {pm:.2f} | {am:.2f} | {ask:+.3f} | {bm:.2f} | {bsk:+.3f} |")

    lines.extend(
        [
            "",
            "### 2.3 Holdout Breakdown by Station (MAE / 80% Coverage)",
            "",
            "| Station ID | Persistence MAE | Exp A MAE | Exp A Cov80 | Exp B MAE | Exp B Cov80 |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    pers_s = ho["baselines"]["persistence"]["by_station"]
    exp_a_s = ho["models"]["exp_a_core_research"]["by_station"]
    exp_b_s = ho["models"]["exp_b_weather_proxy"]["by_station"]
    for s_str in sorted(exp_a_s.keys(), key=int):
        pm = pers_s[s_str]["mae"]
        am = exp_a_s[s_str]["mae"]
        ac = exp_a_s[s_str]["coverage_80"]
        bm = exp_b_s[s_str]["mae"]
        bc = exp_b_s[s_str]["coverage_80"]
        lines.append(f"| {s_str} | {pm:.2f} | {am:.2f} | {ac:.3f} | {bm:.2f} | {bc:.3f} |")

    lines.append("")
    return "\n".join(lines)


def generate_phase4_artifacts(
    *,
    feature_parquet_path: Path,
    model_output_dir: Path,
    reports_dir: Path,
    lgb_params: dict[str, Any] | None = None,
    cv_folds: tuple[PurgedSplit, ...] = DEFAULT_CV_FOLDS,
    holdout_split: PurgedSplit = FINAL_HOLDOUT_SPLIT,
) -> tuple[dict[str, Any], Path, Path]:
    """Run Phase 4 experiments and write JSON summary + Markdown report."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary = run_phase4_experiments(
        feature_parquet_path=feature_parquet_path,
        model_output_dir=model_output_dir,
        lgb_params=lgb_params or DEFAULT_LGBM_PARAMS,
        cv_folds=cv_folds,
        holdout_split=holdout_split,
    )
    json_path = reports_dir / "evaluation_summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md_path = reports_dir / "evaluation_report.md"
    md_path.write_text(render_phase4_report(summary), encoding="utf-8")
    return summary, md_path, json_path
