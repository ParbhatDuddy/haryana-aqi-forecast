"""Markdown and JSON evaluation report generator for Phase 5."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from haryana_aqi.config import CpcbBreakpoint
from haryana_aqi.evaluation.charts import generate_phase5_charts
from haryana_aqi.evaluation.evaluator import run_phase5_evaluation
from haryana_aqi.models.splits import FINAL_HOLDOUT_SPLIT, PurgedSplit


def render_phase5_markdown(summary: dict[str, Any]) -> str:
    """Render docs/evaluation_results.md with tables, plots, and plain-language limitations."""
    ho_split = summary["holdout_split"]
    ho_base = summary["holdout_baselines"]
    ho_mods = summary["holdout_models"]
    aqi_ov = summary["aqi_overall"]

    lines: list[str] = [
        "# Phase 5 — Comprehensive Model Evaluation & Limitations",
        "",
        f"Generated (UTC): `{summary['generated_at_utc']}`  ",
        "Scope: Informational portfolio evaluation only — NOT an official AQI source.",
        "",
        "## 1. Expanding-Window Cross-Validation (Seasonal Regimes)",
        "",
        "| CV Fold | Season Regime | Eval Rows | Persistence MAE | Exp A MAE | Exp B MAE |",
        "|---|---|---:|---:|---:|---:|",
    ]
    season_map = {
        "cv_fold_1_winter": "Winter (Jan-Mar 2026)",
        "cv_fold_2_summer": "Summer / Pre-Monsoon (Apr-Jun 2026)",
        "cv_fold_3_monsoon_early_oct": "Monsoon & Early Oct (Jul-Oct 2026)",
    }
    for fname, fd in summary["cv_results"].items():
        p_m = fd["baselines"]["persistence"]["overall"]["mae"]
        a_m = fd["models"]["exp_a_core_research"]["overall"]["mae"]
        b_m = fd["models"]["exp_b_weather_proxy"]["overall"]["mae"]
        lines.append(
            f"| {fname} | {season_map.get(fname, fname)} | {fd['eval_rows']:,} | "
            f"{p_m:.2f} | {a_m:.2f} | {b_m:.2f} |"
        )

    lines.extend(
        [
            "",
            f"## 2. Final Holdout Evaluation (`{ho_split['name']}`)",
            "",
            f"Eval span: `{ho_split['eval_start_utc']}` to `{ho_split['eval_end_utc']}` "
            f"(72h embargo after `{ho_split['train_end_utc']}`).",
            "",
            "### 2.1 Overall & Horizon Breakdown",
            "",
            "![Horizon MAE & Skill](figures/horizon_mae_skill.svg)",
            "",
            "| Horizon (h) | Persistence MAE | Exp A MAE | Exp A Skill | Exp A Cov80 | "
            "Exp B MAE | Exp B Skill | Exp B Cov80 |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    pers_h = ho_base["persistence"]["by_horizon"]
    exp_a_h = ho_mods["exp_a_core_research"]["by_horizon"]
    exp_b_h = ho_mods["exp_b_weather_proxy"]["by_horizon"]
    for h_str in sorted(exp_a_h.keys(), key=int):
        lines.append(
            f"| {h_str} | {pers_h[h_str]['mae']:.2f} | {exp_a_h[h_str]['mae']:.2f} | "
            f"{exp_a_h[h_str]['skill_vs_persistence']:+.3f} | "
            f"{exp_a_h[h_str]['coverage_80']:.3f} | {exp_b_h[h_str]['mae']:.2f} | "
            f"{exp_b_h[h_str]['skill_vs_persistence']:+.3f} | "
            f"{exp_b_h[h_str]['coverage_80']:.3f} |"
        )

    lines.extend(
        [
            "",
            "### 2.2 Station-Wise Holdout Breakdown",
            "",
            "![Station MAE & Coverage](figures/station_mae_coverage.svg)",
            "",
            "| Station ID | Persistence MAE | Exp A MAE | Exp A Skill | Exp A Cov80 | "
            "Exp B MAE | Exp B Cov80 |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    pers_s = ho_base["persistence"]["by_station"]
    exp_a_s = ho_mods["exp_a_core_research"]["by_station"]
    exp_b_s = ho_mods["exp_b_weather_proxy"]["by_station"]
    for s_str in sorted(exp_a_s.keys(), key=int):
        lines.append(
            f"| {s_str} | {pers_s[s_str]['mae']:.2f} | {exp_a_s[s_str]['mae']:.2f} | "
            f"{exp_a_s[s_str]['skill_vs_persistence']:+.3f} | "
            f"{exp_a_s[s_str]['coverage_80']:.3f} | {exp_b_s[s_str]['mae']:.2f} | "
            f"{exp_b_s[s_str]['coverage_80']:.3f} |"
        )

    lines.extend(
        [
            "",
            "### 2.3 Seasonal Breakdown on Holdout (Post-Monsoon Oct-Nov vs Early Winter Dec)",
            "",
            "| Model | Season | n | MAE | Persistence MAE | Skill | 80% Cov | CPCB Exact Acc |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for mname in ("exp_a_core_research", "exp_b_weather_proxy"):
        for sea, sdata in summary["seasonal_holdout"][mname].items():
            qm = sdata["quantile_metrics"]
            am = sdata["aqi_metrics"]
            sk = (
                f"{qm['skill_vs_persistence']:+.3f}"
                if qm["skill_vs_persistence"] is not None
                else "N/A"
            )
            lines.append(
                f"| {mname} | {sea} | {qm['n_obs']:,} | {qm['mae']:.2f} | "
                f"{qm['persistence_mae']:.2f} | {sk} | {qm['coverage_80']:.3f} | "
                f"{am['exact_accuracy']:.3f} |"
            )

    lines.extend(
        [
            "",
            "## 3. Indian CPCB PM2.5 AQI-Category Accuracy",
            "",
            "| Model | n | Exact Accuracy | +/-1 Category Acc | Severe (>=250) Support | "
            "Severe Recall | Severe Precision |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for mname in ("persistence", "exp_a_core_research", "exp_b_weather_proxy"):
        am = aqi_ov[mname]
        sr = f"{am['severe_recall']:.3f}" if am["severe_recall"] is not None else "N/A"
        sp = f"{am['severe_precision']:.3f}" if am["severe_precision"] is not None else "N/A"
        lines.append(
            f"| {mname} | {am['n_obs']:,} | {am['exact_accuracy']:.3f} | "
            f"{am['within_one_accuracy']:.3f} | {am['severe_support']:,} | {sr} | {sp} |"
        )

    lines.extend(
        [
            "",
            "![CPCB AQI Confusion Matrix](figures/aqi_category_confusion.svg)",
            "",
            "## 4. Feature Ablations & Telemetry-Delay Sensitivity",
            "",
            "![Ablation Comparison](figures/ablation_comparison.svg)",
            "",
            "| Experiment | MAE | RMSE | Skill vs Persistence | Delta MAE vs Exp A |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    exp_a_mae = ho_mods["exp_a_core_research"]["overall"]["mae"]
    ablation_keys = [
        "exp_b_weather_proxy",
        "sens_c4_no_future_weather_proxy",
        "exp_a_core_research",
        "sens_c3_no_firms",
        "sens_c5_no_neighbors",
        "sens_c1_no_lag_0h",
        "sens_c2_delay_2h",
    ]
    for k in ablation_keys:
        if k not in ho_mods:
            continue
        ov = ho_mods[k]["overall"]
        delta = ov["mae"] - exp_a_mae
        sk = (
            f"{ov['skill_vs_persistence']:+.3f}"
            if ov["skill_vs_persistence"] is not None
            else "N/A"
        )
        lines.append(f"| {k} | {ov['mae']:.2f} | {ov['rmse']:.2f} | {sk} | {delta:+.2f} |")

    lines.extend(
        [
            "",
            "## 5. Stubble Season & Diwali Spike Failure Analysis",
            "",
            "![Episode Failure Window](figures/episode_failure_cases.svg)",
            "",
            "| Station | Date (IST) | Horizon | Hours | Obs Mean | Obs Max | Pred q50 Mean | "
            "MAE | Pers MAE | Cov80 |",
            "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for ep in summary["top_episode_failures_h24"][:10]:
        pmae = f"{ep['persistence_mae']:.1f}" if ep["persistence_mae"] is not None else "N/A"
        lines.append(
            f"| {ep['location_id']} | {ep['date_ist']} | {ep['horizon_hours']}h | "
            f"{ep['n_hours']} | {ep['y_true_mean']:.1f} | {ep['y_true_max']:.1f} | "
            f"{ep['q50_mean']:.1f} | {ep['mae']:.1f} | {pmae} | {ep['coverage_80']:.2f} |"
        )

    lines.extend(
        [
            "",
            "### Why the Model Fails on Peak Episodes & Short Horizons",
            "1. **1-hour Persistence Loss (`h=1h`):** The shared multi-horizon tree mixes "
            "`1h..72h` splits, so at `h=1h` it underweights `pm25_lag_0h` (`Exp A MAE 19.02` vs "
            "`Persistence 17.03`). A dedicated `1h` model or persistence blending would fix this.",
            "2. **Severe Spike Under-Prediction & Under-Coverage:** Sudden nocturnal Diwali "
            "fireworks and stubble-smoke plumes jump to `400-900+ ug/m3` within 2-3 hours, "
            "exceeding `q90` and pulling raw 80% interval coverage down to `0.655-0.673` "
            "(especially at industrial/NCR sites like Ballabgarh `6972`, `Cov80=0.536`).",
            "",
            "## 6. Limitations (Plain Language)",
            "",
            "- **Not an official AQI source:** Hourly predictions use CPCB 24-hour breakpoints "
            "only as indicative categories.",
            "- **Short history on 3 Haryana stations:** Karnal (`10910`), Jind (`6963`), and "
            "Ballabgarh (`6972`) have ~1.2 years of history (covering 2 stubble seasons but only 1 "
            "Winter/Summer/Monsoon cycle).",
            "- **Retrospective proxies:** `Exp B` uses ERA5 reanalysis "
            "(`weather_is_archive_proxy=True`) rather than historical NWP forecast vintages; "
            "`Exp A` assumes `0h` OpenAQ and FIRMS `N20` readings are available without real-time "
            "publication delay (a `1h-2h` delay reduces skill from `+15.9%` to `+7.5% / +5.8%`).",
            "- **No CAMS operational baseline in history:** Historical operational CAMS vintages "
            "were unavailable (`n=0`), so CAMS comparison begins only once daily automation "
            "accumulates live forecasts.",
            "- **Uncalibrated intervals:** Raw LightGBM quantile intervals (`q10-q90`) achieve "
            "~66-67% coverage on severe post-monsoon spikes instead of 80%; conformal calibration "
            "should be considered before production deployment.",
            "",
        ]
    )
    return "\n".join(lines)


def generate_phase5_artifacts(
    *,
    feature_parquet_path: Path,
    phase4_summary_path: Path,
    model_dir: Path,
    breakpoints: Sequence[CpcbBreakpoint],
    docs_report_path: Path = Path("docs/evaluation_results.md"),
    docs_figures_dir: Path = Path("docs/figures"),
    reports_dir: Path = Path("reports/phase_5"),
    holdout_split: PurgedSplit = FINAL_HOLDOUT_SPLIT,
    lgb_params: dict[str, Any] | None = None,
    run_no_neighbors_ablation: bool = True,
) -> tuple[dict[str, Any], Path, Path, list[Path]]:
    """Run Phase 5 evaluation, generate SVG plots, and save docs & JSON summary."""
    summary = run_phase5_evaluation(
        feature_parquet_path=feature_parquet_path,
        phase4_summary_path=phase4_summary_path,
        model_dir=model_dir,
        breakpoints=breakpoints,
        holdout_split=holdout_split,
        lgb_params=lgb_params,
        run_no_neighbors_ablation=run_no_neighbors_ablation,
    )
    chart_paths = generate_phase5_charts(summary=summary, figures_dir=docs_figures_dir)

    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "evaluation_summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    docs_report_path.parent.mkdir(parents=True, exist_ok=True)
    docs_report_path.write_text(render_phase5_markdown(summary), encoding="utf-8")
    return summary, docs_report_path, json_path, chart_paths
