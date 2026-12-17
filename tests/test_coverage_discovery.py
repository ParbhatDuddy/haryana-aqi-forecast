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
    OpenAQRequestError,
    StationAuditMetrics,
    StationCandidate,
    analyze_hourly_coverage,
    build_station_candidates,
    classify_station_jurisdiction,
    discover_and_evaluate_coverage,
    haversine_km,
    recommend_stations,
    select_candidates_for_audit,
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
        provider_reliability_tier="reference",
        jurisdiction_state="Haryana",
        jurisdiction_city="Karnal",
        jurisdiction_subregion="north_haryana",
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
        "provider_reliability_tier": "reference",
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
                "jurisdiction_state": "Delhi",
                "jurisdiction_city": "Delhi",
                "jurisdiction_subregion": "delhi_ncr",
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
                "jurisdiction_state": "Delhi",
                "jurisdiction_city": "Delhi",
                "jurisdiction_subregion": "delhi_ncr",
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
                "jurisdiction_state": "Haryana",
                "jurisdiction_city": "Ambala",
                "jurisdiction_subregion": "north_haryana",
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
                "jurisdiction_state": "Chandigarh",
                "jurisdiction_city": "Chandigarh",
                "jurisdiction_subregion": "chandigarh_tricity",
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
                "jurisdiction_state": "Haryana",
                "jurisdiction_city": "Hisar",
                "jurisdiction_subregion": "central_west_haryana",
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
                "jurisdiction_state": "Haryana",
                "jurisdiction_city": "Gurugram",
                "jurisdiction_subregion": "haryana_ncr",
                "nearest_target_city": "Gurugram",
                "nearest_subregion": "haryana_ncr",
                "quality_score": 91.0,
            }
        ),
    ]
    recommended, _ = recommend_stations(audited, cfg)
    subregions = {s.jurisdiction_subregion for s in recommended}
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


def test_recommend_stations_includes_tier2_when_fewer_strict_qualify() -> None:
    cfg = load_config()
    base = {
        "nearest_distance_km": 2.0,
        "covered_target_cities": ["City"],
        "latitude": 29.0,
        "longitude": 77.0,
        "owner_name": "HSPCB",
        "provider_name": "CPCB",
        "provider_reliability_tier": "reference",
        "primary_pm25_sensor_id": 1,
        "available_pollutants": ["pm25", "pm10"],
        "actual_first_utc": datetime(2025, 2, 19, tzinfo=UTC),
        "actual_last_utc": datetime(2026, 12, 15, tzinfo=UTC),
        "actual_first_ist": "2025-02-19 05:30 IST",
        "actual_last_ist": "2026-12-15 05:30 IST",
        "span_days": 664.0,
        "span_years": 1.82,
        "recent_gap_days": 1.0,
        "total_grid_hours": 15936,
        "observed_hours": 14800,
        "missing_hours": 1136,
        "overall_missing_pct": 7.1,
        "monthly_missing_pct": {"2026-11": 4.0},
        "median_monthly_missing_pct": 6.0,
        "max_monthly_missing_pct": 14.0,
        "num_outages": 10,
        "median_outage_hours": 2.0,
        "p95_outage_hours": 8.0,
        "max_outage_hours": 18,
        "out_of_range_hours": 0,
        "out_of_range_pct": 0.0,
        "stuck_sensor_hours": 0,
        "stuck_sensor_pct": 0.0,
        "usable_hours": 14800,
        "usable_pct": 92.8,
        "stubble_season_completeness_pct": {"2025-OctNov": 95.0, "2026-OctNov": 96.0},
        "stubble_seasons_ge_50pct": 2,
        "stubble_seasons_ge_75pct": 2,
        "meets_strict_target": False,
    }
    audited = [
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 8118,
                "name": "Strict AirNow",
                "jurisdiction_state": "Delhi",
                "jurisdiction_city": "Delhi",
                "jurisdiction_subregion": "delhi_ncr",
                "nearest_target_city": "Delhi",
                "nearest_subregion": "delhi_ncr",
                "span_years": 2.95,
                "meets_strict_target": True,
                "quality_score": 98.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 233415,
                "name": "Sector 22 Chandigarh",
                "jurisdiction_state": "Chandigarh",
                "jurisdiction_city": "Chandigarh",
                "jurisdiction_subregion": "chandigarh_tricity",
                "nearest_target_city": "Chandigarh",
                "nearest_subregion": "chandigarh_tricity",
                "quality_score": 94.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 10910,
                "name": "Karnal Sector-12",
                "jurisdiction_state": "Haryana",
                "jurisdiction_city": "Karnal",
                "jurisdiction_subregion": "north_haryana",
                "nearest_target_city": "Karnal",
                "nearest_subregion": "north_haryana",
                "span_years": 1.2,
                "quality_score": 89.0,
            }
        ),
        StationAuditMetrics.model_validate(
            {
                **base,
                "location_id": 6952,
                "name": "Sirsa F-Block",
                "jurisdiction_state": "Haryana",
                "jurisdiction_city": "Sirsa",
                "jurisdiction_subregion": "central_west_haryana",
                "nearest_target_city": "Sirsa",
                "nearest_subregion": "central_west_haryana",
                "span_years": 1.2,
                "quality_score": 87.0,
            }
        ),
    ]
    recommended, _ = recommend_stations(audited, cfg)
    assert len(recommended) == 4
    assert recommended[0].location_id == 8118
    assert recommended[0].recommendation_reason.startswith("[Tier 1 Ref >=2y]")
    assert all(st.recommendation_reason.startswith("[Tier 2 Ref") for st in recommended[1:])


