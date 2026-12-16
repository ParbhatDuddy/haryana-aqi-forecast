"""Offline unit tests for OpenAQ v3 Phase 0 coverage discovery."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from pydantic import SecretStr
from typer.testing import CliRunner

from haryana_aqi.cli import app
from haryana_aqi.config import AppConfig, CityTarget, RegionsConfig, load_config
from haryana_aqi.discovery.openaq_coverage import (
    OpenAQAuthError,
    OpenAQDiscoveryClient,
    OpenAQHourRecord,
    OpenAQLocation,
    StationAuditMetrics,
    StationCandidate,
    analyze_hourly_coverage,
    build_station_candidates,
    discover_and_evaluate_coverage,
    haversine_km,
    recommend_stations,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _make_hour_record(dt_end_utc: datetime, value: float) -> OpenAQHourRecord:
    dt_start = dt_end_utc - timedelta(hours=1)
    return OpenAQHourRecord.model_validate(
        {
            "value": value,
            "period": {
                "label": "1 hour",
                "interval": "1h",
                "datetimeFrom": {"utc": dt_start.isoformat().replace("+00:00", "Z")},
                "datetimeTo": {"utc": dt_end_utc.isoformat().replace("+00:00", "Z")},
            },
        }
    )


def test_fixture_parsing_and_haversine() -> None:
    loc_payload = json.loads(
        (FIXTURES_DIR / "openaq_locations_sample.json").read_text(encoding="utf-8")
    )
    hours_payload = json.loads(
        (FIXTURES_DIR / "openaq_hours_sample.json").read_text(encoding="utf-8")
    )

    locations = [OpenAQLocation.model_validate(item) for item in loc_payload["results"]]
    assert len(locations) == 2
    assert locations[0].id == 900001
    assert locations[1].is_mobile is True

    hours = [OpenAQHourRecord.model_validate(item) for item in hours_payload["results"]]
    assert [h.period_end_utc() for h in hours] == [
        datetime(2025, 11, 1, 1, 0, tzinfo=UTC),
        datetime(2025, 11, 1, 2, 0, tzinfo=UTC),
        datetime(2025, 11, 1, 3, 0, tzinfo=UTC),
    ]
    assert haversine_km(30.3782, 76.7767, 30.3782, 76.7767) == pytest.approx(0.0, abs=1e-6)
    assert 8.0 < haversine_km(30.6942, 76.8606, 30.7333, 76.7794) < 12.0


def test_client_cache_backoff_and_auth_error(tmp_path: Path) -> None:
    cfg = load_config()
    loc_payload = json.loads(
        (FIXTURES_DIR / "openaq_locations_sample.json").read_text(encoding="utf-8")
    )
    sleeps: list[float] = []

    with respx.mock(base_url="https://api.openaq.org/v3") as router:
        route = router.get("/locations").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2"}, json={"detail": "rate limit"}),
                httpx.Response(
                    200,
                    headers={"x-ratelimit-remaining": "1", "x-ratelimit-reset": "3"},
                    json=loc_payload,
                ),
            ]
        )
        with OpenAQDiscoveryClient(
            api_key=SecretStr("dummy-test-key"),
            config=cfg.apis.openaq,
            cache_dir=tmp_path / "cache",
            sleep_fn=sleeps.append,
            min_request_interval_seconds=0.0,
        ) as client:
            first = client.fetch_locations_near(30.3782, 76.7767, 25000, parameters_id=2)
            second = client.fetch_locations_near(30.3782, 76.7767, 25000, parameters_id=2)
            assert client.requests_made == 2
            assert len(first) == 2
            assert len(second) == 2
            assert route.call_count == 2
            assert sleeps == [2.0, 4.0]

    with respx.mock(base_url="https://api.openaq.org/v3") as router:
        router.get("/locations").mock(return_value=httpx.Response(401, json={"detail": "denied"}))
        with (
            OpenAQDiscoveryClient(
                api_key=SecretStr("bad-key"),
                config=cfg.apis.openaq,
                cache_dir=tmp_path / "cache_auth",
                sleep_fn=sleeps.append,
                min_request_interval_seconds=0.0,
            ) as client,
            pytest.raises(OpenAQAuthError),
        ):
            client.fetch_locations_near(30.3782, 76.7767, 25000, parameters_id=2)


def test_hourly_coverage_outages_stuck_and_stubble_seasons() -> None:
    cfg = load_config()
    start = datetime(2024, 9, 1, 0, 0, tzinfo=UTC)
    end = datetime(2026, 11, 30, 23, 0, tzinfo=UTC)
    ref_utc = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)

    records: list[OpenAQHourRecord] = []
    current = start
    idx = 0
    while current <= end:
        # Inject one 5-hour outage, one 10-hour outage, a 7-hour stuck run, and 2 bad spikes.
        if 100 <= idx < 105 or 500 <= idx < 510:
            current += timedelta(hours=1)
            idx += 1
            continue
        if 200 <= idx < 207:
            val = 55.5
        elif idx == 300:
            val = -5.0
        elif idx == 301:
            val = 1400.0
        else:
            val = 40.0 + float((idx % 24) + 1)
        records.append(_make_hour_record(current, val))
        current += timedelta(hours=1)
        idx += 1

    candidate = StationCandidate(
        location_id=1001,
        name="Synthetic High Quality Station",
        locality="Karnal",
        latitude=29.686,
        longitude=76.991,
        is_mobile=False,
        is_monitor=True,
        owner_name="HSPCB",
        provider_name="CPCB",
        available_pollutants=["no2", "pm10", "pm25"],
        pm25_sensor_ids=[5001],
        primary_pm25_sensor_id=5001,
        nearest_target_city="Karnal",
        nearest_subregion="north_haryana",
        nearest_distance_km=0.1,
        covered_target_cities=["Karnal"],
        metadata_first_utc=start,
        metadata_last_utc=end,
        metadata_span_days=820.0,
    )

    metrics = analyze_hourly_coverage(candidate, records, cfg, reference_utc=ref_utc)
    assert metrics.missing_hours == 15
    assert metrics.num_outages == 2
    assert metrics.median_outage_hours == 7.5
    assert metrics.max_outage_hours == 10
    assert metrics.out_of_range_hours == 2
    assert metrics.stuck_sensor_hours == 7
    assert metrics.span_years >= 2.0
    assert metrics.stubble_seasons_ge_50pct == 3
    assert metrics.meets_strict_target is True
    assert "2024-OctNov" in metrics.stubble_season_completeness_pct
    assert "2025-OctNov" in metrics.stubble_season_completeness_pct
    assert "2026-OctNov" in metrics.stubble_season_completeness_pct


def test_recommend_stations_balances_subregions() -> None:
    cfg = load_config()
    base = {
        "nearest_distance_km": 2.0,
        "covered_target_cities": ["City"],
        "latitude": 29.0,
        "longitude": 77.0,
        "owner_name": "PCB",
        "provider_name": "CPCB",
        "primary_pm25_sensor_id": 1,
        "available_pollutants": ["pm25", "pm10"],
        "actual_first_utc": datetime(2024, 1, 1, tzinfo=UTC),
        "actual_last_utc": datetime(2026, 12, 15, tzinfo=UTC),
        "actual_first_ist": "2024-01-01 05:30 IST",
        "actual_last_ist": "2026-12-15 05:30 IST",
        "span_days": 1079.0,
        "span_years": 2.95,
        "recent_gap_days": 1.0,
        "total_grid_hours": 1000,
        "observed_hours": 950,
        "missing_hours": 50,
        "overall_missing_pct": 5.0,
        "monthly_missing_pct": {"2026-11": 5.0},
        "median_monthly_missing_pct": 5.0,
        "max_monthly_missing_pct": 10.0,
        "num_outages": 2,
        "median_outage_hours": 2.0,
        "p95_outage_hours": 6.0,
        "max_outage_hours": 8,
        "out_of_range_hours": 0,
        "out_of_range_pct": 0.0,
        "stuck_sensor_hours": 0,
        "stuck_sensor_pct": 0.0,
        "usable_hours": 950,
        "usable_pct": 95.0,
        "stubble_season_completeness_pct": {"2024-OctNov": 95.0, "2025-OctNov": 95.0},
        "stubble_seasons_ge_50pct": 2,
        "stubble_seasons_ge_75pct": 2,
        "meets_strict_target": True,
    }
    audited = [
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 1,
                "name": "Delhi Top 1",
                "nearest_target_city": "Delhi",
                "nearest_subregion": "delhi_ncr",
                "quality_score": 99.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 2,
                "name": "Delhi Top 2",
                "nearest_target_city": "Delhi",
                "nearest_subregion": "delhi_ncr",
                "quality_score": 98.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 3,
                "name": "Ambala North",
                "nearest_target_city": "Ambala",
                "nearest_subregion": "north_haryana",
                "quality_score": 90.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 4,
                "name": "Chandigarh Tricity",
                "nearest_target_city": "Chandigarh",
                "nearest_subregion": "chandigarh_tricity",
                "quality_score": 89.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 5,
                "name": "Hisar West",
                "nearest_target_city": "Hisar",
                "nearest_subregion": "central_west_haryana",
                "quality_score": 88.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 6,
                "name": "Gurugram NCR",
                "nearest_target_city": "Gurugram",
                "nearest_subregion": "haryana_ncr",
                "quality_score": 91.0,
            }
        ),
    ]
    recommended, _ = recommend_stations(audited, cfg)
    subregions = {s.nearest_subregion for s in recommended}
    assert subregions == {
        "delhi_ncr",
        "north_haryana",
        "chandigarh_tricity",
        "central_west_haryana",
        "haryana_ncr",
    }
    assert [s.location_id for s in recommended[:5]] == [1, 6, 3, 4, 5]


def test_end_to_end_discovery_pipeline_with_mocked_http(tmp_path: Path) -> None:
    base_cfg = load_config()
    small_cfg: AppConfig = base_cfg.model_copy(
        update={
            "regions": RegionsConfig(
                cities=[
                    CityTarget(
                        name="Ambala",
                        state="Haryana",
                        subregion="north_haryana",
                        latitude=30.3782,
                        longitude=76.7767,
                    ),
                    CityTarget(
                        name="Kurukshetra",
                        state="Haryana",
                        subregion="north_haryana",
                        latitude=29.9695,
                        longitude=76.8783,
                    ),
                ]
            ),
            "coverage_discovery": base_cfg.coverage_discovery.model_copy(
                update={"min_metadata_span_days": 30, "audit_lookback_days": 10}
            ),
        }
    )

    loc_payload = json.loads(
        (FIXTURES_DIR / "openaq_locations_sample.json").read_text(encoding="utf-8")
    )
    hours_payload = json.loads(
        (FIXTURES_DIR / "openaq_hours_sample.json").read_text(encoding="utf-8")
    )

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/locations"):
            return httpx.Response(200, json=loc_payload)
        if request.url.path.endswith("/sensors/800001/hours"):
            page = request.url.params.get("page", "1")
            payload: dict[str, Any] = (
                hours_payload if page == "1" else {"meta": {"found": 0}, "results": []}
            )
            return httpx.Response(200, json=payload)
        return httpx.Response(404)

    http_client = httpx.Client(
        base_url="https://api.openaq.org/v3",
        transport=httpx.MockTransport(_handler),
    )

    with OpenAQDiscoveryClient(
        api_key=SecretStr("fixture-key"),
        config=small_cfg.apis.openaq,
        cache_dir=tmp_path / "cache",
        http_client=http_client,
        min_request_interval_seconds=0.0,
    ) as client:
        md_out = tmp_path / "coverage_report.md"
        json_out = tmp_path / "coverage_summary.json"
        report = discover_and_evaluate_coverage(
            client=client,
            config=small_cfg,
            now_utc=datetime(2025, 11, 2, 0, 0, tzinfo=UTC),
            output_md=md_out,
            output_json=json_out,
        )

    assert report.discovered_pm25_stations_count == 2
    # Mobile station 900002 is excluded from hourly audit.
    assert report.audited_stations_count == 1
    assert md_out.exists()
    assert json_out.exists()
    assert "Fixture North Station" in md_out.read_text(encoding="utf-8")


def test_build_station_candidates_handles_nearby_overlap() -> None:
    cfg = load_config()
    loc_payload = json.loads(
        (FIXTURES_DIR / "openaq_locations_sample.json").read_text(encoding="utf-8")
    )
    loc = OpenAQLocation.model_validate(loc_payload["results"][0])
    cands = build_station_candidates({"Ambala": [loc], "Panchkula": [loc]}, cfg.regions.cities)
    assert len(cands) == 1
    assert cands[0].nearest_target_city == "Ambala"
    assert "Ambala" in cands[0].covered_target_cities


def test_cli_missing_openaq_key_exits_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAQ_API_KEY", raising=False)
    empty_env = tmp_path / ".env"
    empty_env.write_text("OPENAQ_API_KEY=\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["discover-coverage", "--env-file", str(empty_env)])
    assert result.exit_code == 1
    assert "Missing OPENAQ_API_KEY" in result.output
