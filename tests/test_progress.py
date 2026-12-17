"""Offline tests for Rich progress reporting across CLI operations."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import SecretStr
from rich.console import Console

from haryana_aqi.config import EnvSettings, StationsConfig, StationSpec, load_config
from haryana_aqi.ingestion.firms_client import NasaFirmsClient
from haryana_aqi.ingestion.open_meteo_client import OpenMeteoIngestionClient
from haryana_aqi.ingestion.openaq_client import OpenAQIngestionClient
from haryana_aqi.ingestion.pipeline import run_ingestion_pipeline
from haryana_aqi.progress import NullProgressReporter, RichProgressReporter

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_rich_progress_reporter_known_and_unknown_totals() -> None:
    """Verify known-total percentage/counts and unknown-total spinner without misleading %."""
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=180, color_system=None)
    with RichProgressReporter(console=console) as reporter:
        reporter.start_task(
            "openaq",
            source="OpenAQ",
            operation="Fetching hourly PM2.5",
            total=2,
        )
        reporter.advance(
            "openaq",
            station="10921 (Gurugram)",
            date_range="2025-02-18..2026-12-17",
            retry_status="retry 1/5 (HTTP 500)",
            fetched=500,
            processed=495,
            failed=1,
            skipped=2,
            retries=1,
        )
        live_detail = reporter.get_detail("openaq")
        assert "10921 (Gurugram)" in live_detail
        assert "2025-02-18..2026-12-17" in live_detail
        assert "retry 1/5 (HTTP 500)" in live_detail

        reporter.advance(
            "openaq",
            station="8118 (Delhi)",
            date_range="2023-12-18..2026-12-17",
            fetched=1000,
            processed=1000,
        )
        reporter.finish_task("openaq")

        # Unknown total -> spinner + elapsed time, no 0% percentage
        reporter.start_task(
            "storage",
            source="DuckDB/Parquet",
            operation="Writing Parquet",
            total=None,
        )
        reporter.advance("storage", step=0, processed=1495)
        reporter.finish_task("storage")

        console.print(reporter.render_summary_table("Summary"))

    output = buf.getvalue()
    assert "OpenAQ" in output
    assert "Fetching hourly PM2.5" in output
    assert "100%" in output
    assert "2/2" in output
    assert "fetched=1500" in output
    assert "proc=1495" in output
    assert "fail=1" in output
    assert "skip=2" in output
    assert "DuckDB/Parquet" in output
    assert "0/?" in output
    assert "0:00:00" in output
    assert "Summary" in output


def test_null_progress_reporter_tracks_stats_offline(tmp_path: Path) -> None:
    """Verify NullProgressReporter accumulates counters cleanly without Rich UI."""
    reporter = NullProgressReporter()
    reporter.start_task("firms", source="NASA FIRMS", operation="Area CSV", total=3)
    reporter.advance("firms", fetched=120, processed=118, failed=0, skipped=2, retries=1)
    reporter.finish_task("firms")

    stats = reporter.get_stats()
    assert len(stats) == 1
    assert stats[0].source == "NASA FIRMS"
    assert stats[0].fetched == 120
    assert stats[0].processed == 118
    assert stats[0].skipped == 2
    assert stats[0].retries == 1


def test_run_ingestion_pipeline_with_rich_progress_and_live_retry(tmp_path: Path) -> None:
    """Verify end-to-end RichProgressReporter integration, live on_retry, and summary rows."""
    base_cfg = load_config(Path("configs/settings.yaml"), Path("configs/regions.yaml"))
    cfg = base_cfg.model_copy(
        update={
            "paths": base_cfg.paths.model_copy(
                update={
                    "raw_data_dir": tmp_path / "raw",
                    "processed_data_dir": tmp_path / "processed",
                    "duckdb_path": tmp_path / "aqi.duckdb",
                    "cache_manifest_path": tmp_path / "raw" / "cache_manifest.jsonl",
                    "ingestion_manifest_path": tmp_path / "processed" / "ingestion_manifest.json",
                }
            ),
            "ingestion": base_cfg.ingestion.model_copy(
                update={"backfill_start_date": "2024-10-01"}
            ),
        }
    )
    station = StationSpec(
        location_id=8118,
        name="New Delhi",
        city="Delhi",
        state="Delhi",
        subregion="delhi_ncr",
        role="supporting_historical",
        provider="AirNow",
        owner="Unknown Governmental Organization",
        latitude=28.63576,
        longitude=77.22445,
        primary_pm25_sensor_id=23534,
        pm25_only=True,
        integer_resolution=True,
    )
    stations_cfg = StationsConfig(stations=[station])

    openaq_payload = {
        "results": [
            {
                "value": 85.0,
                "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                "period": {
                    "datetimeFrom": {"utc": "2024-09-30T23:30:00Z"},
                    "datetimeTo": {"utc": "2024-10-01T00:30:00Z"},
                },
            }
        ]
    }
    oaq_calls = {"n": 0}

    def _oaq_handler(req: httpx.Request) -> httpx.Response:
        oaq_calls["n"] += 1
        if oaq_calls["n"] == 1:
            return httpx.Response(500, json={"error": "transient"})
        return httpx.Response(200, json=openaq_payload)

    meteo_payload = {
        "latitude": 28.64,
        "longitude": 77.22,
        "hourly": {
            "time": ["2024-10-01T00:00", "2024-10-01T01:00"],
            "temperature_2m": [28.0, 29.0],
            "relative_humidity_2m": [60.0, 58.0],
            "surface_pressure": [985.0, 985.2],
            "precipitation": [0.0, 0.0],
            "wind_speed_10m": [2.1, 2.4],
            "wind_direction_10m": [290.0, 295.0],
            "boundary_layer_height": [450.0, 620.0],
        },
    }
    cams_payload = json.loads(
        (FIXTURES_DIR / "open_meteo_cams_historical.json").read_text(encoding="utf-8")
    )["payload"]
    firms_avail = (FIXTURES_DIR / "firms_availability.csv").read_text(encoding="utf-8")
    firms_csv = (FIXTURES_DIR / "firms_viirs_sample.csv").read_text(encoding="utf-8")

    oaq_client = OpenAQIngestionClient(
        SecretStr("test-oaq"),
        cfg.apis.openaq.model_copy(update={"backoff_base_seconds": 0.001}),
        tmp_path / "raw" / "openaq",
        manifest_path=cfg.paths.cache_manifest_path,
        http_client=httpx.Client(
            base_url=cfg.apis.openaq.base_url, transport=httpx.MockTransport(_oaq_handler)
        ),
        min_request_interval_seconds=0.0,
    )
    om_client = OpenMeteoIngestionClient(
        cfg.apis.open_meteo,
        tmp_path / "raw" / "open_meteo",
        manifest_path=cfg.paths.cache_manifest_path,
        archive_http_client=httpx.Client(
            base_url=cfg.apis.open_meteo.archive_url,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=meteo_payload)),
        ),
        forecast_http_client=httpx.Client(
            base_url=cfg.apis.open_meteo.forecast_url,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=meteo_payload)),
        ),
        air_quality_http_client=httpx.Client(
            base_url=cfg.apis.open_meteo.air_quality_url,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=cams_payload)),
        ),
        min_request_interval_seconds=0.0,
    )
    firms_client = NasaFirmsClient(
        SecretStr("test-firms"),
        cfg.apis.nasa_firms,
        cfg.ingestion.firms,
        tmp_path / "raw" / "firms",
        manifest_path=cfg.paths.cache_manifest_path,
        http_client=httpx.Client(
            base_url="https://firms.modaps.eosdis.nasa.gov",
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200, text=firms_avail if "data_availability" in req.url.path else firms_csv
                )
            ),
        ),
        min_request_interval_seconds=0.0,
    )

    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False, width=180, color_system=None)
    env = EnvSettings(openaq_api_key=SecretStr("test-oaq"), firms_map_key=SecretStr("test-firms"))

    with RichProgressReporter(console=console) as reporter:
        manifest = run_ingestion_pipeline(
            mode="backfill",
            config=cfg,
            stations_cfg=stations_cfg,
            env=env,
            openaq_client=oaq_client,
            open_meteo_client=om_client,
            firms_client=firms_client,
            end_utc=datetime(2024, 10, 1, 2, 0, tzinfo=UTC),
            include_operational_forecasts=True,
            progress=reporter,
        )
    console.print(reporter.render_summary_table("Pipeline Summary"))

    assert manifest.failed_openaq_chunks == 0
    stats_by_source = {st.source: st for st in reporter.get_stats() if st.include_in_summary}
    assert set(stats_by_source) == {"OpenAQ", "Open-Meteo", "NASA FIRMS"}
    assert stats_by_source["OpenAQ"].fetched == 1
    assert stats_by_source["OpenAQ"].processed == 2
    assert stats_by_source["OpenAQ"].retries == 1

    rendered = buf.getvalue()
    assert "Pipeline Summary" in rendered
    summary_section = rendered.split("Pipeline Summary", 1)[1]
    assert "OpenAQ Storage" not in summary_section
    assert "FIRMS Matching" not in summary_section
    assert "OpenAQ" in summary_section
    assert "Open-Meteo" in summary_section
    assert "NASA FIRMS" in summary_section