def test_http_408_exhaustion_bounded_backoff_and_jitter(tmp_path: Path) -> None:
    cfg = load_config()
    openaq_cfg = cfg.apis.openaq.model_copy(
        update={
            "max_retries": 3,
            "backoff_base_seconds": 4.0,
            "max_backoff_seconds": 10.0,
        }
    )
    sleeps: list[float] = []

    with respx.mock(base_url="https://api.openaq.org/v3") as router:
        route = router.get("/sensors/14248667/hours").mock(
            return_value=httpx.Response(408, json={"detail": "Request Timeout"})
        )
        with (
            OpenAQDiscoveryClient(
                api_key=SecretStr("dummy-key"),
                config=openaq_cfg,
                cache_dir=tmp_path / "cache",
                sleep_fn=sleeps.append,
                jitter_fn=lambda lo, hi: (lo + hi) / 2.0,
                min_request_interval_seconds=0.0,
            ) as client,
            pytest.raises(OpenAQRequestError) as exc_info,
        ):
            client.fetch_sensor_hours(
                14248667,
                datetime_from=datetime(2025, 11, 1, tzinfo=UTC),
                datetime_to=datetime(2025, 11, 2, tzinfo=UTC),
            )

    assert route.call_count == 4  # initial attempt + 3 retries
    assert exc_info.value.status_code == 408
    assert exc_info.value.retry_count == 3
    # Attempt 0: 4.0 + 0.5 = 4.5; Attempt 1: 8.0 + 1.0 = 9.0; Attempt 2: capped at 10.0
    assert sleeps == [4.5, 9.0, 10.0]
    # Failed 408 response must never be cached.
    assert list((tmp_path / "cache").glob("*.json")) == []


def test_successful_retry_across_408_503_504_and_retry_after(tmp_path: Path) -> None:
    cfg = load_config()
    openaq_cfg = cfg.apis.openaq.model_copy(update={"max_retries": 4, "backoff_base_seconds": 1.0})
    hours_payload = json.loads(
        (FIXTURES_DIR / "openaq_hours_sample.json").read_text(encoding="utf-8")
    )
    sleeps: list[float] = []

    with respx.mock(base_url="https://api.openaq.org/v3") as router:
        route = router.get("/sensors/800001/hours").mock(
            side_effect=[
                httpx.Response(408, json={"detail": "timeout"}),
                httpx.Response(503, headers={"Retry-After": "3"}, json={"detail": "unavailable"}),
                httpx.Response(504, json={"detail": "gateway timeout"}),
                httpx.Response(200, json=hours_payload),
            ]
        )
        with OpenAQDiscoveryClient(
            api_key=SecretStr("dummy-key"),
            config=openaq_cfg,
            cache_dir=tmp_path / "cache",
            sleep_fn=sleeps.append,
            jitter_fn=lambda _lo, _hi: 0.0,
            min_request_interval_seconds=0.0,
        ) as client:
            first = client.fetch_sensor_hours(
                800001,
                datetime_from=datetime(2025, 11, 1, tzinfo=UTC),
                datetime_to=datetime(2025, 11, 2, tzinfo=UTC),
            )
            # Second call must reuse cached page with zero extra HTTP calls.
            second = client.fetch_sensor_hours(
                800001,
                datetime_from=datetime(2025, 11, 1, tzinfo=UTC),
                datetime_to=datetime(2025, 11, 2, tzinfo=UTC),
            )

    assert len(first) == 3
    assert len(second) == 3
    assert route.call_count == 4
    assert sleeps == [1.0, 3.0, 4.0]


