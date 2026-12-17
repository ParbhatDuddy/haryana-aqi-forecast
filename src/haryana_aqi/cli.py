"""Command-line interface for haryana-aqi-forecast."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from haryana_aqi.config import load_config, load_env_settings, load_stations_config
from haryana_aqi.discovery.openaq_coverage import (
    OpenAQAuthError,
    OpenAQDiscoveryClient,
    OpenAQRequestError,
    discover_and_evaluate_coverage,
)
from haryana_aqi.http_base import ApiAuthError, ApiRequestError
from haryana_aqi.ingestion.pipeline import run_ingestion_pipeline
from haryana_aqi.logging import configure_logging
from haryana_aqi.progress import RichProgressReporter
from haryana_aqi.storage.duckdb_views import query_qc_summary
from haryana_aqi.storage.parquet_store import load_ingestion_manifest

app = typer.Typer(
    name="haryana-aqi",
    help="Haryana & Delhi-NCR hourly PM2.5 forecasting pipeline CLI.",
    no_args_is_help=True,
)
console = Console()


@app.command("check-config")
def check_config(
    settings_path: Annotated[Path, typer.Option("--config")] = Path("configs/settings.yaml"),
    regions_path: Annotated[Path, typer.Option("--regions")] = Path("configs/regions.yaml"),
    env_file: Annotated[Path, typer.Option("--env-file")] = Path(".env"),
) -> None:
    """Validate YAML configuration and report API key availability without leaking secrets."""
    cfg = load_config(settings_path=settings_path, regions_path=regions_path)
    env = load_env_settings(env_file=env_file)
    console.print(f"[bold]Project:[/bold] {cfg.project.name}")
    console.print(f"[bold]Cities configured:[/bold] {len(cfg.regions.cities)}")
    console.print(
        f"[bold]Storage / Display TZ:[/bold] {cfg.project.storage_timezone} / "
        f"{cfg.project.display_timezone}"
    )
    console.print(
        f"[bold]OPENAQ_API_KEY configured:[/bold] {'yes' if env.has_openaq_key() else 'no'}"
    )
    console.print(
        f"[bold]FIRMS_MAP_KEY configured:[/bold] {'yes' if env.has_firms_key() else 'no'}"
    )


@app.command("discover-coverage")
def discover_coverage(
    settings_path: Annotated[Path, typer.Option("--config")] = Path("configs/settings.yaml"),
    regions_path: Annotated[Path, typer.Option("--regions")] = Path("configs/regions.yaml"),
    env_file: Annotated[Path, typer.Option("--env-file")] = Path(".env"),
    refresh: Annotated[bool, typer.Option("--refresh", help="Bypass raw JSON disk cache.")] = False,
    max_audit: Annotated[
        int | None, typer.Option("--max-audit", help="Override max stations to audit.")
    ] = None,
    output_md: Annotated[Path | None, typer.Option("--output-md")] = None,
    output_json: Annotated[Path | None, typer.Option("--output-json")] = None,
) -> None:
    """Query OpenAQ v3 across configured cities, audit PM2.5 history, and recommend stations."""
    cfg = load_config(settings_path=settings_path, regions_path=regions_path)
    if max_audit is not None:
        cfg = cfg.model_copy(
            update={
                "coverage_discovery": cfg.coverage_discovery.model_copy(
                    update={"max_stations_to_audit": max_audit}
                )
            }
        )

    env = load_env_settings(env_file=env_file)
    configure_logging(secrets=env.active_secret_values())

    if not env.has_openaq_key() or env.openaq_api_key is None:
        console.print(
            "[bold red]Missing OPENAQ_API_KEY.[/bold red] "
            "OpenAQ API v3 requires an `X-API-Key` header on all endpoints.\n"
            "1. Register free at https://explore.openaq.org/register\n"
            "2. Copy `.env.example` to `.env` and set `OPENAQ_API_KEY=<your-key>`\n"
            "3. Re-run: `python -m uv run haryana-aqi discover-coverage`"
        )
        raise typer.Exit(code=1)

    try:
        with (
            OpenAQDiscoveryClient(
                api_key=env.openaq_api_key,
                config=cfg.apis.openaq,
                cache_dir=cfg.paths.discovery_cache_dir,
                refresh=refresh,
            ) as client,
            RichProgressReporter(console=console) as progress,
        ):
            report = discover_and_evaluate_coverage(
                client=client,
                config=cfg,
                output_md=output_md,
                output_json=output_json,
                progress=progress,
            )
            requests_used = client.requests_made
        console.print(progress.render_summary_table("Phase 0 Coverage Discovery Summary"))
    except (OpenAQAuthError, OpenAQRequestError) as exc:
        console.print(f"[bold red]OpenAQ discovery failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title="Recommended OpenAQ PM2.5 Stations")
    table.add_column("ID", justify="right")
    table.add_column("Station")
    table.add_column("Jurisdiction")
    table.add_column("Tier")
    table.add_column("Span (yrs)", justify="right")
    table.add_column("Usable %", justify="right")
    table.add_column("Med/Max Outage (h)", justify="center")

    for st in report.recommended_stations:
        table.add_row(
            str(st.location_id),
            st.name,
            f"{st.jurisdiction_city} ({st.jurisdiction_state})",
            st.provider_reliability_tier,
            f"{st.span_years:.2f}",
            f"{st.usable_pct:.1f}%",
            f"{st.median_outage_hours:.0f} / {st.max_outage_hours}",
        )
    console.print(table)
    console.print(
        f"Discovered {report.discovered_pm25_stations_count} PM2.5 stations, "
        f"audited {report.audited_stations_count}, "
        f"failed {report.failed_audits_count} (HTTP requests: {requests_used})."
    )
    if report.failed_audits:
        for fail in report.failed_audits:
            console.print(
                f"[yellow]Failed audit:[/yellow] location={fail.location_id} "
                f"sensor={fail.sensor_id} code={fail.error_code} retries={fail.retry_count}"
            )
    md_out = output_md or cfg.paths.coverage_report_path
    json_out = output_json or cfg.paths.coverage_summary_json
    console.print(f"Saved coverage report to {md_out} and {json_out}.")


@app.command("ingest")
def ingest(
    mode: Annotated[
        str, typer.Option("--mode", help="Ingestion mode: 'backfill' or 'latest'.")
    ] = "latest",
    settings_path: Annotated[Path, typer.Option("--config")] = Path("configs/settings.yaml"),
    regions_path: Annotated[Path, typer.Option("--regions")] = Path("configs/regions.yaml"),
    stations_path: Annotated[Path, typer.Option("--stations")] = Path("configs/stations.yaml"),
    env_file: Annotated[Path, typer.Option("--env-file")] = Path(".env"),
    skip_forecasts: Annotated[
        bool, typer.Option("--skip-forecasts", help="Skip live operational forecast capture.")
    ] = False,
) -> None:
    """Run idempotent Phase 1 ingestion (`backfill` or `latest`) to Parquet and DuckDB."""
    if mode not in {"backfill", "latest"}:
        console.print(f"[bold red]Invalid mode {mode!r}. Use 'backfill' or 'latest'.[/bold red]")
        raise typer.Exit(code=2)
    cfg = load_config(settings_path=settings_path, regions_path=regions_path)
    stations_cfg = load_stations_config(stations_path=stations_path)
    env = load_env_settings(env_file=env_file)
    configure_logging(secrets=env.active_secret_values())

    try:
        with RichProgressReporter(console=console) as progress:
            manifest = run_ingestion_pipeline(
                mode=mode,
                config=cfg,
                stations_cfg=stations_cfg,
                env=env,
                include_operational_forecasts=not skip_forecasts,
                progress=progress,
            )
    except (ApiAuthError, ApiRequestError) as exc:
        console.print(f"[bold red]Ingestion ({mode}) failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(progress.render_summary_table(f"Phase 1 Ingestion ({mode}) Summary"))
    status_label = (
        "[bold green]SUCCESS[/bold green]"
        if manifest.failed_openaq_chunks == 0
        else "[bold yellow]PARTIAL (WITH FAILED CHUNKS)[/bold yellow]"
    )
    console.print(
        f"{status_label} at {manifest.last_run_utc.isoformat()} | "
        f"failed_openaq_chunks={manifest.failed_openaq_chunks}"
    )
    for tbl, count in sorted(manifest.table_row_counts.items()):
        console.print(f"  {tbl}: {count} rows")


@app.command("ingest-status")
def ingest_status(
    settings_path: Annotated[Path, typer.Option("--config")] = Path("configs/settings.yaml"),
    regions_path: Annotated[Path, typer.Option("--regions")] = Path("configs/regions.yaml"),
) -> None:
    """Show Phase 1 ingestion manifest and DuckDB QC summary."""
    cfg = load_config(settings_path=settings_path, regions_path=regions_path)
    manifest = load_ingestion_manifest(cfg.paths.ingestion_manifest_path)
    if manifest is None:
        console.print("No Phase 1 ingestion manifest found yet.")
        return
    console.print(
        f"[bold]Last run:[/bold] {manifest.last_run_utc.isoformat()} ({manifest.mode}) | "
        f"failed_openaq_chunks={manifest.failed_openaq_chunks}"
    )
    for tbl, cnt in sorted(manifest.table_row_counts.items()):
        console.print(f"  {tbl}: {cnt} rows")
    for row in query_qc_summary(cfg.paths.duckdb_path):
        console.print(
            f"  loc={row['location_id']} flag={row['primary_qc_flag']} "
            f"usable={row['is_usable']} hours={row['hours_count']}"
        )


if __name__ == "__main__":
    app()
