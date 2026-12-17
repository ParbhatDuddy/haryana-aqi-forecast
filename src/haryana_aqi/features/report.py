"""Feature documentation and leakage audit report generator for Phase 3."""

from __future__ import annotations

import json
from pathlib import Path

from haryana_aqi.config import StationsConfig
from haryana_aqi.features.pipeline import build_feature_dataset
from haryana_aqi.features.schemas import FEATURE_SCHEMA, FeatureBuildSummary


def render_leakage_audit_markdown(summary: FeatureBuildSummary) -> str:
    """Render docs/leakage_audit.md documenting Phase 3 point-in-time safeguards."""
    lines = [
        "# Phase 3 — Point-in-Time Leakage Audit",
        "",
        f"Generated (UTC): `{summary.generated_at_utc}`  ",
        "Applies to: `data/features/pm25_features.parquet` (Phase 3 feature dataset).",
        "",
        "## 1. Point-in-Time Cutoff (`issue_time_utc`)",
        "- Every training row is uniquely keyed by `(location_id, issue_time_utc, horizon_hours)`.",
        "- All target PM2.5 lags (`0h..168h`), rolling statistics (`24h`, `168h`), and spatial "
        "neighbor features use only `openaq_canonical_observations` with "
        "`canonical_timestamp_utc <= issue_time_utc` and `is_usable = TRUE`.",
        "- `target_pm25_clean` at `target_time_utc = issue_time_utc + horizon_hours` is strictly a "
        "label and never enters any lag, rolling, or spatial feature.",
        "- AirNow `8118` is excluded from target rows and used strictly as a supporting spatial "
        "feature (`supporting_8118_pm25_0h`) at `<= issue_time_utc`.",
        "",
        "## 2. CAMS Source Overlap & Deduplication",
        "- `open_meteo_cams_air_quality` overlaps on `2026-12-17` between `historical` and "
        "`operational_forecast`.",
        "- Phase 3 enforces 1:1 uniqueness per `(location_id, timestamp_utc)` via `ROW_NUMBER()` "
        "before joining: `historical` is used only at `issue_weather_time_utc <= issue_time_utc`.",
        "- For `target_time_utc > issue_time_utc`, CAMS features (`cams_*_at_target`) are joined "
        "**exclusively** from `source_mode = 'operational_forecast'` with "
        "`retrieved_at_utc <= issue_time_utc`. Historical/reanalysis CAMS is **never** substituted "
        "for unavailable future operational forecasts (`cams_source_mode = 'unavailable'`, "
        "`cams_*_at_target = NULL`, `cams_retrieved_at_utc = NULL`).",
        "",
        "## 3. Meteorological Wind Convention & Future Weather Proxy",
        "- Open-Meteo `wind_direction_10m_deg` follows meteorological **wind FROM** convention "
        "(`0°=N, 90°=E, 180°=S, 270°=W`).",
        "- Wind is decomposed into `u = -ws * sin(dir_from)` (+Eastward) and "
        "`v = -ws * cos(dir_from)` (+Northward); degrees are never arithmetically averaged.",
        "- For future `target_weather_time_utc`, operational NWP forecasts (`retrieved_at_utc <= "
        "issue_time_utc`) are used when available "
        "(`weather_future_source='operational_forecast'`). "
        "In historical backtesting where historical NWP vintages are unavailable, ERA5 archive "
        "weather is tagged explicitly as `weather_future_source='era5_archive_proxy'` "
        "(`weather_is_archive_proxy=TRUE`) and can be disabled "
        "(`allow_archive_future_weather=False`) for strict NWP-only inference or sensitivity.",
        "",
        "## 4. NASA FIRMS `VIIRS_NOAA20` Consistency & Cutoff",
        "- Only `VIIRS_NOAA20 (N20)` is used because `VIIRS_SNPP (N)` NRT stops after "
        "`2026-11-02`.",
        "- Every detection is bucketed to the **earliest `:30Z` issue time >= "
        "`acq_datetime_utc`**, preventing same-bucket future detections from leaking into "
        "`issue_time_utc`.",
        "- Missing satellite coverage (`firms_n20_active = FALSE`) or missing wind direction "
        "leaves corresponding fire features `NULL` rather than `0`.",
        "",
    ]
    return "\n".join(lines)