def test_partial_hourly_cache_preserved_and_resumed_after_408(tmp_path: Path) -> None:
    cfg = load_config()
    openaq_cfg = cfg.apis.openaq.model_copy(update={"max_retries": 1, "max_limit": 2})
    hours_payload = json.loads(
        (FIXTURES_DIR / "openaq_hours_sample.json").read_text(encoding="utf-8")
    )
    page1_payload: dict[str, Any] = {
        "meta": {"found": 3, "limit": 2, "page": 1},
        "results": hours_payload["results"][:2],
    }
    page2_payload: dict[str, Any] = {
        "meta": {"found": 3, "limit": 2, "page": 2},
        "results": hours_payload["results"][2:],
    }
    cache_dir = tmp_path / "cache"
    requested_pages: list[str] = []

    def _run1_handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        requested_pages.append(f"run1:p{page}")
        if page == "1":
            return httpx.Response(200, json=page1_payload)
        return httpx.Response(408, json={"detail": "timeout on page 2"})

    client1 = httpx.Client(
        base_url="https://api.openaq.org/v3",
        transport=httpx.MockTransport(_run1_handler),
    )
    with (
        OpenAQDiscoveryClient(
            api_key=SecretStr("dummy-key"),
            config=openaq_cfg,
            cache_dir=cache_dir,
            http_client=client1,
            sleep_fn=lambda _s: None,
            min_request_interval_seconds=0.0,
        ) as c1,
        pytest.raises(OpenAQRequestError),
    ):
        c1.fetch_sensor_hours(
            14248667,
            datetime_from=datetime(2025, 11, 1, tzinfo=UTC),
            datetime_to=datetime(2025, 11, 2, tzinfo=UTC),
        )

    assert requested_pages == ["run1:p1", "run1:p2", "run1:p2"]
    assert len(list(cache_dir.glob("sensors_14248667_hours_*.json"))) == 1

    def _run2_handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page", "1")
        requested_pages.append(f"run2:p{page}")
        if page == "2":
            return httpx.Response(200, json=page2_payload)
        return httpx.Response(500)

    client2 = httpx.Client(
        base_url="https://api.openaq.org/v3",
        transport=httpx.MockTransport(_run2_handler),
    )
    with OpenAQDiscoveryClient(
        api_key=SecretStr("dummy-key"),
        config=openaq_cfg,
        cache_dir=cache_dir,
        http_client=client2,
        sleep_fn=lambda _s: None,
        min_request_interval_seconds=0.0,
    ) as c2:
        records = c2.fetch_sensor_hours(
            14248667,
            datetime_from=datetime(2025, 11, 1, tzinfo=UTC),
            datetime_to=datetime(2025, 11, 2, tzinfo=UTC),
        )

    assert len(records) == 3
    # Page 1 was NOT re-downloaded in run 2; only page 2 hit the network.
    assert requested_pages == ["run1:p1", "run1:p2", "run1:p2", "run2:p2"]


