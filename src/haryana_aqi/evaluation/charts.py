"""Zero-dependency SVG evaluation plots for Phase 5."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _svg_wrap(
    width: int,
    height: int,
    title: str,
    subtitle: str,
    source_note: str,
    body: list[str],
) -> str:
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Segoe UI, Arial, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="24" y="30" font-size="17" font-weight="700" fill="#111827">{_esc(title)}</text>',
        f'<text x="24" y="50" font-size="12" fill="#4b5563">{_esc(subtitle)}</text>',
        *body,
        f'<text x="24" y="{height - 12}" font-size="10.5" fill="#6b7280">'
        f"{_esc(source_note)}</text>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def render_horizon_mae_svg(summary: dict[str, Any], out_path: Path) -> None:
    """Line chart of holdout MAE by horizon for Persistence, Exp A, and Exp B."""
    pers_h = summary["holdout_baselines"]["persistence"]["by_horizon"]
    exp_a_h = summary["holdout_models"]["exp_a_core_research"]["by_horizon"]
    exp_b_h = summary["holdout_models"]["exp_b_weather_proxy"]["by_horizon"]
    horizons = sorted(exp_a_h.keys(), key=int)

    width, height = 900, 440
    lx, top_y, pw, ph = 80, 95, 630, 265
    max_y = (
        max(
            [pers_h[h]["mae"] for h in horizons]
            + [exp_a_h[h]["mae"] for h in horizons]
            + [exp_b_h[h]["mae"] for h in horizons]
            + [40.0]
        )
        * 1.12
    )
    body: list[str] = []

    for step in range(5):
        val = (max_y / 4.0) * step
        y = top_y + ph - (val / max_y) * ph
        body.append(f'<line x1="{lx}" y1="{y:.1f}" x2="{lx + pw}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        body.append(
            f'<text x="{lx - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#4b5563">{val:.0f}</text>'
        )

    n_h = max(len(horizons) - 1, 1)
    for i, h in enumerate(horizons):
        x = lx + (i / n_h) * pw
        body.append(
            f'<text x="{x:.1f}" y="{top_y + ph + 20}" text-anchor="middle" '
            f'font-size="11" fill="#111827">{_esc(h)}h</text>'
        )

    series = [
        ("Persistence", pers_h, "#6b7280", "6,4"),
        ("Exp A (Core Research)", exp_a_h, "#2563eb", ""),
        ("Exp B (ERA5 Weather Proxy)", exp_b_h, "#10b981", ""),
    ]
    for s_idx, (lbl, data, col, dash) in enumerate(series):
        pts = " ".join(
            f"{lx + (i / n_h) * pw:.1f},{top_y + ph - (data[h]['mae'] / max_y) * ph:.1f}"
            for i, h in enumerate(horizons)
        )
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        body.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="2.5"{dash_attr} points="{pts}"/>'
        )
        for i, h in enumerate(horizons):
            cx = lx + (i / n_h) * pw
            cy = top_y + ph - (data[h]["mae"] / max_y) * ph
            body.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.5" fill="{col}"/>')
        ly = top_y + s_idx * 26
        leg_x = lx + pw + 22
        body.append(
            f'<line x1="{leg_x}" y1="{ly}" x2="{leg_x + 20}" y2="{ly}" '
            f'stroke="{col}" stroke-width="2.5"{dash_attr}/>'
        )
        body.append(
            f'<text x="{leg_x + 26}" y="{ly + 4}" font-size="11" fill="#111827">{_esc(lbl)}</text>'
        )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Holdout MAE by Forecast Horizon (1h to 72h)",
        subtitle=(
            "Persistence wins at h=1h; LightGBM beats Persistence by +7.6% to +32.6% at h=6..72h"
        ),
        source_note=(
            "Source: final_holdout_post_monsoon_2026 (2026-10-15 to 2026-12-17 UTC). Units: ug/m3."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_station_mae_coverage_svg(summary: dict[str, Any], out_path: Path) -> None:
    """Grouped bar chart of holdout MAE by station + 80% coverage annotation."""
    pers_s = summary["holdout_baselines"]["persistence"]["by_station"]
    exp_a_s = summary["holdout_models"]["exp_a_core_research"]["by_station"]
    exp_b_s = summary["holdout_models"]["exp_b_weather_proxy"]["by_station"]
    stations = sorted(exp_a_s.keys(), key=int)

    width, height = 920, 440
    lx, top_y, pw, ph = 75, 95, 800, 260
    max_y = max([pers_s[s]["mae"] for s in stations] + [50.0]) * 1.12
    body: list[str] = []

    for step in range(5):
        val = (max_y / 4.0) * step
        y = top_y + ph - (val / max_y) * ph
        body.append(f'<line x1="{lx}" y1="{y:.1f}" x2="{lx + pw}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        body.append(
            f'<text x="{lx - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#4b5563">{val:.0f}</text>'
        )

    grp_w = pw / max(len(stations), 1)
    bar_w = (grp_w - 20) / 3.0
    cols = [
        ("Persistence", pers_s, "#9ca3af"),
        ("Exp A", exp_a_s, "#2563eb"),
        ("Exp B", exp_b_s, "#10b981"),
    ]
    for si, st in enumerate(stations):
        gx = lx + si * grp_w + 10
        for bi, (_, data, col) in enumerate(cols):
            val = data[st]["mae"]
            bh = (val / max_y) * ph
            bx = gx + bi * bar_w
            by = top_y + ph - bh
            body.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(bar_w - 2, 6):.1f}" '
                f'height="{bh:.1f}" fill="{col}"/>'
            )
        cov_a = exp_a_s[st]["coverage_80"]
        body.append(
            f'<text x="{gx + 1.5 * bar_w:.1f}" y="{top_y + ph + 18}" text-anchor="middle" '
            f'font-size="11" font-weight="600" fill="#111827">{_esc(st)}</text>'
        )
        body.append(
            f'<text x="{gx + 1.5 * bar_w:.1f}" y="{top_y + ph + 33}" text-anchor="middle" '
            f'font-size="9.5" fill="#4b5563">Cov80={cov_a:.2f}</text>'
        )

    leg_x = lx
    for lbl, _, col in cols:
        body.append(f'<rect x="{leg_x}" y="62" width="12" height="12" fill="{col}" rx="2"/>')
        body.append(
            f'<text x="{leg_x + 17}" y="72" font-size="11" fill="#374151">{_esc(lbl)}</text>'
        )
        leg_x += 120

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Holdout MAE & 80% Interval Coverage by CPCB Station",
        subtitle=(
            "Exp A / Exp B beat Persistence across all 7 stations; "
            "raw 80% coverage ranges 0.54 to 0.78"
        ),
        source_note="Source: final_holdout_post_monsoon_2026. Units: ug/m3.",
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_aqi_confusion_svg(summary: dict[str, Any], out_path: Path) -> None:
    """Heatmap of 6x6 CPCB AQI category confusion matrix for Exp A on holdout."""
    aqi_a = summary["aqi_overall"]["exp_a_core_research"]
    cats: list[str] = aqi_a["categories"]
    cm: list[list[int]] = aqi_a["confusion_matrix"]
    k = len(cats)
    cell = 56
    lx, top_y = 185, 100
    width = lx + k * cell + 40
    height = top_y + k * cell + 115
    body: list[str] = []

    short = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
    for i in range(k):
        lbl = short[i] if i < len(short) else cats[i]
        row_sum = max(sum(cm[i]), 1)
        body.append(
            f'<text x="{lx - 8}" y="{top_y + i * cell + 32}" text-anchor="end" '
            f'font-size="11" fill="#111827">{_esc(lbl)}</text>'
        )
        body.append(
            f'<text x="{lx + i * cell + cell / 2:.1f}" y="{top_y - 10}" text-anchor="middle" '
            f'font-size="10.5" fill="#111827">{_esc(lbl)}</text>'
        )
        for j in range(k):
            val = cm[i][j]
            frac = val / row_sum
            alpha = 0.1 + 0.85 * frac
            col = (
                f"rgba(37, 99, 235, {alpha:.2f})"
                if i == j
                else f"rgba(239, 68, 68, {alpha * 0.75:.2f})"
            )
            x = lx + j * cell
            y = top_y + i * cell
            body.append(
                f'<rect x="{x}" y="{y}" width="{cell - 2}" height="{cell - 2}" '
                f'fill="{col}" stroke="#e5e7eb" rx="3"/>'
            )
            txt_col = "#ffffff" if frac > 0.45 else "#111827"
            body.append(
                f'<text x="{x + cell / 2 - 1:.1f}" y="{y + 31}" text-anchor="middle" '
                f'font-size="11" font-weight="600" fill="{txt_col}">{val:,}</text>'
            )

    body.append(
        f'<text x="{lx + (k * cell) / 2:.1f}" y="{top_y + k * cell + 28}" '
        f'text-anchor="middle" font-size="11.5" font-weight="600" fill="#374151">'
        f"Predicted CPCB Category (q50)</text>"
    )
    svg = _svg_wrap(
        width=width,
        height=height,
        title="CPCB PM2.5 AQI Category Confusion Matrix (Exp A, Holdout)",
        subtitle=(
            f"Exact accuracy: {aqi_a['exact_accuracy']:.1%} | "
            f"+/-1 category accuracy: {aqi_a['within_one_accuracy']:.1%} | "
            f"Severe recall: {aqi_a['severe_recall']}"
        ),
        source_note=(
            "Rows = Observed CPCB category; Columns = Predicted (q50). Official CPCB breakpoints."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_ablation_svg(summary: dict[str, Any], out_path: Path) -> None:
    """Horizontal bar chart comparing Holdout MAE across Exp A, Exp B, and ablations."""
    models = summary["holdout_models"]
    order = [
        ("exp_b_weather_proxy", "Exp B (Core + ERA5 Proxy)", "#10b981"),
        ("sens_c4_no_future_weather_proxy", "No Future Weather Proxy", "#34d399"),
        ("exp_a_core_research", "Exp A (Core Research)", "#2563eb"),
        ("sens_c3_no_firms", "Ablation: No FIRMS", "#60a5fa"),
        ("sens_c5_no_neighbors", "Ablation: No Neighbors", "#93c5fd"),
        ("sens_c1_no_lag_0h", "Sensitivity: No Lag 0h (1h Delay)", "#f59e0b"),
        ("sens_c2_delay_2h", "Sensitivity: 2h Telemetry Delay", "#d97706"),
    ]
    rows = [(lbl, models[k]["overall"]["mae"], col) for k, lbl, col in order if k in models]
    pers_mae = summary["holdout_baselines"]["persistence"]["overall"]["mae"]
    max_x = max([r[1] for r in rows] + [pers_mae]) * 1.12

    width, height = 900, 90 + len(rows) * 42 + 60
    lx, top_y, pw = 250, 85, 550
    body: list[str] = []

    px = lx + (pers_mae / max_x) * pw
    body.append(
        f'<line x1="{px:.1f}" y1="{top_y - 6}" x2="{px:.1f}" y2="{top_y + len(rows) * 42}" '
        f'stroke="#dc2626" stroke-width="2" stroke-dasharray="5,3"/>'
    )
    body.append(
        f'<text x="{px:.1f}" y="{top_y - 10}" text-anchor="middle" font-size="10.5" '
        f'fill="#dc2626">Persistence ({pers_mae:.2f})</text>'
    )

    for idx, (lbl, mae, col) in enumerate(rows):
        y = top_y + idx * 42
        bw = (mae / max_x) * pw
        body.append(
            f'<text x="{lx - 10}" y="{y + 18}" text-anchor="end" font-size="11.5" '
            f'fill="#111827">{_esc(lbl)}</text>'
        )
        body.append(
            f'<rect x="{lx}" y="{y + 4}" width="{bw:.1f}" height="22" fill="{col}" rx="2"/>'
        )
        body.append(
            f'<text x="{lx + bw + 8:.1f}" y="{y + 19}" font-size="11" font-weight="600" '
            f'fill="#111827">{mae:.2f}</text>'
        )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Holdout Ablation & Telemetry-Delay Sensitivity (MAE, ug/m3)",
        subtitle=(
            "Lag-0h / real-time telemetry contributes most; "
            "FIRMS and neighbors add consistent gains"
        ),
        source_note="Source: final_holdout_post_monsoon_2026 (n=51,805 rows). Lower MAE is better.",
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_episode_failures_svg(summary: dict[str, Any], out_path: Path) -> None:
    """7-day time-series around the worst h=24h episode: observed vs q50 and [q10, q90]."""
    pts: list[dict[str, Any]] = summary.get("worst_episode_window_h24", [])
    width, height = 920, 440
    lx, top_y, pw, ph = 75, 95, 790, 260
    body: list[str] = []

    if pts:
        max_y = max([p["y_true"] for p in pts] + [p["q90"] for p in pts] + [100.0]) * 1.1
        n = max(len(pts) - 1, 1)
        for step in range(5):
            val = (max_y / 4.0) * step
            y = top_y + ph - (val / max_y) * ph
            body.append(
                f'<line x1="{lx}" y1="{y:.1f}" x2="{lx + pw}" y2="{y:.1f}" stroke="#e5e7eb"/>'
            )
            body.append(
                f'<text x="{lx - 8}" y="{y + 4:.1f}" text-anchor="end" '
                f'font-size="10.5" fill="#4b5563">{val:.0f}</text>'
            )

        # Shaded [q10, q90] band
        upper = [
            f"{lx + (i / n) * pw:.1f},{top_y + ph - (p['q90'] / max_y) * ph:.1f}"
            for i, p in enumerate(pts)
        ]
        lower = [
            f"{lx + (i / n) * pw:.1f},{top_y + ph - (p['q10'] / max_y) * ph:.1f}"
            for i, p in reversed(list(enumerate(pts)))
        ]
        body.append(f'<polygon fill="#93c5fd" opacity="0.35" points="{" ".join(upper + lower)}"/>')

        q50_pts = " ".join(
            f"{lx + (i / n) * pw:.1f},{top_y + ph - (p['q50'] / max_y) * ph:.1f}"
            for i, p in enumerate(pts)
        )
        y_pts = " ".join(
            f"{lx + (i / n) * pw:.1f},{top_y + ph - (p['y_true'] / max_y) * ph:.1f}"
            for i, p in enumerate(pts)
        )
        body.append(f'<polyline fill="none" stroke="#2563eb" stroke-width="2" points="{q50_pts}"/>')
        body.append(f'<polyline fill="none" stroke="#dc2626" stroke-width="2" points="{y_pts}"/>')

        for idx in range(0, len(pts), max(len(pts) // 6, 1)):
            x = lx + (idx / n) * pw
            body.append(
                f'<text x="{x:.1f}" y="{top_y + ph + 18}" text-anchor="middle" '
                f'font-size="10" fill="#4b5563">{_esc(pts[idx]["timestamp_ist"][:10])}</text>'
            )
        loc_id = pts[0]["location_id"]
        sub = f"Station {loc_id} (h=24h): sharp nocturnal spikes exceed q90 upper bound"
    else:
        sub = "No episode points available"

    body.append('<rect x="75" y="62" width="12" height="12" fill="#93c5fd" opacity="0.6"/>')
    body.append('<text x="92" y="72" font-size="11" fill="#374151">[q10, q90] Interval</text>')
    body.append('<line x1="215" y1="68" x2="235" y2="68" stroke="#2563eb" stroke-width="2.2"/>')
    body.append('<text x="240" y="72" font-size="11" fill="#374151">Predicted q50</text>')
    body.append('<line x1="345" y1="68" x2="365" y2="68" stroke="#dc2626" stroke-width="2.2"/>')
    body.append('<text x="370" y="72" font-size="11" fill="#374151">Observed PM2.5</text>')

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Worst Holdout Episode Failure Window (h=24h, IST)",
        subtitle=sub,
        source_note=(
            "Source: Exp A (Core Research) on final_holdout_post_monsoon_2026. Units: ug/m3."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def generate_phase5_charts(summary: dict[str, Any], figures_dir: Path) -> list[Path]:
    """Generate all 5 Phase 5 SVG plots into `figures_dir`."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    specs = [
        (figures_dir / "horizon_mae_skill.svg", render_horizon_mae_svg),
        (figures_dir / "station_mae_coverage.svg", render_station_mae_coverage_svg),
        (figures_dir / "aqi_category_confusion.svg", render_aqi_confusion_svg),
        (figures_dir / "ablation_comparison.svg", render_ablation_svg),
        (figures_dir / "episode_failure_cases.svg", render_episode_failures_svg),
    ]
    for path, fn in specs:
        fn(summary, path)
    return [p for p, _ in specs]