def render_feature_report_markdown(summary: FeatureBuildSummary) -> str:
    """Render reports/phase_3/feature_report.md with schema and null-audit summary."""
    lines = [
        "# Phase 3 — Feature Engineering & Quality Summary",
        "",
        f"Generated (UTC): `{summary.generated_at_utc}`  ",
        f"Output Parquet: `{summary.output_parquet_path}`  ",
        f"Total Rows: `{summary.total_rows:,}` | Usable Target Rows: "
        f"`{summary.usable_target_rows:,}`  ",
        f"Target Stations: `{summary.target_stations}`  ",
        f"Horizons (hours): `{summary.horizons_hours}`  ",
        f"Schema Columns: `{len(FEATURE_SCHEMA)}` | "
        f"`allow_archive_future_weather`: `{summary.allow_archive_future_weather}`  ",
        f"Issue Time Span (UTC): `{summary.min_issue_time_utc}` to `{summary.max_issue_time_utc}`",
        "",
        "## 1. Provenance Breakdown",
        "",
        "### 1.1 Future Weather Source",
        "| Source | Row Count |",
        "|---|---:|",
    ]
    for src, cnt in summary.weather_future_source_counts.items():
        lines.append(f"| {src} | {cnt:,} |")
    lines.extend(
        [
            "",
            "### 1.2 CAMS Target Source",
            "| Source Mode | Row Count |",
            "|---|---:|",
        ]
    )
    for src, cnt in summary.cams_source_counts.items():
        lines.append(f"| {src} | {cnt:,} |")
    lines.extend(
        [
            "",
            f"- `firms_n20_active = TRUE`: `{summary.firms_n20_active_rows:,}` / "
            f"`{summary.total_rows:,}` rows.",
            "",
            "## 2. Feature Schema & Null Audit",
            "",
            "| Column | Dtype | Group | Units | Null Count | Null % | Missing Policy | "
            "Leakage Rule |",
            "|---|---|---|---|---:|---:|---|---|",
        ]
    )
    denom = max(summary.total_rows, 1)
    for spec in FEATURE_SCHEMA:
        nc = summary.null_counts.get(spec.name, 0)
        npct = 100.0 * nc / denom
        lines.append(
            f"| `{spec.name}` | `{spec.dtype}` | {spec.group} | {spec.units} | "
            f"{nc:,} | {npct:.2f}% | {spec.missing_policy} | {spec.leakage_rule} |"
        )
    lines.append("")
    return "\n".join(lines)


def generate_phase3_artifacts(
    *,
    db_path: Path,
    stations_cfg: StationsConfig,
    output_parquet_path: Path,
    reports_dir: Path,
    leakage_audit_path: Path = Path("docs/leakage_audit.md"),
) -> tuple[FeatureBuildSummary, Path, Path, Path]:
    """Build Phase 3 feature Parquet, feature report, JSON summary, and leakage audit."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    leakage_audit_path.parent.mkdir(parents=True, exist_ok=True)

    summary = build_feature_dataset(
        db_path=db_path,
        stations_cfg=stations_cfg,
        output_parquet_path=output_parquet_path,
    )
    json_path = reports_dir / "feature_summary.json"
    json_path.write_text(json.dumps(summary.to_dict(), indent=2), encoding="utf-8")

    report_path = reports_dir / "feature_report.md"
    report_path.write_text(render_feature_report_markdown(summary), encoding="utf-8")

    leakage_audit_path.write_text(render_leakage_audit_markdown(summary), encoding="utf-8")
    return summary, report_path, json_path, leakage_audit_path
