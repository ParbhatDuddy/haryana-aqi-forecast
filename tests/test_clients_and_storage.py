"""Offline fixture tests for OpenAQ, Open-Meteo, FIRMS, Parquet idempotency, and DuckDB."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from typer.testing import CliRunner

from haryana_aqi.cli import app
from haryana_aqi.config import (
    EnvSettings,
    StationQCConfig,
    StationsConfig,
    StationSpec,
    load_config,
)
from haryana_aqi.http_base import ApiRequestError
from haryana_aqi.ingestion.firms_client import (
    NasaFirmsClient,
    match_sp_and_nrt,
    plan_firms_date_chunks,
)
from haryana_aqi.ingestion.open_meteo_client import OpenMeteoIngestionClient
from haryana_aqi.ingestion.openaq_client import OpenAQIngestionClient
from haryana_aqi.ingestion.pipeline import run_ingestion_pipeline
from haryana_aqi.storage.duckdb_views import query_qc_summary
from haryana_aqi.storage.parquet_store import read_parquet_models

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_cams_recorded_fixture_and_forecast_days_limit(tmp_path: Path) -> None:
    """Verify historical CAMS parsing from real recorded fixture and 1..5 forecast limit."""
    cfg = load_config(Path("configs/settings.yaml"), Path("configs/regions.yaml"))
    recorded = json.loads(
        (FIXTURES_DIR / "open_meteo_cams_historical.json").read_text(encoding="utf-8")
    )
    payload = recorded["payload"]

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    http = httpx.Client(
        base_url=cfg.apis.open_meteo.air_quality_url,
        transport=httpx.MockTransport(_handler),
    )
    client = OpenMeteoIngestionClient(
        cfg.apis.open_meteo,
        tmp_path / "cache",
        manifest_path=tmp_path / "manifest.jsonl",
        air_quality_http_client=http,
        min_request_interval_seconds=0.0,
    )
    rows = client.fetch_cams_historical(
        location_id=10921,
        latitude=28.4227,
        longitude=77.1489,
        start_date=date(2023, 12, 18),
        end_date=date(2023, 12, 18),
    )
    assert len(rows) == 24
    assert rows[0].timestamp_utc == datetime(2023, 12, 18, 0, 0, tzinfo=UTC)
    assert rows[0].pm2_5_ug_m3 == pytest.approx(74.3)
    assert rows[0].source_mode == "historical"

    with pytest.raises(ValueError, match=r"1\.\.5"):
        client.fetch_cams_operational(
            location_id=10921, latitude=28.4227, longitude=77.1489, forecast_days=7
        )


def test_firms_chunking_redaction_and_order_independent_sp_nrt_matching(tmp_path: Path) -> None:
    """Verify <=5d SP/NRT routing, MAP_KEY redaction, and order-independent 1-to-1 matching."""
    cfg = load_config(Path("configs/settings.yaml"), Path("configs/regions.yaml"))
    avail_csv = (FIXTURES_DIR / "firms_availability.csv").read_text(encoding="utf-8")
    viirs_csv = (FIXTURES_DIR / "firms_viirs_sample.csv").read_text(encoding="utf-8")

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if "/data_availability/" in path:
            return httpx.Response(200, text=avail_csv)
        return httpx.Response(200, text=viirs_csv)

    secret_key = "SUPER_SECRET_MAP_KEY_123"
    http = httpx.Client(
        base_url="https://firms.modaps.eosdis.nasa.gov",
        transport=httpx.MockTransport(_handler),
    )
    client = NasaFirmsClient(
        SecretStr(secret_key),
        cfg.apis.nasa_firms,
        cfg.ingestion.firms,
        tmp_path / "firms_cache",
        manifest_path=tmp_path / "manifest.jsonl",
        http_client=http,
        min_request_interval_seconds=0.0,
    )
    avail = client.fetch_availability("VIIRS_SNPP_SP")
    assert avail is not None
    assert avail.max_date == date(2026, 8, 31)

    chunks = plan_firms_date_chunks(
        start_date=date(2026, 8, 28),
        end_date=date(2026, 9, 5),
        sp_source="VIIRS_SNPP_SP",
        nrt_source="VIIRS_SNPP_NRT",
        sp_max_date=avail.max_date,
        day_range=5,
    )
    assert chunks == [
        ("VIIRS_SNPP_SP", date(2026, 8, 28), 4),
        ("VIIRS_SNPP_NRT", date(2026, 9, 1), 5),
    ]

    raw_sp = client.fetch_area_csv(
        source="VIIRS_SNPP_SP", day_range=1, start_date=date(2025, 11, 4)
    )
    assert len(raw_sp) == 3
    manifest_text = (tmp_path / "manifest.jsonl").read_text(encoding="utf-8")
    assert secret_key not in manifest_text
    assert "[REDACTED]" in manifest_text

    # Re-tag fixture rows cleanly into SP vs NRT for 1-to-1 matching test
    sp_det = raw_sp[0].model_copy(update={"product_source": "VIIRS_SNPP_SP", "product_tier": "SP"})
    nrt_match = raw_sp[1].model_copy(
        update={"product_source": "VIIRS_SNPP_NRT", "product_tier": "NRT"}
    )
    nrt_unmatched = raw_sp[2].model_copy(
        update={"product_source": "VIIRS_NOAA20_NRT", "product_tier": "NRT"}
    )

    fwd = match_sp_and_nrt([sp_det, nrt_match, nrt_unmatched], tolerance_meters=500.0)
    rev = match_sp_and_nrt([nrt_unmatched, nrt_match, sp_det], tolerance_meters=500.0)
    assert fwd == rev  # Strictly order-independent
    assert len(fwd) == 2
    assert fwd[0].product_tier == "SP"
    assert fwd[0].matched_nrt_flag is True
    assert fwd[0].canonical_lat == sp_det.latitude
    assert fwd[1].product_tier == "NRT"
    assert fwd[1].matched_nrt_flag is False


def test_end_to_end_pipeline_idempotency_and_raw_preservation(tmp_path: Path) -> None:
    """Verify full Phase 1 pipeline: raw :00Z preserved, content idempotency, and DuckDB views."""
    cfg = load_config(Path("configs/settings.yaml"), Path("configs/regions.yaml")).model_copy(
        update={
            "paths": load_config(
                Path("configs/settings.yaml"), Path("configs/regions.yaml")
            ).paths.model_copy(
                update={
                    "raw_data_dir": tmp_path / "raw",
                    "processed_data_dir": tmp_path / "processed",
                    "duckdb_path": tmp_path / "aqi.duckdb",
                    "cache_manifest_path": tmp_path / "raw" / "cache_manifest.jsonl",
                    "ingestion_manifest_path": tmp_path / "processed" / "ingestion_manifest.json",
                }
            ),
            "ingestion": load_config(
                Path("configs/settings.yaml"), Path("configs/regions.yaml")
            ).ingestion.model_copy(update={"backfill_start_date": "2024-10-01"}),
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
                "value": 95.0,
                "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                "period": {
                    "datetimeFrom": {"utc": "2024-10-01T00:00:00Z"},
                    "datetimeTo": {"utc": "2024-10-01T01:00:00Z"},
                },
            },
            {
                "value": 95.0,
                "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                "period": {
                    "datetimeFrom": {"utc": "2024-09-30T23:30:00Z"},
                    "datetimeTo": {"utc": "2024-10-01T00:30:00Z"},
                },
            },
            {
                "value": None,
                "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                "period": {
                    "datetimeFrom": {"utc": "2024-10-01T00:30:00Z"},
                    "datetimeTo": {"utc": "2024-10-01T01:30:00Z"},
                },
            },
        ]
    }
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
        cfg.apis.openaq,
        tmp_path / "raw" / "openaq",
        manifest_path=cfg.paths.cache_manifest_path,
        http_client=httpx.Client(
            base_url=cfg.apis.openaq.base_url,
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=openaq_payload)),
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

    env = EnvSettings(openaq_api_key=SecretStr("test-oaq"), firms_map_key=SecretStr("test-firms"))
    end_dt = datetime(2024, 10, 1, 2, 0, tzinfo=UTC)

    m1 = run_ingestion_pipeline(
        mode="backfill",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=oaq_client,
        open_meteo_client=om_client,
        firms_client=firms_client,
        end_utc=end_dt,
        include_operational_forecasts=True,
    )
    m2 = run_ingestion_pipeline(
        mode="backfill",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=oaq_client,
        open_meteo_client=om_client,
        firms_client=firms_client,
        end_utc=end_dt,
        include_operational_forecasts=True,
    )
    assert m1.table_row_counts == m2.table_row_counts

    # Raw :00Z preserved in openaq_raw_observations.parquet
    from haryana_aqi.ingestion.openaq_client import RawOpenAQObservation

    raw_rows = read_parquet_models(
        tmp_path / "processed" / "openaq_raw_observations.parquet", RawOpenAQObservation
    )
    assert any(r.raw_minute_utc == 0 and "OFFSET_GRID_EXCLUDED" in r.raw_qc_flags for r in raw_rows)
    assert any(r.raw_minute_utc == 30 and r.is_canonical_grid for r in raw_rows)

    qc_rows = query_qc_summary(tmp_path / "aqi.duckdb")
    assert {r["primary_qc_flag"] for r in qc_rows} == {"VALID", "NULL_MEASUREMENT"}


def _build_test_cfg(tmp_path: Path, backfill_start: str = "2024-10-01") -> object:
    base = load_config(Path("configs/settings.yaml"), Path("configs/regions.yaml"))
    return base.model_copy(
        update={
            "paths": base.paths.model_copy(
                update={
                    "raw_data_dir": tmp_path / "raw",
                    "processed_data_dir": tmp_path / "processed",
                    "duckdb_path": tmp_path / "aqi.duckdb",
                    "cache_manifest_path": tmp_path / "raw" / "cache_manifest.jsonl",
                    "ingestion_manifest_path": tmp_path / "processed" / "ingestion_manifest.json",
                }
            ),
            "ingestion": base.ingestion.model_copy(update={"backfill_start_date": backfill_start}),
        }
    )


def test_incremental_latest_qc_detects_cross_boundary_stuck_run(tmp_path: Path) -> None:
    """Stuck run starting before incremental 2d lookback and continuing inside is confirmed."""
    from haryana_aqi.config import AppConfig
    from haryana_aqi.ingestion.qc import CanonicalOpenAQObservation

    cfg = _build_test_cfg(tmp_path, "2024-10-01")
    assert isinstance(cfg, AppConfig)

    st_main = StationSpec(
        location_id=10921,
        name="NISE",
        city="Gurugram",
        state="Haryana",
        subregion="haryana_ncr",
        role="core_target",
        provider="CPCB",
        owner="IMD",
        latitude=28.422681,
        longitude=77.148944,
        primary_pm25_sensor_id=12235707,
        aux_pollutants=["pm10"],
        qc=StationQCConfig(suspect_run_hours=6, confirmed_run_hours=12),
    )
    st_nbr = StationSpec(
        location_id=3410004,
        name="Amity",
        city="Gurugram",
        state="Haryana",
        subregion="haryana_ncr",
        role="core_target",
        provider="CPCB",
        owner="IITM",
        latitude=28.3153,
        longitude=76.9143,
        primary_pm25_sensor_id=12238725,
        aux_pollutants=[],
    )
    stations_cfg = StationsConfig(stations=[st_main, st_nbr])

    # Run 1 (backfill): 10-02 16:30Z..23:30Z (idx 40..47, 8h) are 42.0 (< 12h STUCK_SUSPECT).
    # Run 2 (latest): 2d lookback starts at 10-02 23:30Z (idx 47); idx 48..55 fill in as 42.0,
    # creating a 16h run (idx 40..55) that crosses the incremental window boundary.
    base_ts = datetime(2024, 10, 1, 0, 30, tzinfo=UTC)
    run1_hours = [base_ts + timedelta(hours=i) for i in range(96)]

    def _oaq_rec(ts: datetime, val: float) -> dict[str, object]:
        return {
            "value": val,
            "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
            "period": {
                "datetimeFrom": {"utc": (ts - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                "datetimeTo": {"utc": ts.strftime("%Y-%m-%dT%H:%M:%SZ")},
            },
        }

    run1_nise_pm25 = [
        _oaq_rec(ts, 42.0 if 40 <= idx <= 47 else float(70 + (idx % 15) * 5))
        for idx, ts in enumerate(run1_hours)
        if not (48 <= idx <= 55)
    ]
    run1_nise_pm10 = [
        _oaq_rec(ts, float(120 + (idx % 10) * 15)) for idx, ts in enumerate(run1_hours)
    ]
    run1_nbr_pm25 = [_oaq_rec(ts, float(60 + (idx % 12) * 14)) for idx, ts in enumerate(run1_hours)]
    run2_nise_pm25 = [_oaq_rec(run1_hours[idx], 42.0) for idx in range(47, 56)]

    phase = {"step": 1}

    def _oaq_handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path.endswith("/locations/10921"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 10921,
                            "name": "NISE",
                            "coordinates": {"latitude": 28.42, "longitude": 77.15},
                            "sensors": [
                                {
                                    "id": 12235707,
                                    "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                                },
                                {
                                    "id": 999001,
                                    "parameter": {"id": 10, "name": "pm10", "units": "µg/m³"},
                                },
                            ],
                        }
                    ]
                },
            )
        if "/sensors/12235707/" in path:
            recs = run1_nise_pm25 if phase["step"] == 1 else run2_nise_pm25
            return httpx.Response(200, json={"results": recs})
        if "/sensors/999001/" in path:
            return httpx.Response(200, json={"results": run1_nise_pm10})
        if "/sensors/12238725/" in path:
            return httpx.Response(200, json={"results": run1_nbr_pm25})
        return httpx.Response(200, json={"results": []})

    meteo_payload = {
        "latitude": 28.42,
        "longitude": 77.15,
        "hourly": {
            "time": ["2024-10-01T00:00"],
            "temperature_2m": [28.0],
            "relative_humidity_2m": [60.0],
            "surface_pressure": [985.0],
            "precipitation": [0.0],
            "wind_speed_10m": [2.1],
            "wind_direction_10m": [290.0],
            "boundary_layer_height": [450.0],
        },
    }
    cams_payload = json.loads(
        (FIXTURES_DIR / "open_meteo_cams_historical.json").read_text(encoding="utf-8")
    )["payload"]

    def _make_oaq() -> OpenAQIngestionClient:
        return OpenAQIngestionClient(
            SecretStr("test-oaq"),
            cfg.apis.openaq,
            tmp_path / "raw" / "openaq",
            manifest_path=cfg.paths.cache_manifest_path,
            http_client=httpx.Client(
                base_url=cfg.apis.openaq.base_url, transport=httpx.MockTransport(_oaq_handler)
            ),
            refresh=True,
            min_request_interval_seconds=0.0,
        )

    def _make_om() -> OpenMeteoIngestionClient:
        return OpenMeteoIngestionClient(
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

    env = EnvSettings(openaq_api_key=SecretStr("test-oaq"), firms_map_key=None)
    run_ingestion_pipeline(
        mode="backfill",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=_make_oaq(),
        open_meteo_client=_make_om(),
        end_utc=datetime(2024, 10, 5, 0, 0, tzinfo=UTC),
        include_operational_forecasts=False,
    )

    phase["step"] = 2
    run_ingestion_pipeline(
        mode="latest",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=_make_oaq(),
        open_meteo_client=_make_om(),
        end_utc=datetime(2024, 10, 5, 6, 0, tzinfo=UTC),
        include_operational_forecasts=False,
    )

    canon = read_parquet_models(
        tmp_path / "processed" / "openaq_canonical_observations.parquet", CanonicalOpenAQObservation
    )
    nise_by_ts = {r.canonical_timestamp_utc: r for r in canon if r.location_id == 10921}
    # Both pre-boundary (idx 40..46) and in-window (idx 47..55) hours must be STUCK_CONFIRMED!
    for idx in range(40, 56):
        row = nise_by_ts[run1_hours[idx]]
        assert row.primary_qc_flag == "STUCK_CONFIRMED"
        assert row.is_usable is False
        assert row.pm25_clean is None


def test_latest_watermark_advancement_and_failure_preservation(tmp_path: Path) -> None:
    """Watermark advances on complete latest run and stays unchanged on failed chunks."""
    from haryana_aqi.config import AppConfig

    cfg = _build_test_cfg(tmp_path, "2024-10-01")
    assert isinstance(cfg, AppConfig)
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

    mode_state = {"mode": "ok1"}

    def _oaq_handler(req: httpx.Request) -> httpx.Response:
        if mode_state["mode"] == "fail":
            return httpx.Response(500, json={"error": "down"})
        ts = "2024-10-01T00:30:00Z" if mode_state["mode"] == "ok1" else "2024-10-02T00:30:00Z"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "value": 90.0,
                        "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                        "period": {"datetimeTo": {"utc": ts}},
                    }
                ]
            },
        )

    meteo_payload = {
        "latitude": 28.64,
        "longitude": 77.22,
        "hourly": {
            "time": ["2024-10-01T00:00"],
            "temperature_2m": [28.0],
            "relative_humidity_2m": [60.0],
            "surface_pressure": [985.0],
            "precipitation": [0.0],
            "wind_speed_10m": [2.1],
            "wind_direction_10m": [290.0],
            "boundary_layer_height": [450.0],
        },
    }
    cams_payload = json.loads(
        (FIXTURES_DIR / "open_meteo_cams_historical.json").read_text(encoding="utf-8")
    )["payload"]

    def _clients() -> tuple[OpenAQIngestionClient, OpenMeteoIngestionClient]:
        oaq = OpenAQIngestionClient(
            SecretStr("test-oaq"),
            cfg.apis.openaq.model_copy(update={"max_retries": 0}),
            tmp_path / "raw" / "openaq",
            manifest_path=cfg.paths.cache_manifest_path,
            http_client=httpx.Client(
                base_url=cfg.apis.openaq.base_url, transport=httpx.MockTransport(_oaq_handler)
            ),
            refresh=True,
            min_request_interval_seconds=0.0,
        )
        om = OpenMeteoIngestionClient(
            cfg.apis.open_meteo,
            tmp_path / "raw" / "open_meteo",
            manifest_path=cfg.paths.cache_manifest_path,
            archive_http_client=httpx.Client(
                base_url=cfg.apis.open_meteo.archive_url,
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=meteo_payload)),
            ),
            air_quality_http_client=httpx.Client(
                base_url=cfg.apis.open_meteo.air_quality_url,
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=cams_payload)),
            ),
            min_request_interval_seconds=0.0,
        )
        return oaq, om

    env = EnvSettings(openaq_api_key=SecretStr("test-oaq"), firms_map_key=None)
    oaq1, om1 = _clients()
    m1 = run_ingestion_pipeline(
        mode="backfill",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=oaq1,
        open_meteo_client=om1,
        end_utc=datetime(2024, 10, 1, 2, 0, tzinfo=UTC),
        include_operational_forecasts=False,
    )
    assert m1.openaq_watermarks_utc["8118"] == datetime(2024, 10, 1, 1, 30, tzinfo=UTC)

    mode_state["mode"] = "ok2"
    oaq2, om2 = _clients()
    m2 = run_ingestion_pipeline(
        mode="latest",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=oaq2,
        open_meteo_client=om2,
        end_utc=datetime(2024, 10, 2, 2, 0, tzinfo=UTC),
        include_operational_forecasts=False,
    )
    assert m2.openaq_watermarks_utc["8118"] == datetime(2024, 10, 2, 1, 30, tzinfo=UTC)

    mode_state["mode"] = "fail"
    oaq3, om3 = _clients()
    m3 = run_ingestion_pipeline(
        mode="latest",
        config=cfg,
        stations_cfg=stations_cfg,
        env=env,
        openaq_client=oaq3,
        open_meteo_client=om3,
        end_utc=datetime(2024, 10, 3, 2, 0, tzinfo=UTC),
        include_operational_forecasts=False,
    )
    assert m3.failed_openaq_chunks == 1
    assert m3.openaq_watermarks_utc["8118"] == datetime(2024, 10, 2, 1, 30, tzinfo=UTC)


def test_cli_ingest_error_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify CliRunner exit codes for invalid mode (2) and ApiRequestError (1)."""
    runner = CliRunner()
    res_bad = runner.invoke(app, ["ingest", "--mode", "invalid"])
    assert res_bad.exit_code == 2
    assert "Invalid mode" in res_bad.output

    def _boom(**kwargs: object) -> object:
        raise ApiRequestError("OpenAQ HTTP 500", status_code=500, retry_count=5, endpoint="/hours")

    monkeypatch.setattr("haryana_aqi.cli.run_ingestion_pipeline", _boom)
    res_err = runner.invoke(app, ["ingest", "--mode", "latest"])
    assert res_err.exit_code == 1
    assert "Ingestion (latest) failed:" in res_err.output
    assert "OpenAQ HTTP 500" in res_err.output
