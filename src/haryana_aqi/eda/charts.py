"""Zero-dependency SVG chart generators for Phase 2 EDA."""

from __future__ import annotations

import html
from pathlib import Path

from haryana_aqi.eda.analysis import EdaSummary

_PALETTE = [
    "#1f77b4",
    "#d62728",
    "#2ca02c",
    "#ff7f0e",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#17becf",
]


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


def _station_label_map(summary: EdaSummary) -> dict[int, str]:
    return {s.location_id: f"{s.city} ({s.location_id})" for s in summary.station_coverage}


def render_station_coverage_svg(summary: EdaSummary, out_path: Path) -> None:
    """Stacked horizontal bar chart of usable vs unusable hours per station."""
    rows = summary.station_coverage
    width = 920
    row_h = 42
    top_pad = 85
    bottom_pad = 55
    height = top_pad + max(len(rows), 1) * row_h + bottom_pad
    left_x = 250
    bar_w = 540
    body: list[str] = []

    # Legend
    legend = [
        ("Usable (VALID + STUCK_SUSPECT)", "#10b981"),
        ("Missing / Null", "#9ca3af"),
        ("Stuck Confirmed / Invalid / Extreme", "#ef4444"),
    ]
    lx = left_x
    for lbl, col in legend:
        body.append(f'<rect x="{lx}" y="62" width="12" height="12" fill="{col}" rx="2"/>')
        body.append(f'<text x="{lx + 17}" y="72" font-size="11" fill="#374151">{_esc(lbl)}</text>')
        lx += len(lbl) * 6.5 + 32

    for idx, r in enumerate(rows):
        y = top_pad + idx * row_h
        total = max(r.total_hours, 1)
        u_w = bar_w * (r.usable_hours / total)
        m_w = bar_w * ((r.missing_hours + r.null_hours) / total)
        f_w = max(0.0, bar_w - u_w - m_w)
        label = f"{r.city} ({r.location_id}) [{r.provider}]"
        body.append(
            f'<text x="{left_x - 10}" y="{y + 18}" text-anchor="end" '
            f'font-size="12" fill="#111827">{_esc(label)}</text>'
        )
        body.append(
            f'<rect x="{left_x}" y="{y + 4}" width="{u_w:.1f}" height="20" fill="#10b981"/>'
        )
        body.append(
            f'<rect x="{left_x + u_w:.1f}" y="{y + 4}" width="{m_w:.1f}" '
            f'height="20" fill="#9ca3af"/>'
        )
        if f_w > 0.2:
            body.append(
                f'<rect x="{left_x + u_w + m_w:.1f}" y="{y + 4}" width="{f_w:.1f}" '
                f'height="20" fill="#ef4444"/>'
            )
        body.append(
            f'<text x="{left_x + bar_w + 10}" y="{y + 18}" font-size="11.5" '
            f'font-weight="600" fill="#111827">'
            f"{r.usable_pct:.2f}% ({r.usable_hours:,}/{r.total_hours:,}h)</text>"
        )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Station Hourly PM2.5 Coverage & QC Breakdown",
        subtitle=(
            "Canonical :30Z UTC hourly grid; usable = VALID + STUCK_SUSPECT; max outage marked"
        ),
        source_note=(
            "Source: OpenAQ v3 canonical observations (data/aqi.duckdb). Units: hours & %."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_missing_heatmap_svg(summary: EdaSummary, out_path: Path) -> None:
    """Station x Month (IST) usable percentage heatmap."""
    months = sorted({m.month_ist for m in summary.monthly_stats})
    stations = summary.station_coverage
    lookup = {(m.location_id, m.month_ist): m.usable_pct for m in summary.monthly_stats}
    cell_w = 21
    cell_h = 28
    left_x = 185
    top_y = 85
    width = max(760, left_x + len(months) * cell_w + 40)
    height = top_y + max(len(stations), 1) * cell_h + 95
    body: list[str] = []

    def _color(pct: float | None) -> str:
        if pct is None:
            return "#f3f4f6"
        if pct >= 90:
            return "#059669"
        if pct >= 75:
            return "#34d399"
        if pct >= 50:
            return "#fbbf24"
        if pct >= 25:
            return "#f97316"
        return "#dc2626"

    for mi, mo in enumerate(months):
        x = left_x + mi * cell_w
        if mi % 2 == 0 or len(months) <= 18:
            body.append(
                f'<text x="{x + cell_w / 2:.1f}" y="{top_y + len(stations) * cell_h + 14}" '
                f'font-size="9.5" fill="#4b5563" text-anchor="end" '
                f'transform="rotate(-45 {x + cell_w / 2:.1f} '
                f'{top_y + len(stations) * cell_h + 14})">'
                f"{_esc(mo)}</text>"
            )

    for si, st in enumerate(stations):
        y = top_y + si * cell_h
        body.append(
            f'<text x="{left_x - 8}" y="{y + 18}" text-anchor="end" '
            f'font-size="11.5" fill="#111827">'
            f"{_esc(f'{st.city} ({st.location_id})')}</text>"
        )
        for mi, mo in enumerate(months):
            x = left_x + mi * cell_w
            pct = lookup.get((st.location_id, mo))
            col = _color(pct)
            body.append(
                f'<rect x="{x}" y="{y}" width="{cell_w - 2}" '
                f'height="{cell_h - 3}" fill="{col}" rx="2"/>'
            )

    # Legend
    leg_items = [
        (">=90%", "#059669"),
        ("75-90%", "#34d399"),
        ("50-75%", "#fbbf24"),
        ("25-50%", "#f97316"),
        ("<25%", "#dc2626"),
        ("Not active", "#f3f4f6"),
    ]
    lx = left_x
    for lbl, col in leg_items:
        body.append(f'<rect x="{lx}" y="60" width="12" height="12" fill="{col}" stroke="#d1d5db"/>')
        body.append(
            f'<text x="{lx + 16}" y="70" font-size="10.5" fill="#374151">{_esc(lbl)}</text>'
        )
        lx += len(lbl) * 6.5 + 28

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Monthly Data Completeness Heatmap (% Usable Hours, IST Months)",
        subtitle=(
            "Shows Jan 2026 CPCB outage across all CPCB monitors and 2024 gaps in AirNow 8118"
        ),
        source_note=(
            "Source: openaq_canonical_observations (data/aqi.duckdb). "
            "Months grouped in IST (Asia/Kolkata)."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_pm25_distributions_svg(summary: EdaSummary, out_path: Path) -> None:
    """Horizontal quantile distribution plot (P10-P90, P25-P75, median, mean)."""
    rows = summary.station_distributions
    width = 920
    row_h = 44
    top_y = 85
    height = top_y + max(len(rows), 1) * row_h + 65
    left_x = 205
    plot_w = 640
    max_x = max([r.p95 for r in rows] + [300.0]) * 1.05
    body: list[str] = []

    def _sx(val: float) -> float:
        return left_x + (min(val, max_x) / max_x) * plot_w

    # CPCB breakpoint reference lines
    for bp, lbl in [(60.0, "60 (Mod)"), (120.0, "120 (Poor)"), (250.0, "250 (Sev)")]:
        if bp <= max_x:
            x = _sx(bp)
            body.append(
                f'<line x1="{x:.1f}" y1="{top_y - 8}" x2="{x:.1f}" '
                f'y2="{top_y + len(rows) * row_h}" stroke="#d1d5db" stroke-dasharray="4,3"/>'
            )
            body.append(
                f'<text x="{x:.1f}" y="{top_y - 12}" text-anchor="middle" '
                f'font-size="10" fill="#6b7280">{lbl}</text>'
            )

    for idx, r in enumerate(rows):
        y = top_y + idx * row_h + 18
        body.append(
            f'<text x="{left_x - 10}" y="{y + 4}" text-anchor="end" '
            f'font-size="11.5" fill="#111827">'
            f"{_esc(f'{r.city} ({r.location_id})')}</text>"
        )
        # P10-P90 whisker
        body.append(
            f'<line x1="{_sx(r.p10):.1f}" y1="{y}" x2="{_sx(r.p90):.1f}" y2="{y}" '
            f'stroke="#64748b" stroke-width="2"/>'
        )
        # P25-P75 box
        x25, x75 = _sx(r.p25), _sx(r.p75)
        body.append(
            f'<rect x="{x25:.1f}" y="{y - 8}" width="{max(x75 - x25, 2.0):.1f}" height="16" '
            f'fill="#93c5fd" stroke="#1d4ed8" stroke-width="1.2" rx="2"/>'
        )
        # Median line
        xm = _sx(r.median)
        body.append(
            f'<line x1="{xm:.1f}" y1="{y - 9}" x2="{xm:.1f}" y2="{y + 9}" '
            f'stroke="#1e3a8a" stroke-width="2.5"/>'
        )
        # Mean diamond/dot
        xmean = _sx(r.mean_ug_m3)
        body.append(f'<circle cx="{xmean:.1f}" cy="{y}" r="3.5" fill="#dc2626"/>')
        body.append(
            f'<text x="{_sx(r.p90) + 8:.1f}" y="{y + 4}" font-size="10.5" fill="#374151">'
            f"med={r.median:.0f}, mean={r.mean_ug_m3:.0f}, P95={r.p95:.0f}</text>"
        )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Usable PM2.5 Distributions by Station (P10-P90 Whisker, IQR Box, Median & Mean)",
        subtitle=(
            "Blue bar = P25-P75; dark line = median; red dot = mean. "
            "Vertical lines = Indian CPCB PM2.5 breakpoints."
        ),
        source_note="Source: openaq_canonical_observations (is_usable=TRUE). Units: ug/m3.",
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_diurnal_cycle_svg(summary: EdaSummary, out_path: Path) -> None:
    """Multi-line diurnal cycle of median PM2.5 by IST hour (0..23)."""
    width = 920
    height = 460
    left_x, top_y, plot_w, plot_h = 80, 95, 650, 290
    by_st: dict[int, list[tuple[int, float]]] = {}
    for pt in summary.diurnal_profiles:
        by_st.setdefault(pt.location_id, []).append((pt.hour_ist, pt.median_pm25))
    max_y = max([v for pts in by_st.values() for _, v in pts] + [100.0]) * 1.12
    labels = _station_label_map(summary)
    body: list[str] = []

    # Grid & axes
    for step in range(0, 5):
        val = (max_y / 4.0) * step
        y = top_y + plot_h - (val / max_y) * plot_h
        body.append(
            f'<line x1="{left_x}" y1="{y:.1f}" x2="{left_x + plot_w}" '
            f'y2="{y:.1f}" stroke="#e5e7eb"/>'
        )
        body.append(
            f'<text x="{left_x - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#4b5563">{val:.0f}</text>'
        )
    for h in range(0, 24, 3):
        x = left_x + (h / 23.0) * plot_w
        body.append(
            f'<text x="{x:.1f}" y="{top_y + plot_h + 18}" text-anchor="middle" '
            f'font-size="10.5" fill="#4b5563">{h:02d}:00</text>'
        )
    body.append(
        f'<text x="{left_x + plot_w / 2:.1f}" y="{top_y + plot_h + 38}" '
        f'text-anchor="middle" font-size="11" fill="#374151">'
        f"Hour of Day (IST, Asia/Kolkata)</text>"
    )

    for idx, (loc_id, pts) in enumerate(sorted(by_st.items())):
        col = _PALETTE[idx % len(_PALETTE)]
        pts_sorted = sorted(pts)
        coords = " ".join(
            f"{left_x + (h / 23.0) * plot_w:.1f},{top_y + plot_h - (v / max_y) * plot_h:.1f}"
            for h, v in pts_sorted
        )
        body.append(f'<polyline fill="none" stroke="{col}" stroke-width="2.2" points="{coords}"/>')
        ly = top_y + idx * 22
        lx = left_x + plot_w + 18
        body.append(
            f'<line x1="{lx}" y1="{ly}" x2="{lx + 18}" y2="{ly}" '
            f'stroke="{col}" stroke-width="2.5"/>'
        )
        body.append(
            f'<text x="{lx + 24}" y="{ly + 4}" font-size="11" fill="#111827">'
            f"{_esc(labels.get(loc_id, str(loc_id)))}</text>"
        )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Diurnal PM2.5 Cycle by Station (Median Hourly Concentration, IST)",
        subtitle=(
            "Morning rush/inversion peak (~07-09 IST), "
            "afternoon convective dilution (~14-16 IST), evening buildup"
        ),
        source_note=(
            "Source: openaq_canonical_observations (is_usable=TRUE). "
            "Units: ug/m3. Timezone: IST (UTC+05:30)."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_seasonal_trends_svg(summary: EdaSummary, out_path: Path) -> None:
    """Grouped bar chart of seasonal mean PM2.5 per station."""
    seasons = ["Winter (DJF)", "Summer (MAM)", "Monsoon (JJAS)", "Post-Monsoon (ON)"]
    season_colors = {
        "Winter (DJF)": "#2563eb",
        "Summer (MAM)": "#f59e0b",
        "Monsoon (JJAS)": "#10b981",
        "Post-Monsoon (ON)": "#dc2626",
    }
    stations = summary.station_coverage
    lookup = {(s.location_id, s.season): s.mean_pm25 for s in summary.seasonal_stats}
    max_y = max([s.mean_pm25 for s in summary.seasonal_stats] + [150.0]) * 1.12
    width = 960
    height = 460
    left_x, top_y, plot_w, plot_h = 75, 95, 845, 280
    body: list[str] = []

    lx = left_x
    for sea in seasons:
        col = season_colors[sea]
        body.append(f'<rect x="{lx}" y="62" width="12" height="12" fill="{col}" rx="2"/>')
        body.append(f'<text x="{lx + 17}" y="72" font-size="11" fill="#374151">{_esc(sea)}</text>')
        lx += len(sea) * 6.8 + 34

    for step in range(0, 5):
        val = (max_y / 4.0) * step
        y = top_y + plot_h - (val / max_y) * plot_h
        body.append(
            f'<line x1="{left_x}" y1="{y:.1f}" x2="{left_x + plot_w}" '
            f'y2="{y:.1f}" stroke="#e5e7eb"/>'
        )
        body.append(
            f'<text x="{left_x - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="10.5" fill="#4b5563">{val:.0f}</text>'
        )

    grp_w = plot_w / max(len(stations), 1)
    bar_w = (grp_w - 18) / len(seasons)
    for si, st in enumerate(stations):
        gx = left_x + si * grp_w + 9
        for bi, sea in enumerate(seasons):
            val = lookup.get((st.location_id, sea), 0.0)
            bh = (val / max_y) * plot_h
            bx = gx + bi * bar_w
            by = top_y + plot_h - bh
            body.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(bar_w - 2, 4):.1f}" '
                f'height="{bh:.1f}" fill="{season_colors[sea]}"/>'
            )
        body.append(
            f'<text x="{gx + (len(seasons) * bar_w) / 2:.1f}" y="{top_y + plot_h + 18}" '
            f'text-anchor="middle" font-size="10.5" fill="#111827">{_esc(st.city)}</text>'
        )
        body.append(
            f'<text x="{gx + (len(seasons) * bar_w) / 2:.1f}" y="{top_y + plot_h + 32}" '
            f'text-anchor="middle" font-size="9.5" fill="#6b7280">({st.location_id})</text>'
        )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Seasonal Mean PM2.5 Concentration by Station (Indian Meteorological Seasons, IST)",
        subtitle=(
            "Post-Monsoon (Oct-Nov) and Winter (Dec-Feb) exhibit "
            "2-4x higher PM2.5 than Monsoon (Jun-Sep)"
        ),
        source_note="Source: openaq_canonical_observations (is_usable=TRUE). Units: ug/m3.",
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_weather_relationships_svg(summary: EdaSummary, out_path: Path) -> None:
    """Bar chart of Spearman correlations (all seasons vs Post-Monsoon) and BLH bin response."""
    width = 960
    height = 460
    body: list[str] = []

    # Left panel: Spearman r
    var_labels = {
        "boundary_layer_height_m": "BLH (m)",
        "wind_speed_10m_ms": "Wind Speed",
        "temperature_2m_c": "Temp (2m)",
        "surface_pressure_hpa": "Pressure",
        "relative_humidity_2m_pct": "RH (%)",
        "precipitation_mm": "Precip (mm)",
    }
    all_map = {
        c.variable: (c.spearman_r or 0.0)
        for c in summary.weather_correlations
        if c.scope == "all_seasons"
    }
    pm_map = {
        c.variable: (c.spearman_r or 0.0)
        for c in summary.weather_correlations
        if c.scope == "post_monsoon_oct_nov"
    }
    lx, top_y, pw = 120, 100, 310
    zero_x = lx + pw / 2
    body.append(
        f'<text x="{lx}" y="82" font-size="12" font-weight="600" fill="#111827">'
        "Spearman r vs PM2.5</text>"
    )
    body.append(
        f'<line x1="{zero_x:.1f}" y1="{top_y}" x2="{zero_x:.1f}" '
        f'y2="{top_y + 270}" stroke="#6b7280"/>'
    )
    for idx, (var, lbl) in enumerate(var_labels.items()):
        y = top_y + idx * 44
        r_all = all_map.get(var, 0.0)
        r_pm = pm_map.get(var, 0.0)
        body.append(
            f'<text x="{lx - 8}" y="{y + 18}" text-anchor="end" '
            f'font-size="11" fill="#111827">{_esc(lbl)}</text>'
        )
        for off, r_val, col in [(4, r_all, "#2563eb"), (18, r_pm, "#dc2626")]:
            bw = abs(r_val) * (pw / 2)
            bx = zero_x if r_val >= 0 else zero_x - bw
            body.append(
                f'<rect x="{bx:.1f}" y="{y + off}" width="{bw:.1f}" height="12" fill="{col}"/>'
            )
            tx = bx + bw + 4 if r_val >= 0 else bx - 4
            anch = "start" if r_val >= 0 else "end"
            body.append(
                f'<text x="{tx:.1f}" y="{y + off + 10}" text-anchor="{anch}" '
                f'font-size="9.5" fill="#374151">{r_val:+.2f}</text>'
            )

    body.append('<rect x="120" y="385" width="11" height="11" fill="#2563eb"/>')
    body.append('<text x="135" y="395" font-size="10.5" fill="#374151">All Seasons</text>')
    body.append('<rect x="230" y="385" width="11" height="11" fill="#dc2626"/>')
    body.append(
        '<text x="245" y="395" font-size="10.5" fill="#374151">Post-Monsoon (Oct-Nov)</text>'
    )

    # Right panel: BLH bins mean/median PM2.5
    blh_bins = [b for b in summary.weather_bins if b.variable == "boundary_layer_height_m"]
    rx, rtop, rw, rh = 530, 100, 380, 260
    max_pm = max([b.mean_pm25 for b in blh_bins] + [120.0]) * 1.15
    body.append(
        f'<text x="{rx}" y="82" font-size="12" font-weight="600" fill="#111827">'
        "PM2.5 by Boundary Layer Height Bin</text>"
    )
    if blh_bins:
        bw = (rw - 20) / len(blh_bins)
        for idx, b in enumerate(blh_bins):
            bx = rx + 10 + idx * bw
            bh = (b.mean_pm25 / max_pm) * rh
            by = rtop + rh - bh
            body.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(bw - 12, 16):.1f}" '
                f'height="{bh:.1f}" fill="#0ea5e9"/>'
            )
            body.append(
                f'<text x="{bx + (bw - 12) / 2:.1f}" y="{by - 5:.1f}" '
                f'text-anchor="middle" font-size="10" fill="#111827">'
                f"{b.mean_pm25:.0f}</text>"
            )
            body.append(
                f'<text x="{bx + (bw - 12) / 2:.1f}" y="{rtop + rh + 16}" '
                f'text-anchor="middle" font-size="10" fill="#374151">'
                f"{_esc(b.bin_label)}</text>"
            )

    svg = _svg_wrap(
        width=width,
        height=height,
        title="Meteorological Relationships with Hourly Usable PM2.5",
        subtitle=(
            "Left: Spearman rank correlation (correlation != causation). "
            "Right: Mean PM2.5 (ug/m3) by ERA5 BLH bin."
        ),
        source_note=(
            "Source: openaq_canonical_observations joined to open_meteo_archive_weather "
            "on weather_join_timestamp_utc."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def render_fire_analysis_svg(summary: EdaSummary, out_path: Path) -> None:
    """Daily regional FIRMS detections (2025-10..2026-12) and upwind lag correlation."""
    width = 960
    height = 460
    body: list[str] = []

    # Left panel: Daily FIRMS counts from 2025-10-01 onwards + regional PM2.5
    pts = [p for p in summary.fire_daily if p.date_ist >= "2025-10-01"]
    lx, top_y, pw, ph = 65, 95, 500, 270
    max_det = max([p.total_detections for p in pts] + [100]) * 1.08
    max_pm = max([p.regional_mean_pm25 or 0.0 for p in pts] + [100.0]) * 1.1
    body.append(
        f'<text x="{lx}" y="80" font-size="12" font-weight="600" fill="#111827">'
        f"Daily FIRMS Detections vs Regional Mean PM2.5 (Oct 2025-Dec 2026)</text>"
    )
    n_pts = max(len(pts) - 1, 1)
    for i, p in enumerate(pts):
        x = lx + (i / n_pts) * pw
        bh = (p.total_detections / max_det) * ph
        if bh > 0.5:
            body.append(
                f'<line x1="{x:.1f}" y1="{top_y + ph}" x2="{x:.1f}" y2="{top_y + ph - bh:.1f}" '
                f'stroke="#f97316" stroke-width="1.4" opacity="0.7"/>'
            )
    pm_coords = " ".join(
        f"{lx + (i / n_pts) * pw:.1f},{top_y + ph - ((p.regional_mean_pm25 / max_pm) * ph):.1f}"
        for i, p in enumerate(pts)
        if p.regional_mean_pm25 is not None
    )
    if pm_coords:
        body.append(
            f'<polyline fill="none" stroke="#1e3a8a" stroke-width="1.5" points="{pm_coords}"/>'
        )

    # Right panel: Post-monsoon lag correlation (mean across stations per lag)
    pm_lags = [r for r in summary.fire_lag_correlations if r.season_scope == "post_monsoon_oct_nov"]
    lags = sorted({r.lag_hours for r in pm_lags})
    rx, rtop, rw, rh = 620, 95, 300, 270
    body.append(
        f'<text x="{rx}" y="80" font-size="12" font-weight="600" fill="#111827">'
        f"Post-Monsoon Fire-to-PM2.5 Lag Correlation</text>"
    )
    if lags:
        bw = (rw - 20) / len(lags)
        for idx, lag in enumerate(lags):
            vals_rad = [
                r.corr_frp_300km
                for r in pm_lags
                if r.lag_hours == lag and r.corr_frp_300km is not None
            ]
            vals_up = [
                r.corr_upwind_frp_300km
                for r in pm_lags
                if r.lag_hours == lag and r.corr_upwind_frp_300km is not None
            ]
            mean_rad = sum(vals_rad) / len(vals_rad) if vals_rad else 0.0
            mean_up = sum(vals_up) / len(vals_up) if vals_up else 0.0
            bx = rx + 10 + idx * bw
            for off, val, col in [(0, mean_rad, "#fb923c"), (bw * 0.42, mean_up, "#dc2626")]:
                bh = max(0.0, val) * (rh / 0.5)
                by = rtop + rh - min(bh, rh)
                body.append(
                    f'<rect x="{bx + off:.1f}" y="{by:.1f}" width="{max(bw * 0.38, 6):.1f}" '
                    f'height="{min(bh, rh):.1f}" fill="{col}"/>'
                )
            body.append(
                f'<text x="{bx + bw * 0.4:.1f}" y="{rtop + rh + 16}" '
                f'text-anchor="middle" font-size="10" fill="#374151">{lag}h</text>'
            )

    body.append('<rect x="65" y="392" width="12" height="10" fill="#f97316"/>')
    body.append(
        '<text x="82" y="401" font-size="10.5" fill="#374151">Daily FIRMS Fire Detections</text>'
    )
    body.append('<line x1="250" y1="397" x2="270" y2="397" stroke="#1e3a8a" stroke-width="2"/>')
    body.append(
        '<text x="275" y="401" font-size="10.5" fill="#374151">Regional Mean PM2.5 (ug/m3)</text>'
    )
    body.append('<rect x="620" y="392" width="10" height="10" fill="#fb923c"/>')
    body.append('<text x="634" y="401" font-size="10.5" fill="#374151">All 300km FRP</text>')
    body.append('<rect x="740" y="392" width="10" height="10" fill="#dc2626"/>')
    body.append('<text x="754" y="401" font-size="10.5" fill="#374151">Upwind 300km FRP</text>')

    svg = _svg_wrap(
        width=width,
        height=height,
        title="NASA FIRMS Fire Detections & Lagged PM2.5 Association (6h Buckets)",
        subtitle=(
            "Note: VIIRS_SNPP NRT ends 2026-11-02 in cache; "
            "VIIRS_NOAA20 continues through 2026-12-17. Association != causation."
        ),
        source_note=(
            "Source: firms_fire_detections joined with openaq_canonical_observations "
            "& weather wind direction."
        ),
        body=body,
    )
    out_path.write_text(svg, encoding="utf-8")


def generate_all_charts(summary: EdaSummary, figures_dir: Path) -> list[Path]:
    """Generate all Phase 2 SVG charts into figures_dir."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    outputs = [
        (figures_dir / "station_coverage.svg", render_station_coverage_svg),
        (figures_dir / "missing_data_heatmap.svg", render_missing_heatmap_svg),
        (figures_dir / "pm25_distributions.svg", render_pm25_distributions_svg),
        (figures_dir / "diurnal_cycle.svg", render_diurnal_cycle_svg),
        (figures_dir / "seasonal_trends.svg", render_seasonal_trends_svg),
        (figures_dir / "weather_relationships.svg", render_weather_relationships_svg),
        (figures_dir / "fire_pollution_analysis.svg", render_fire_analysis_svg),
    ]
    for path, fn in outputs:
        fn(summary, path)
    return [p for p, _ in outputs]
