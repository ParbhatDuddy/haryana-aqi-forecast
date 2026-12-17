"""Markdown and JSON report generator for Phase 2 EDA."""

from __future__ import annotations

import json
from pathlib import Path

from haryana_aqi.config import StationsConfig
from haryana_aqi.eda.analysis import EdaSummary, run_eda_analysis
from haryana_aqi.eda.charts import generate_all_charts


def render_eda_markdown(summary: EdaSummary) -> str:
    """Render the full Phase 2 EDA report from computed EdaSummary metrics."""
    lines: list[str] = []
    lines.append("# Phase 2 — Exploratory Data Analysis (EDA) Report")
    lines.append("")
    lines.append(f"Generated (UTC): `{summary.generated_at_utc}`  ")
    lines.append(
        "Informational portfolio analysis of historical PM2.5, meteorology, CAMS, and NASA FIRMS "
        "data stored in `data/aqi.duckdb` (not an official AQI source)."
    )
    lines.append("")

    # Step 2: Data Quality & Coverage
    lines.append("## 1. Data Quality and Coverage Analysis")
    lines.append("")
    lines.append("### 1.1 Station-Wise Hourly Coverage & QC Summary")
    lines.append("")
    lines.append(
        "| ID | City | Provider | Role | Span (IST) | Total h | Usable h | Usable % | "
        "Missing | Null | Stuck Conf | Invalid | Max Outage (h) |"
    )
    lines.append("|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for s in summary.station_coverage:
        lines.append(
            f"| {s.location_id} | {s.city} | {s.provider} | {s.role} | "
            f"{s.min_ts_ist[:10]} to {s.max_ts_ist[:10]} | {s.total_hours:,} | "
            f"{s.usable_hours:,} | "
            f"{s.usable_pct:.2f}% | {s.missing_hours:,} | {s.null_hours:,} | "
            f"{s.stuck_confirmed_hours:,} | {s.invalid_hours + s.extreme_unresolved_hours:,} | "
            f"{s.max_outage_hours:,} |"
        )
    lines.append("")
    lines.append("![Station Coverage](figures/station_coverage.svg)")
    lines.append("")
    lines.append("![Missing Data Heatmap](figures/missing_data_heatmap.svg)")
    lines.append("")

    lines.append("### 1.2 OpenAQ Raw vs Canonical Consistency")
    lines.append("")
    lines.append(
        "| ID | City | Raw Total | Raw `:30Z` | Raw `:00Z` | Stuck Suspect (kept usable) |"
    )
    lines.append("|---:|---|---:|---:|---:|---:|")
    for s in summary.station_coverage:
        lines.append(
            f"| {s.location_id} | {s.city} | {s.raw_total_rows:,} | {s.raw_30z_rows:,} | "
            f"{s.raw_00z_rows:,} | {s.stuck_suspect_hours:,} |"
        )
    lines.append("")

    lines.append("### 1.3 Auxiliary Pollutants, Weather, CAMS & FIRMS Coverage")
    lines.append("")
    lines.append(
        "Auxiliary OpenAQ pollutants (`no2`, `pm10`) are available on the 7 CPCB stations "
        "(AirNow `8118` is PM2.5-only):"
    )
    lines.append("")
    lines.append("| Location ID | Parameter | Total Rows | Usable Rows | Usable % |")
    lines.append("|---:|---|---:|---:|---:|")
    for a in summary.aux_coverage:
        lines.append(
            f"| {a.location_id} | {a.parameter} | {a.total_rows:,} | "
            f"{a.usable_rows:,} | {a.usable_pct:.2f}% |"
        )
    lines.append("")

    for wc in summary.weather_cams_coverage:
        nulls = ", ".join(f"{k}={v}" for k, v in wc.null_summary.items())
        lines.append(
            f"- **{wc.dataset}**: {wc.location_count} stations, {wc.total_rows:,} rows, "
            f"span `{wc.min_ts_utc}` to `{wc.max_ts_utc}`, nulls: `{nulls}`."
        )
    lines.append("")
    lines.append(
        "| FIRMS Tier | Satellite | Detections | Matched NRT | Min Acq (UTC) | "
        "Max Acq (UTC) | Active Days | Mean FRP (MW) | Max FRP (MW) |"
    )
    lines.append("|---|---|---:|---:|---|---|---:|---:|---:|")
    for f in summary.firms_coverage:
        lines.append(
            f"| {f.product_tier} | {f.satellite} | {f.total_rows:,} | "
            f"{f.matched_nrt_rows:,} | {f.min_acq_utc} | {f.max_acq_utc} | "
            f"{f.active_days:,} | {f.mean_frp_mw:.2f} | {f.max_frp_mw:.2f} |"
        )
    lines.append("")

    # Step 3: Temporal PM2.5 Analysis
    lines.append("## 2. Temporal PM2.5 Analysis (Usable Observations Only)")
    lines.append("")
    lines.append("### 2.1 Station-Wise PM2.5 Distributions (`ug/m3`)")
    lines.append("")
    lines.append(
        "| ID | City | n (usable) | Mean | Std | P10 | P25 | Median | "
        "P75 | P90 | P95 | P99 | Max | Hours >=250 |"
    )
    lines.append("|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for d in summary.station_distributions:
        lines.append(
            f"| {d.location_id} | {d.city} | {d.n_usable:,} | {d.mean_ug_m3:.1f} | "
            f"{d.std_ug_m3:.1f} | {d.p10:.1f} | {d.p25:.1f} | {d.median:.1f} | {d.p75:.1f} | "
            f"{d.p90:.1f} | {d.p95:.1f} | {d.p99:.1f} | {d.max_ug_m3:.1f} | "
            f"{d.severe_hours_ge_250:,} |"
        )
    lines.append("")
    lines.append("![PM2.5 Distributions](figures/pm25_distributions.svg)")
    lines.append("")
    lines.append("![Diurnal Cycle](figures/diurnal_cycle.svg)")
    lines.append("")
    lines.append("![Seasonal Trends](figures/seasonal_trends.svg)")
    lines.append("")

    lines.append("### 2.2 Seasonal Breakdown (`ug/m3`)")
    lines.append("")
    lines.append("| ID | Season | n (usable) | Mean | Median | P90 | Hours >=250 |")
    lines.append("|---:|---|---:|---:|---:|---:|---:|")
    for se in summary.seasonal_stats:
        lines.append(
            f"| {se.location_id} | {se.season} | {se.n_usable:,} | {se.mean_pm25:.1f} | "
            f"{se.median_pm25:.1f} | {se.p90_pm25:.1f} | {se.severe_hours_ge_250:,} |"
        )
    lines.append("")

    lines.append("### 2.3 Top Extreme Daily Episodes (>=12 usable hours)")
    lines.append("")
    lines.append("| ID | City | Date (IST) | Usable h | Daily Mean | Daily Max | Hours >=250 |")
    lines.append("|---:|---|---|---:|---:|---:|---:|")
    for ep in summary.top_extreme_episodes[:15]:
        lines.append(
            f"| {ep.location_id} | {ep.city} | {ep.date_ist} | {ep.usable_hours} | "
            f"{ep.daily_mean_pm25:.1f} | {ep.daily_max_pm25:.1f} | {ep.hours_ge_250} |"
        )
    lines.append("")

    # Cross-station correlation
    lines.append("### 2.4 Inter-Station Hourly PM2.5 Pearson Correlation")
    lines.append("")
    ids = [s.location_id for s in summary.station_coverage]
    pair_map = {(p.loc_a, p.loc_b): p.pearson_r for p in summary.station_pair_correlations}
    for p in summary.station_pair_correlations:
        pair_map[(p.loc_b, p.loc_a)] = p.pearson_r
    lines.append("| Station | " + " | ".join(str(i) for i in ids) + " |")
    lines.append("|---:|" + "|".join("---:" for _ in ids) + "|")
    for i in ids:
        vals = [
            f"{pair_map[(i, j)]:.2f}" if pair_map.get((i, j)) is not None else "NA" for j in ids
        ]
        lines.append(f"| {i} | " + " | ".join(vals) + " |")
    lines.append("")

    # Step 4: Meteorological Relationships
    lines.append("## 3. Meteorological Relationships & CAMS Baseline Agreement")
    lines.append("")
    lines.append(
        "> **Caution:** Correlations below measure statistical association, not causal effect."
    )
    lines.append("")
    lines.append("| Scope | Variable | n | Pearson r | Spearman r |")
    lines.append("|---|---|---:|---:|---:|")
    for c in summary.weather_correlations:
        if c.scope in {"all_seasons", "post_monsoon_oct_nov", "winter_dec_feb"}:
            pr = f"{c.pearson_r:+.3f}" if c.pearson_r is not None else "NA"
            sr = f"{c.spearman_r:+.3f}" if c.spearman_r is not None else "NA"
            lines.append(f"| {c.scope} | {c.variable} | {c.n_obs:,} | {pr} | {sr} |")
    lines.append("")
    lines.append("![Weather Relationships](figures/weather_relationships.svg)")
    lines.append("")

    lines.append("### 3.1 Nonlinear Binned Profiles (BLH, Wind Speed, Wind Sector)")
    lines.append("")
    lines.append("| Variable | Bin | n | Mean PM2.5 | Median PM2.5 | P90 PM2.5 |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for b in summary.weather_bins:
        lines.append(
            f"| {b.variable} | {b.bin_label} | {b.n_obs:,} | {b.mean_pm25:.1f} | "
            f"{b.median_pm25:.1f} | {b.p90_pm25:.1f} |"
        )
    lines.append("")

    cs = summary.cams_vs_obs_summary
    lines.append("### 3.2 Open-Meteo CAMS PM2.5 vs Ground Observations")
    lines.append("")
    lines.append(
        f"- Matched pairs (`n={cs.get('n_obs', 0):,}`): "
        f"Observed mean = `{cs.get('obs_mean_ug_m3', 0.0):.2f} ug/m3`, "
        f"CAMS mean = `{cs.get('cams_mean_ug_m3', 0.0):.2f} ug/m3`, "
        f"MAE = `{cs.get('cams_mae_ug_m3', 0.0):.2f} ug/m3`, "
        f"RMSE = `{cs.get('cams_rmse_ug_m3', 0.0):.2f} ug/m3`, "
        f"Pearson r = `{cs.get('cams_pearson_r')}`."
    )
    lines.append("")

    # Step 5: Fire & Pollution Analysis
    lines.append("## 4. NASA FIRMS Fire & Pollution Analysis")
    lines.append("")
    lines.append(
        "> **Satellite Coverage Limitation:** In the downloaded FIRMS cache, "
        "`VIIRS_SNPP` (`N`) NRT detections stop after `2026-11-02`, whereas `VIIRS_NOAA20` "
        "(`N20`) continues through `2026-12-17`. Additionally, satellite overpasses are "
        "daytime/nighttime snapshots subject to cloud cover, and association with downwind "
        "PM2.5 does not establish standalone causation."
    )
    lines.append("")
    lines.append("![Fire Pollution Analysis](figures/fire_pollution_analysis.svg)")
    lines.append("")
    lines.append(
        "### 4.1 Post-Monsoon (Oct-Nov) Lagged Fire-to-PM2.5 Correlation (`<=300 km`, 6h Buckets)"
    )
    lines.append("")
    lines.append(
        "| ID | City | Lag (h) | n (6h) | r (Count 300km) | r (FRP 300km) | "
        "r (Upwind Count) | r (Upwind FRP) |"
    )
    lines.append("|---:|---|---:|---:|---:|---:|---:|---:|")
    for fl in summary.fire_lag_correlations:
        if fl.season_scope == "post_monsoon_oct_nov" and fl.lag_hours in {0, 24, 48, 72}:
            c1 = f"{fl.corr_count_300km:+.3f}" if fl.corr_count_300km is not None else "NA"
            c2 = f"{fl.corr_frp_300km:+.3f}" if fl.corr_frp_300km is not None else "NA"
            c3 = (
                f"{fl.corr_upwind_count_300km:+.3f}"
                if fl.corr_upwind_count_300km is not None
                else "NA"
            )
            c4 = (
                f"{fl.corr_upwind_frp_300km:+.3f}" if fl.corr_upwind_frp_300km is not None else "NA"
            )
            lines.append(
                f"| {fl.location_id} | {fl.city} | {fl.lag_hours} | {fl.n_obs:,} | "
                f"{c1} | {c2} | {c3} | {c4} |"
            )
    lines.append("")

    # Step 7: Forecasting Readiness Assessment
    lines.append("## 5. Forecasting Readiness Assessment")
    lines.append("")
    lines.append("### 5.1 Station Selection & Target Filtering")
    lines.append(
        "- **Core Target Stations (7 CPCB monitors):** `10921` (Gurugram Gwal Pahari), "
        "`3410004` (Gurugram Panchgaon), `10485` (Narela Delhi), `233415` (Chandigarh), "
        "`10910` (Karnal), `6963` (Jind), and `6972` (Ballabgarh). All 7 achieve `84.21%` to "
        "`91.49%` usable coverage, preserve `:30Z` native alignment, and include two Oct-Nov "
        "stubble seasons (2025 & 2026)."
    )
    lines.append(
        "- **Supporting Historical Station (`8118`, New Delhi AirNow):** Retain only as a "
        "supporting historical reference (`3.0y`, integer-rounded, PM2.5-only, raw `:00Z` "
        "excluded from canonical `:30Z` grid), not as a primary CPCB target."
    )
    lines.append(
        "- **Target Variable & Masking:** Forecast `pm25_clean` (`ug/m3`) only where "
        "`is_usable = TRUE`; never forward-fill or interpolate missing hours or the Jan 2026 "
        "CPCB outage."
    )
    lines.append("")
    lines.append("### 5.2 Candidate Phase 3 Features")
    lines.append(
        "- **Target Lags & Rolling Stats:** `pm25_clean` at lags `1, 2, 3, 6, 12, 24, 48, 168 h` "
        "plus rolling mean/std/max with explicit missingness indicators (`pct_usable_last_24h`)."
    )
    lines.append(
        "- **Calendar (IST):** Cyclical hour-of-day (`sin/cos` of IST hour), day-of-week, and "
        "month/season."
    )
    lines.append(
        "- **Meteorology (`weather_join_timestamp_utc`):** `boundary_layer_height_m`, "
        "`wind_speed_10m_ms`, `u/v` wind components, `temperature_2m_c`, "
        "`relative_humidity_2m_pct`, `surface_pressure_hpa`, `precipitation_mm`."
    )
    lines.append(
        "- **Spatial Neighbors & Auxiliary:** Neighbor station `pm25_clean` (respecting "
        "issue-time availability) and CAMS `pm2_5_ug_m3`."
    )
    lines.append(
        "- **FIRMS Fire Features:** `VIIRS_NOAA20` (and combined SP/NRT where active) radial & "
        "upwind-sector fire counts and FRP in `0-150 km` and `150-300 km` bands over "
        "`24h/48h/72h`."
    )
    lines.append("")
    lines.append("### 5.3 Leakage Risks, Validation & Limitations")
    lines.append(
        "- **Leakage Risks:** (1) Using ERA5 archive weather for `t+1..t+72` during training "
        "approximates future NWP forecasts (document and test sensitivity); (2) neighbor-station "
        "values and FIRMS detections must be strictly `<= issue_time_utc`; (3) never compute "
        "normalization/imputation statistics across train/test splits."
    )
    lines.append(
        "- **Temporal Validation:** Use expanding-window rolling-origin backtesting (no random "
        "shuffling), evaluating separately across Post-Monsoon (Oct-Nov), Winter (DJF), and "
        "full-year horizons `h=1..72`."
    )
    lines.append(
        "- **Readiness Verdict:** **Ready for Phase 3.** Although the newer HSPCB stations "
        "(`10910`, `6963`, `6972`) have ~1.2 years rather than 2 full years of history, they "
        "cover two complete Oct-Nov stubble seasons and one full annual cycle, which is "
        "sufficient for honest multi-horizon forecasting with explicit uncertainty intervals "
        "and documented generalization limits."
    )
    lines.append("")
    return "\n".join(lines)


def generate_phase2_artifacts(
    db_path: Path,
    stations_cfg: StationsConfig,
    reports_dir: Path,
) -> tuple[EdaSummary, Path, Path, list[Path]]:
    """Run EDA, write JSON summary, SVG figures, and Markdown report."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    figures_dir = reports_dir / "figures"

    summary = run_eda_analysis(db_path=db_path, stations_cfg=stations_cfg)
    chart_paths = generate_all_charts(summary=summary, figures_dir=figures_dir)

    json_path = reports_dir / "eda_summary.json"
    json_path.write_text(json.dumps(summary.to_dict(), indent=2), encoding="utf-8")

    md_path = reports_dir / "eda_report.md"
    md_path.write_text(render_eda_markdown(summary), encoding="utf-8")
    return summary, md_path, json_path, chart_paths