def test_discovery_continues_after_sensor_408_and_distinguishes_failures(tmp_path: Path) -> None:
    base_cfg = load_config()
    small_cfg: AppConfig = base_cfg.model_copy(
        update={
            "apis": base_cfg.apis.model_copy(
                update={"openaq": base_cfg.apis.openaq.model_copy(update={"max_retries": 2})}
            ),
            "regions": RegionsConfig(
                cities=[
                    CityTarget(
                        name="Panipat",
                        state="Haryana",
                        subregion="central_west_haryana",
                        latitude=29.39,
                        longitude=76.97,
                    )
                ]
            ),
            "coverage_discovery": base_cfg.coverage_discovery.model_copy(
                update={"min_metadata_span_days": 30, "audit_lookback_days": 10}
            ),
        }
    )

    hours_payload = json.loads(
        (FIXTURES_DIR / "openaq_hours_sample.json").read_text(encoding="utf-8")
    )
    locations_payload = {
        "meta": {"found": 4},
        "results": [
            {
                "id": 6958,
                "name": "Sector-18, Panipat - HSPCB",
                "isMobile": False,
                "isMonitor": True,
                "coordinates": {"latitude": 29.435, "longitude": 76.975},
                "sensors": [
                    {
                        "id": 14248667,
                        "name": "pm25 ug/m3",
                        "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                    }
                ],
                "datetimeFirst": {"utc": "2024-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2025-11-02T00:00:00Z"},
            },
            {
                "id": 900010,
                "name": "Healthy Neighbor Station",
                "isMobile": False,
                "isMonitor": True,
                "coordinates": {"latitude": 29.40, "longitude": 76.98},
                "sensors": [
                    {
                        "id": 800010,
                        "name": "pm25 ug/m3",
                        "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                    }
                ],
                "datetimeFirst": {"utc": "2024-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2025-11-02T00:00:00Z"},
            },
            {
                "id": 900011,
                "name": "Zero Obs Active Station",
                "isMobile": False,
                "isMonitor": True,
                "coordinates": {"latitude": 29.41, "longitude": 76.99},
                "sensors": [
                    {
                        "id": 800011,
                        "name": "pm25 ug/m3",
                        "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                    }
                ],
                "datetimeFirst": {"utc": "2024-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2025-11-02T00:00:00Z"},
            },
            {
                "id": 900012,
                "name": "Legacy Inactive Station",
                "isMobile": False,
                "isMonitor": True,
                "coordinates": {"latitude": 29.42, "longitude": 77.00},
                "sensors": [
                    {
                        "id": 800012,
                        "name": "pm25 ug/m3",
                        "parameter": {"id": 2, "name": "pm25", "units": "µg/m³"},
                    }
                ],
                "datetimeFirst": {"utc": "2022-01-01T00:00:00Z"},
                "datetimeLast": {"utc": "2022-01-10T00:00:00Z"},
            },
        ],
    }

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/locations"):
            return httpx.Response(200, json=locations_payload)
        if "/sensors/14248667/hours" in request.url.path:
            return httpx.Response(408, json={"detail": "timeout"})
        if "/sensors/800010/hours" in request.url.path:
            page = request.url.params.get("page", "1")
            return httpx.Response(
                200,
                json=hours_payload if page == "1" else {"meta": {"found": 0}, "results": []},
            )
        if "/sensors/800011/hours" in request.url.path:
            return httpx.Response(200, json={"meta": {"found": 0}, "results": []})
        return httpx.Response(404)

    http_client = httpx.Client(
        base_url="https://api.openaq.org/v3",
        transport=httpx.MockTransport(_handler),
    )

    md_out = tmp_path / "coverage_report.md"
    json_out = tmp_path / "coverage_summary.json"
    with OpenAQDiscoveryClient(
        api_key=SecretStr("fixture-key"),
        config=small_cfg.apis.openaq,
        cache_dir=tmp_path / "cache",
        http_client=http_client,
        sleep_fn=lambda _s: None,
        min_request_interval_seconds=0.0,
    ) as client:
        report = discover_and_evaluate_coverage(
            client=client,
            config=small_cfg,
            now_utc=datetime(2025, 11, 2, 0, 0, tzinfo=UTC),
            output_md=md_out,
            output_json=json_out,
        )

    assert report.failed_audits_count == 1
    assert len(report.failed_audits) == 1
    failed = report.failed_audits[0]
    assert failed.location_id == 6958
    assert failed.sensor_id == 14248667
    assert failed.error_code == 408
    assert failed.retry_count == 2

    # 900010 and 900011 completed; 6958 is NOT marked as audited or zero-obs.
    audited_ids = {s.location_id for s in report.audited_stations}
    assert audited_ids == {900010, 900011}
    assert 6958 not in audited_ids
    assert report.city_summaries[0].audited_station_ids == [900010, 900011]
    assert report.city_summaries[0].failed_station_ids == [6958]

    assert md_out.exists()
    assert json_out.exists()
    md_text = md_out.read_text(encoding="utf-8")
    assert "## Failed Sensor Audits" in md_text
    assert (
        "| 6958 | Sector-18, Panipat - HSPCB | Panipat (Haryana) | 14248667 | 0/1 | 408 | 2 |"
        in md_text
    )
    assert "900011 (Zero Obs Active Station, Panipat)" in md_text
    assert (
        "6958 (Sector-18, Panipat - HSPCB"
        not in md_text.split("## Failed Sensor Audits")[1].split("## Inactive")[1]
    )


def test_jurisdiction_classification_and_stale_exclusion() -> None:
    cfg = load_config()
    sonipat_target = next(c for c in cfg.regions.cities if c.name == "Sonipat")
    faridabad_target = next(c for c in cfg.regions.cities if c.name == "Faridabad")
    gurugram_target = next(c for c in cfg.regions.cities if c.name == "Gurugram")

    # Delhi DPCC station closest to Sonipat center must remain Delhi, not Haryana!
    narela = OpenAQLocation.model_validate(
        {
            "id": 10485,
            "name": "Narela, Delhi - DPCC",
            "owner": {"name": "Delhi Pollution Control Committee"},
            "provider": {"name": "CPCB"},
            "coordinates": {"latitude": 28.8228, "longitude": 77.1020},
            "sensors": [],
        }
    )
    assert classify_station_jurisdiction(narela, sonipat_target) == (
        "Delhi",
        "Delhi",
        "delhi_ncr",
        "reference",
    )

    karni = OpenAQLocation.model_validate(
        {
            "id": 6934,
            "name": "Dr. Karni Singh Shooting Range, Delhi - DPCC",
            "owner": {"name": "Delhi Pollution Control Committee"},
            "provider": {"name": "CPCB"},
            "coordinates": {"latitude": 28.4986, "longitude": 77.2648},
            "sensors": [],
        }
    )
    assert classify_station_jurisdiction(karni, faridabad_target) == (
        "Delhi",
        "Delhi",
        "delhi_ncr",
        "reference",
    )

    gwal_pahari = OpenAQLocation.model_validate(
        {
            "id": 10921,
            "name": "NISE Gwal Pahari, Gurugram - IMD",
            "owner": {"name": "India Meteorological Department"},
            "provider": {"name": "CPCB"},
            "coordinates": {"latitude": 28.4227, "longitude": 77.1489},
            "sensors": [],
        }
    )
    assert classify_station_jurisdiction(gwal_pahari, gurugram_target) == (
        "Haryana",
        "Gurugram",
        "haryana_ncr",
        "reference",
    )

    # Stale metadata stations must not consume audit slots ahead of active Gurugram stations.
    ref_utc = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
    stale_cand = StationCandidate(
        location_id=10905,
        name="Stale Kaithal",
        locality=None,
        latitude=29.8,
        longitude=76.4,
        is_mobile=False,
        is_monitor=True,
        owner_name="Unknown",
        provider_name="caaqm",
        provider_reliability_tier="legacy",
        jurisdiction_state="Haryana",
        jurisdiction_city="Kaithal",
        jurisdiction_subregion="north_haryana",
        available_pollutants=["pm25"],
        pm25_sensor_ids=[1],
        primary_pm25_sensor_id=1,
        nearest_target_city="Kaithal",
        nearest_subregion="north_haryana",
        nearest_distance_km=1.0,
        covered_target_cities=["Kaithal"],
        metadata_first_utc=datetime(2019, 1, 1, tzinfo=UTC),
        metadata_last_utc=datetime(2022, 10, 31, tzinfo=UTC),
        metadata_span_days=1399.0,
    )
    active_ggn = StationCandidate(
        location_id=10921,
        name="NISE Gwal Pahari, Gurugram - IMD",
        locality=None,
        latitude=28.4227,
        longitude=77.1489,
        is_mobile=False,
        is_monitor=True,
        owner_name="India Meteorological Department",
        provider_name="CPCB",
        provider_reliability_tier="reference",
        jurisdiction_state="Haryana",
        jurisdiction_city="Gurugram",
        jurisdiction_subregion="haryana_ncr",
        available_pollutants=["pm25", "no2"],
        pm25_sensor_ids=[12235707],
        primary_pm25_sensor_id=12235707,
        nearest_target_city="Gurugram",
        nearest_subregion="haryana_ncr",
        nearest_distance_km=12.6,
        covered_target_cities=["Gurugram"],
        metadata_first_utc=datetime(2018, 11, 16, tzinfo=UTC),
        metadata_last_utc=datetime(2026, 12, 16, tzinfo=UTC),
        metadata_span_days=2952.0,
    )
    selected = select_candidates_for_audit([stale_cand, active_ggn], cfg, reference_utc=ref_utc)
    assert [c.location_id for c in selected] == [10921]


def test_chunked_hours_90d_windows_dedup_and_resume(tmp_path: Path) -> None:
    cfg = load_config()
    openaq_cfg = cfg.apis.openaq.model_copy(update={"max_retries": 1})
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 7, 20, 0, 0, tzinfo=UTC)  # 200 days -> 3 chunks (90 + 90 + 20)
    boundary_ts = datetime(2025, 4, 1, 0, 0, tzinfo=UTC)  # exact boundary between chunk 1 & 2

    def _rec(ts_end: datetime, val: float) -> dict[str, Any]:
        return {
            "value": val,
            "period": {
                "datetimeFrom": {
                    "utc": (ts_end - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
                },
                "datetimeTo": {"utc": ts_end.isoformat().replace("+00:00", "Z")},
            },
        }

    calls_run1: list[tuple[str, str]] = []

    def _run1(request: httpx.Request) -> httpx.Response:
        f_iso = request.url.params["datetime_from"]
        t_iso = request.url.params["datetime_to"]
        calls_run1.append((f_iso, t_iso))
        if f_iso.startswith("2025-01-01"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        _rec(datetime(2025, 1, 1, 1, 30, tzinfo=UTC), 50.0),
                        _rec(boundary_ts, 60.0),
                    ]
                },
            )
        if f_iso.startswith("2025-04-01"):
            # Fails on chunk 2 with 408
            return httpx.Response(408, json={"detail": "timeout"})
        return httpx.Response(
            200,
            json={"results": [_rec(datetime(2025, 7, 10, 2, 30, tzinfo=UTC), 70.0)]},
        )

    cache_dir = tmp_path / "cache"
    c1_http = httpx.Client(
        base_url="https://api.openaq.org/v3",
        transport=httpx.MockTransport(_run1),
    )
    with OpenAQDiscoveryClient(
        api_key=SecretStr("key"),
        config=openaq_cfg,
        cache_dir=cache_dir,
        http_client=c1_http,
        sleep_fn=lambda _s: None,
        min_request_interval_seconds=0.0,
    ) as c1:
        res1 = c1.fetch_sensor_hours_chunked(
            999,
            datetime_from=start,
            datetime_to=end,
            chunk_days=90,
            max_failed_chunks=2,
        )

    assert res1.total_chunks == 3
    assert res1.completed_chunks == 2
    assert len(res1.failed_chunks) == 1
    assert res1.failed_chunks[0].error_code == 408
    # Chunk 1 and chunk 3 cached on disk; chunk 2 not cached.
    assert len(list(cache_dir.glob("sensors_999_hours_*.json"))) == 2

    # Run 2: chunks 1 and 3 must come from cache (0 HTTP calls), chunk 2 recovers and includes
    # boundary_ts duplicate which must be deduplicated cleanly across chunks.
    calls_run2: list[tuple[str, str]] = []

    def _run2(request: httpx.Request) -> httpx.Response:
        f_iso = request.url.params["datetime_from"]
        t_iso = request.url.params["datetime_to"]
        calls_run2.append((f_iso, t_iso))
        if f_iso.startswith("2025-04-01"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        _rec(boundary_ts, 60.0),  # boundary overlap with chunk 1
                        _rec(datetime(2025, 5, 1, 3, 30, tzinfo=UTC), 65.0),
                    ]
                },
            )
        return httpx.Response(500)

    c2_http = httpx.Client(
        base_url="https://api.openaq.org/v3",
        transport=httpx.MockTransport(_run2),
    )
    with OpenAQDiscoveryClient(
        api_key=SecretStr("key"),
        config=openaq_cfg,
        cache_dir=cache_dir,
        http_client=c2_http,
        sleep_fn=lambda _s: None,
        min_request_interval_seconds=0.0,
    ) as c2:
        res2 = c2.fetch_sensor_hours_chunked(
            999,
            datetime_from=start,
            datetime_to=end,
            chunk_days=90,
            max_failed_chunks=2,
        )

    assert len(calls_run2) == 1
    assert calls_run2[0][0].startswith("2025-04-01")
    assert res2.completed_chunks == 3
    assert res2.failed_chunks == []
    # Exact 4 unique records (boundary overlap deduplicated)
    assert len(res2.records) == 4
