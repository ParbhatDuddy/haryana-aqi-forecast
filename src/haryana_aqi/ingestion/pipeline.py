"""End-to-end Phase 1 ingestion pipeline for backfill and incremental updates."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from haryana_aqi.config import AppConfig, EnvSettings, StationsConfig
from haryana_aqi.ingestion.firms_client import (
    FirmsCanonicalDetection,
    FirmsRawDetection,
    NasaFirmsClient,
    match_sp_and_nrt,
    plan_firms_date_chunks,
)
from haryana_aqi.ingestion.open_meteo_client import (
    ArchiveWeatherRecord,
    CamsAirQualityRecord,
    OpenMeteoIngestionClient,
    OperationalForecastRecord,
)
from haryana_aqi.ingestion.openaq_client import (
    OpenAQFailedChunk,
    OpenAQIngestionClient,
    RawOpenAQObservation,
)
from haryana_aqi.ingestion.qc import (
    AuxPollutantObservation,
    CanonicalOpenAQObservation,
    build_canonical_pm25_observations,
)
from haryana_aqi.ingestion.schemas import (
    validate_archive_weather_rows,
    validate_aux_pollutant_rows,
    validate_cams_rows,
    validate_canonical_openaq_rows,
    validate_firms_canonical_rows,
    validate_firms_raw_rows,
    validate_operational_forecast_rows,
    validate_raw_openaq_rows,
)
from haryana_aqi.progress import NullProgressReporter, ProgressReporter
from haryana_aqi.storage.duckdb_views import refresh_duckdb_views
from haryana_aqi.storage.parquet_store import (
    IngestionManifest,
    load_ingestion_manifest,
    read_parquet_models,
    save_ingestion_manifest,
    upsert_parquet_models,
)
from haryana_aqi.timestamps import ensure_utc

logger = logging.getLogger(__name__)


def _load_preceding_openaq_context(
    *,
    processed_dir: Path,
    min_start_utc: datetime,
    max_end_utc: datetime,
) -> tuple[
    dict[int, list[RawOpenAQObservation]], dict[int, dict[str, dict[datetime, float | None]]]
]:
    """Load up to `min_start_utc..max_end_utc` raw/aux context from existing Parquet files."""
    raw_by_station: dict[int, list[RawOpenAQObservation]] = {}
    aux_by_station: dict[int, dict[str, dict[datetime, float | None]]] = {}

    raw_pq = processed_dir / "openaq_raw_observations.parquet"
    if raw_pq.exists():
        con = duckdb.connect(":memory:")
        try:
            con.execute("SET TimeZone='UTC'")
            cur = con.execute(
                "SELECT * FROM read_parquet(?) "
                "WHERE raw_minute_utc = 30 AND raw_period_end_utc >= ? AND raw_period_end_utc < ?",
                [str(raw_pq.resolve()), min_start_utc, max_end_utc],
            )
            cols = [d[0] for d in (cur.description or [])]
            for tup in cur.fetchall():
                row_d = dict(zip(cols, tup, strict=True))
                if isinstance(row_d.get("raw_period_end_utc"), datetime):
                    row_d["raw_period_end_utc"] = ensure_utc(row_d["raw_period_end_utc"])
                if isinstance(row_d.get("raw_period_start_utc"), datetime):
                    row_d["raw_period_start_utc"] = ensure_utc(row_d["raw_period_start_utc"])
                if isinstance(row_d.get("ingested_at_utc"), datetime):
                    row_d["ingested_at_utc"] = ensure_utc(row_d["ingested_at_utc"])
                obs = RawOpenAQObservation.model_validate(row_d)
                raw_by_station.setdefault(obs.location_id, []).append(obs)
        finally:
            con.close()

    aux_pq = processed_dir / "openaq_aux_pollutants.parquet"
    if aux_pq.exists():
        con = duckdb.connect(":memory:")
        try:
            con.execute("SET TimeZone='UTC'")
            cur = con.execute(
                "SELECT location_id, parameter, canonical_timestamp_utc, raw_value "
                "FROM read_parquet(?) "
                "WHERE canonical_timestamp_utc >= ? AND canonical_timestamp_utc < ?",
                [str(aux_pq.resolve()), min_start_utc, max_end_utc],
            )
            for loc_id, param, ts_raw, val in cur.fetchall():
                ts_utc = ensure_utc(ts_raw)
                aux_by_station.setdefault(int(loc_id), {}).setdefault(str(param), {})[ts_utc] = val
        finally:
            con.close()

    return raw_by_station, aux_by_station


def _ingest_openaq_for_stations(
    *,
    openaq_client: OpenAQIngestionClient,
    config: AppConfig,
    stations_cfg: StationsConfig,
    window_start_map: dict[int, datetime],
    window_end_utc: datetime,
    ingested_at_utc: datetime,
    reporter: ProgressReporter,
    context_raw_by_station: dict[int, list[RawOpenAQObservation]] | None = None,
    context_aux_by_station: dict[int, dict[str, dict[datetime, float | None]]] | None = None,
) -> tuple[
    list[RawOpenAQObservation],
    list[AuxPollutantObservation],
    list[CanonicalOpenAQObservation],
    list[OpenAQFailedChunk],
]:
    ing_cfg = config.ingestion
    all_raw: list[RawOpenAQObservation] = []
    all_aux: list[AuxPollutantObservation] = []
    failed_chunks: list[OpenAQFailedChunk] = []

    raw_by_station: dict[int, list[RawOpenAQObservation]] = {}
    failed_by_station: dict[int, list[tuple[datetime, datetime]]] = {}
    aux_map_by_station: dict[int, dict[str, dict[datetime, float | None]]] = {}

    reporter.start_task(
        "openaq",
        source="OpenAQ",
        operation="Fetching hourly PM2.5 & aux sensors",
        total=len(stations_cfg.stations),
    )
    for st in stations_cfg.stations:
        w_start = window_start_map[st.location_id]
        pm25_res = openaq_client.fetch_sensor_hours(
            location_id=st.location_id,
            sensor_id=st.primary_pm25_sensor_id,
            parameter="pm25",
            default_units="ug/m3",
            provider_name=st.provider,
            datetime_from=w_start,
            datetime_to=window_end_utc,
            chunk_days=ing_cfg.openaq_chunk_days,
            max_pages_per_chunk=ing_cfg.openaq_max_pages_per_chunk,
            max_failed_chunks=ing_cfg.openaq_max_failed_chunks_per_sensor,
            canonical_minute_utc=30,
            ingested_at_utc=ingested_at_utc,
        )
        raw_by_station[st.location_id] = pm25_res.raw_observations
        all_raw.extend(pm25_res.raw_observations)
        failed_chunks.extend(pm25_res.failed_chunks)
        failed_by_station[st.location_id] = [
            (fc.chunk_start_utc, fc.chunk_end_utc) for fc in pm25_res.failed_chunks
        ]

        # Discover and fetch co-located aux pollutants (pm10, no2) for corroboration & storage.
        station_aux: dict[str, dict[datetime, float | None]] = {}
        if not st.pm25_only and st.aux_pollutants:
            loc_meta = openaq_client.fetch_location_metadata(st.location_id)
            if loc_meta is not None:
                wanted = {p.lower() for p in st.aux_pollutants} & {"pm10", "no2"}
                for sen in loc_meta.sensors:
                    pname = sen.parameter.name.lower()
                    if pname not in wanted or sen.id == st.primary_pm25_sensor_id:
                        continue
                    aux_res = openaq_client.fetch_sensor_hours(
                        location_id=st.location_id,
                        sensor_id=sen.id,
                        parameter=pname,
                        default_units=sen.parameter.units or "ug/m3",
                        provider_name=st.provider,
                        datetime_from=w_start,
                        datetime_to=window_end_utc,
                        chunk_days=ing_cfg.openaq_chunk_days,
                        max_pages_per_chunk=ing_cfg.openaq_max_pages_per_chunk,
                        max_failed_chunks=ing_cfg.openaq_max_failed_chunks_per_sensor,
                        canonical_minute_utc=30,
                        ingested_at_utc=ingested_at_utc,
                    )
                    all_raw.extend(aux_res.raw_observations)
                    failed_chunks.extend(aux_res.failed_chunks)
                    p_series: dict[datetime, float | None] = {}
                    for obs in aux_res.raw_observations:
                        if obs.raw_minute_utc != 30:
                            continue
                        p_series[obs.raw_period_end_utc] = obs.raw_value
                        all_aux.append(
                            AuxPollutantObservation(
                                location_id=st.location_id,
                                sensor_id=sen.id,
                                parameter=pname,
                                units=obs.units,
                                canonical_timestamp_utc=obs.raw_period_end_utc,
                                raw_value=obs.raw_value,
                                clean_value=obs.raw_value
                                if (obs.raw_value is not None and obs.raw_value >= 0.0)
                                else None,
                                qc_flag="VALID"
                                if (obs.raw_value is not None and obs.raw_value >= 0.0)
                                else "NULL_OR_NEGATIVE",
                                is_usable=(obs.raw_value is not None and obs.raw_value >= 0.0),
                                ingested_at_utc=ingested_at_utc,
                            )
                        )
                    station_aux[pname] = p_series
        aux_map_by_station[st.location_id] = station_aux
        reporter.advance(
            "openaq",
            station=f"{st.location_id} ({st.city})",
            date_range=f"{w_start:%Y-%m-%d}..{window_end_utc:%Y-%m-%d}",
            retry_status=(
                f"{len(pm25_res.failed_chunks)} failed chunk(s)" if pm25_res.failed_chunks else ""
            ),
            fetched=len(pm25_res.raw_observations),
            failed=len(pm25_res.failed_chunks),
        )
    # Merge preceding boundary context with newly fetched observations for QC only.
    qc_raw_by_station: dict[int, list[RawOpenAQObservation]] = {}
    qc_start_by_station: dict[int, datetime] = {}
    for st in stations_cfg.stations:
        w_start = window_start_map[st.location_id]
        ctx_hours = max(st.qc.confirmed_run_hours * 2, 48)
        ctx_cutoff = w_start - timedelta(hours=ctx_hours)
        ctx_raw = [
            obs
            for obs in (context_raw_by_station or {}).get(st.location_id, [])
            if obs.sensor_id == st.primary_pm25_sensor_id
            and ctx_cutoff <= obs.raw_period_end_utc < w_start
        ]
        new_raw = raw_by_station.get(st.location_id, [])
        dedup_qc: dict[tuple[int, datetime, str], RawOpenAQObservation] = {
            (r.sensor_id, r.raw_period_end_utc, r.raw_record_hash): r for r in ctx_raw
        }
        for r in new_raw:
            dedup_qc[(r.sensor_id, r.raw_period_end_utc, r.raw_record_hash)] = r
        qc_raw_by_station[st.location_id] = list(dedup_qc.values())
        qc_start_by_station[st.location_id] = (
            min(r.raw_period_end_utc for r in ctx_raw) if ctx_raw else w_start
        )

        # Merge preceding aux context into station aux map for STUCK_CONFIRMED corroboration.
        ctx_aux = (context_aux_by_station or {}).get(st.location_id, {})
        st_aux = aux_map_by_station.setdefault(st.location_id, {})
        for param, ts_map in ctx_aux.items():
            merged_param = {ts: v for ts, v in ts_map.items() if ctx_cutoff <= ts < w_start}
            merged_param.update(st_aux.get(param, {}))
            st_aux[param] = merged_param

    # Build neighbor PM2.5 lookup from raw `:30Z` series for STUCK_CONFIRMED corroboration.
    neighbor_lookup = {
        st.location_id: (
            st,
            {
                obs.raw_period_end_utc: obs.raw_value
                for obs in qc_raw_by_station.get(st.location_id, [])
                if obs.raw_minute_utc == 30
            },
        )
        for st in stations_cfg.stations
    }

    all_canonical: list[CanonicalOpenAQObservation] = []
    for st in stations_cfg.stations:
        canon_rows = build_canonical_pm25_observations(
            station=st,
            raw_observations=qc_raw_by_station.get(st.location_id, []),
            qc_cfg=ing_cfg.qc,
            window_start_utc=qc_start_by_station[st.location_id],
            window_end_utc=window_end_utc,
            failed_chunk_windows=failed_by_station.get(st.location_id, ()),
            aux_series=aux_map_by_station.get(st.location_id),
            neighbor_series=neighbor_lookup,
            canonical_minute_utc=30,
            ingested_at_utc=ingested_at_utc,
        )
        all_canonical.extend(canon_rows)

    reporter.advance("openaq", step=0, processed=len(all_canonical))
    reporter.finish_task("openaq")
    return all_raw, all_aux, all_canonical, failed_chunks


def run_ingestion_pipeline(
    *,
    mode: str,
    config: AppConfig,
    stations_cfg: StationsConfig,
    env: EnvSettings,
    openaq_client: OpenAQIngestionClient | None = None,
    open_meteo_client: OpenMeteoIngestionClient | None = None,
    firms_client: NasaFirmsClient | None = None,
    end_utc: datetime | None = None,
    include_operational_forecasts: bool = True,
    progress: ProgressReporter | None = None,
) -> IngestionManifest:
    """Execute backfill or incremental Phase 1 ingestion across OpenAQ, Open-Meteo, and FIRMS."""
    reporter = progress or NullProgressReporter()
    now_utc = ensure_utc(end_utc or datetime.now(UTC)).replace(minute=0, second=0, microsecond=0)
    processed_dir = config.paths.processed_data_dir
    processed_dir.mkdir(parents=True, exist_ok=True)
    manifest_prev = load_ingestion_manifest(config.paths.ingestion_manifest_path)

    backfill_start = date.fromisoformat(config.ingestion.backfill_start_date)
    backfill_start_dt = datetime(
        backfill_start.year, backfill_start.month, backfill_start.day, 0, 0, 0, tzinfo=UTC
    )
    end_date = now_utc.date()

    # Determine per-station start windows (with 2-day overlap on incremental runs).
    openaq_starts: dict[int, datetime] = {}
    meteo_starts: dict[int, date] = {}
    cams_starts: dict[int, date] = {}
    for st in stations_cfg.stations:
        key = str(st.location_id)
        if mode == "latest" and manifest_prev is not None:
            prev_oaq = manifest_prev.openaq_watermarks_utc.get(key)
            openaq_starts[st.location_id] = (
                max(prev_oaq - timedelta(days=2), backfill_start_dt)
                if prev_oaq is not None
                else backfill_start_dt
            )
            prev_m = manifest_prev.open_meteo_archive_last_date.get(key)
            meteo_starts[st.location_id] = (
                max(date.fromisoformat(prev_m) - timedelta(days=2), backfill_start)
                if prev_m
                else backfill_start
            )
            prev_c = manifest_prev.cams_last_date.get(key)
            cams_starts[st.location_id] = (
                max(date.fromisoformat(prev_c) - timedelta(days=2), backfill_start)
                if prev_c
                else backfill_start
            )
        else:
            openaq_starts[st.location_id] = backfill_start_dt
            meteo_starts[st.location_id] = backfill_start
            cams_starts[st.location_id] = backfill_start

    owns_oaq = openaq_client is None
    owns_om = open_meteo_client is None
    owns_firms = firms_client is None

    oaq = openaq_client or (
        OpenAQIngestionClient(
            env.openaq_api_key,  # type: ignore[arg-type]
            config.apis.openaq,
            config.paths.raw_data_dir / "openaq",
            manifest_path=config.paths.cache_manifest_path,
        )
        if env.has_openaq_key()
        else None
    )
    om = open_meteo_client or OpenMeteoIngestionClient(
        config.apis.open_meteo,
        config.paths.raw_data_dir / "open_meteo",
        manifest_path=config.paths.cache_manifest_path,
    )
    firms = firms_client or (
        NasaFirmsClient(
            env.firms_map_key,  # type: ignore[arg-type]
            config.apis.nasa_firms,
            config.ingestion.firms,
            config.paths.raw_data_dir / "firms",
            manifest_path=config.paths.cache_manifest_path,
        )
        if env.has_firms_key()
        else None
    )

    row_counts: dict[str, int] = {}
    failed_openaq: list[OpenAQFailedChunk] = []
    openaq_watermarks: dict[str, datetime] = dict(
        manifest_prev.openaq_watermarks_utc if manifest_prev else {}
    )
    meteo_last: dict[str, str] = dict(
        manifest_prev.open_meteo_archive_last_date if manifest_prev else {}
    )
    cams_last: dict[str, str] = dict(manifest_prev.cams_last_date if manifest_prev else {})
    firms_last: dict[str, str] = dict(manifest_prev.firms_last_date if manifest_prev else {})

    def _make_retry_cb(task_key: str) -> Callable[[int, int, int | None, float], None]:
        def _cb(attempt: int, max_retries: int, status: int | None, delay: float) -> None:
            code_txt = f"HTTP {status}" if status is not None else "network error"
            reporter.advance(
                task_key,
                step=0,
                retry_status=f"retry {attempt}/{max_retries} ({code_txt}, {delay:.1f}s)",
                retries=1,
            )

        return _cb

    if oaq is not None:
        oaq.set_on_retry(_make_retry_cb("openaq"))
    om.set_on_retry(_make_retry_cb("open_meteo"))
    if firms is not None:
        firms.set_on_retry(_make_retry_cb("nasa_firms"))

    try:
        if oaq is not None:
            ctx_raw_map: dict[int, list[RawOpenAQObservation]] | None = None
            ctx_aux_map: dict[int, dict[str, dict[datetime, float | None]]] | None = None
            if mode == "latest" and openaq_starts:
                max_ctx_hours = max(
                    max(st.qc.confirmed_run_hours * 2, 48) for st in stations_cfg.stations
                )
                min_ctx_start = min(openaq_starts.values()) - timedelta(hours=max_ctx_hours)
                max_ctx_end = max(openaq_starts.values())
                ctx_raw_map, ctx_aux_map = _load_preceding_openaq_context(
                    processed_dir=processed_dir,
                    min_start_utc=min_ctx_start,
                    max_end_utc=max_ctx_end,
                )

            raw_obs, aux_obs, canon_obs, failed_openaq = _ingest_openaq_for_stations(
                openaq_client=oaq,
                config=config,
                stations_cfg=stations_cfg,
                window_start_map=openaq_starts,
                window_end_utc=now_utc,
                ingested_at_utc=now_utc,
                reporter=reporter,
                context_raw_by_station=ctx_raw_map,
                context_aux_by_station=ctx_aux_map,
            )
            reporter.start_task(
                "openaq_storage",
                source="OpenAQ Storage",
                operation="Writing OpenAQ Parquet tables",
                total=None,
                include_in_summary=False,
            )
            row_counts["openaq_raw_observations"] = upsert_parquet_models(
                path=processed_dir / "openaq_raw_observations.parquet",
                new_rows=raw_obs,
                model_cls=RawOpenAQObservation,
                pk_fn=lambda r: (r.sensor_id, r.raw_period_end_utc, r.raw_record_hash),
                sort_fn=lambda r: (r.sensor_id, r.raw_period_end_utc, r.raw_record_hash),
                validator_fn=validate_raw_openaq_rows,
            )
            row_counts["openaq_aux_pollutants"] = upsert_parquet_models(
                path=processed_dir / "openaq_aux_pollutants.parquet",
                new_rows=aux_obs,
                model_cls=AuxPollutantObservation,
                pk_fn=lambda r: (
                    r.location_id,
                    r.sensor_id,
                    r.parameter,
                    r.canonical_timestamp_utc,
                ),
                sort_fn=lambda r: (
                    r.location_id,
                    r.sensor_id,
                    r.parameter,
                    r.canonical_timestamp_utc,
                ),
                validator_fn=validate_aux_pollutant_rows,
            )
            row_counts["openaq_canonical_observations"] = upsert_parquet_models(
                path=processed_dir / "openaq_canonical_observations.parquet",
                new_rows=canon_obs,
                model_cls=CanonicalOpenAQObservation,
                pk_fn=lambda r: (r.location_id, r.sensor_id, r.canonical_timestamp_utc),
                sort_fn=lambda r: (r.location_id, r.sensor_id, r.canonical_timestamp_utc),
                validator_fn=validate_canonical_openaq_rows,
            )
            reporter.advance("openaq_storage", step=0, processed=len(canon_obs))
            reporter.finish_task("openaq_storage")
            failed_station_ids = {fc.location_id for fc in failed_openaq}
            for row in canon_obs:
                if row.location_id in failed_station_ids:
                    continue
                k = str(row.location_id)
                if k not in openaq_watermarks or row.canonical_timestamp_utc > openaq_watermarks[k]:
                    openaq_watermarks[k] = row.canonical_timestamp_utc
        else:
            reporter.start_task(
                "openaq",
                source="OpenAQ",
                operation="Skipped (OPENAQ_API_KEY not set)",
                total=1,
            )
            reporter.advance("openaq", skipped=len(stations_cfg.stations))
            reporter.finish_task("openaq")

        # Open-Meteo Archive, CAMS, and Operational Forecasts
        archive_rows: list[ArchiveWeatherRecord] = []
        cams_rows: list[CamsAirQualityRecord] = []
        forecast_rows: list[OperationalForecastRecord] = []

        reporter.start_task(
            "open_meteo",
            source="Open-Meteo",
            operation="Fetching ERA5, CAMS & forecasts",
            total=len(stations_cfg.stations),
        )
        for st in stations_cfg.stations:
            st_arch = om.fetch_archive_weather(
                location_id=st.location_id,
                latitude=st.latitude,
                longitude=st.longitude,
                start_date=meteo_starts[st.location_id],
                end_date=end_date,
                chunk_days=config.ingestion.open_meteo_archive_chunk_days,
                ingested_at_utc=now_utc,
            )
            st_cams = om.fetch_cams_historical(
                location_id=st.location_id,
                latitude=st.latitude,
                longitude=st.longitude,
                start_date=cams_starts[st.location_id],
                end_date=end_date,
                chunk_days=config.ingestion.open_meteo_archive_chunk_days,
                retrieved_at_utc=now_utc,
            )
            archive_rows.extend(st_arch)
            cams_rows.extend(st_cams)
            st_fc_count = 0
            if include_operational_forecasts:
                st_fc = om.fetch_operational_forecast(
                    location_id=st.location_id,
                    latitude=st.latitude,
                    longitude=st.longitude,
                    forecast_days=config.ingestion.open_meteo_forecast_days,
                    retrieved_at_utc=now_utc,
                )
                st_cams_op = om.fetch_cams_operational(
                    location_id=st.location_id,
                    latitude=st.latitude,
                    longitude=st.longitude,
                    forecast_days=config.ingestion.cams_forecast_days,
                    retrieved_at_utc=now_utc,
                )
                forecast_rows.extend(st_fc)
                cams_rows.extend(st_cams_op)
                st_fc_count = len(st_fc) + len(st_cams_op)
            meteo_last[str(st.location_id)] = end_date.isoformat()
            cams_last[str(st.location_id)] = end_date.isoformat()
            fetched_cnt = len(st_arch) + len(st_cams) + st_fc_count
            reporter.advance(
                "open_meteo",
                station=f"{st.location_id} ({st.city})",
                date_range=f"{meteo_starts[st.location_id]}..{end_date}",
                fetched=fetched_cnt,
                processed=fetched_cnt,
            )
        reporter.finish_task("open_meteo")

        row_counts["open_meteo_archive_weather"] = upsert_parquet_models(
            path=processed_dir / "open_meteo_archive_weather.parquet",
            new_rows=archive_rows,
            model_cls=ArchiveWeatherRecord,
            pk_fn=lambda r: (r.location_id, r.timestamp_utc),
            sort_fn=lambda r: (r.location_id, r.timestamp_utc),
            validator_fn=validate_archive_weather_rows,
        )
        row_counts["open_meteo_cams_air_quality"] = upsert_parquet_models(
            path=processed_dir / "open_meteo_cams_air_quality.parquet",
            new_rows=cams_rows,
            model_cls=CamsAirQualityRecord,
            pk_fn=lambda r: (r.location_id, r.timestamp_utc, r.source_mode),
            sort_fn=lambda r: (r.location_id, r.timestamp_utc, r.source_mode),
            validator_fn=validate_cams_rows,
        )
        if forecast_rows:
            row_counts["open_meteo_operational_forecasts"] = upsert_parquet_models(
                path=processed_dir / "open_meteo_operational_forecasts.parquet",
                new_rows=forecast_rows,
                model_cls=OperationalForecastRecord,
                pk_fn=lambda r: (r.location_id, r.retrieved_at_utc, r.valid_time_utc),
                sort_fn=lambda r: (r.location_id, r.retrieved_at_utc, r.valid_time_utc),
                validator_fn=validate_operational_forecast_rows,
            )

        # NASA FIRMS SP + NRT ingestion
        if firms is not None:
            firms_raw_new: list[FirmsRawDetection] = []
            source_pairs = list(
                zip(
                    config.apis.nasa_firms.archive_sources,
                    config.apis.nasa_firms.nrt_sources,
                    strict=True,
                )
            )
            planned_firms_chunks: list[tuple[str, str, date, int]] = []
            for sp_src, nrt_src in source_pairs:
                avail = firms.fetch_availability(sp_src)
                sp_max = avail.max_date if avail is not None else None
                prev_f = firms_last.get(sp_src)
                f_start = (
                    max(date.fromisoformat(prev_f) - timedelta(days=5), backfill_start)
                    if (mode == "latest" and prev_f)
                    else backfill_start
                )
                for src, c_start, span in plan_firms_date_chunks(
                    start_date=f_start,
                    end_date=end_date,
                    sp_source=sp_src,
                    nrt_source=nrt_src,
                    sp_max_date=sp_max,
                    day_range=config.ingestion.firms.day_range,
                ):
                    planned_firms_chunks.append((sp_src, src, c_start, span))

            reporter.start_task(
                "nasa_firms",
                source="NASA FIRMS",
                operation="Fetching VIIRS 5-day Area CSVs",
                total=max(len(planned_firms_chunks), 1),
            )
            for sp_src, src, c_start, span in planned_firms_chunks:
                dets = firms.fetch_area_csv(
                    source=src,
                    day_range=span,
                    start_date=c_start,
                    ingested_at_utc=now_utc,
                )
                firms_raw_new.extend(dets)
                c_end = c_start + timedelta(days=span - 1)
                reporter.advance(
                    "nasa_firms",
                    station=src,
                    date_range=f"{c_start}..{c_end}",
                    fetched=len(dets),
                    processed=len(dets),
                )
                firms_last[sp_src] = end_date.isoformat()
            reporter.finish_task("nasa_firms")

            reporter.start_task(
                "firms_storage",
                source="FIRMS Matching",
                operation="SP/NRT 1-to-1 matching & Parquet",
                total=None,
                include_in_summary=False,
            )
            raw_pq_path = processed_dir / "firms_raw_detections.parquet"
            row_counts["firms_raw_detections"] = upsert_parquet_models(
                path=raw_pq_path,
                new_rows=firms_raw_new,
                model_cls=FirmsRawDetection,
                pk_fn=lambda r: (
                    r.product_source,
                    r.satellite,
                    r.acq_datetime_utc,
                    r.latitude,
                    r.longitude,
                    r.version,
                ),
                sort_fn=lambda r: (
                    r.acq_datetime_utc,
                    r.satellite,
                    r.product_source,
                    r.latitude,
                    r.longitude,
                ),
                validator_fn=validate_firms_raw_rows,
            )
            all_firms_raw = read_parquet_models(raw_pq_path, FirmsRawDetection)
            canon_firms = match_sp_and_nrt(
                all_firms_raw, tolerance_meters=config.ingestion.firms.match_tolerance_meters
            )
            row_counts["firms_fire_detections"] = upsert_parquet_models(
                path=processed_dir / "firms_fire_detections.parquet",
                new_rows=canon_firms,
                model_cls=FirmsCanonicalDetection,
                pk_fn=lambda r: (r.satellite, r.acq_datetime_utc, r.canonical_lat, r.canonical_lon),
                sort_fn=lambda r: (
                    r.acq_datetime_utc,
                    r.satellite,
                    r.canonical_lat,
                    r.canonical_lon,
                ),
                validator_fn=validate_firms_canonical_rows,
            )
            reporter.advance("firms_storage", step=0, processed=len(canon_firms))
            reporter.finish_task("firms_storage")
        else:
            reporter.start_task(
                "nasa_firms",
                source="NASA FIRMS",
                operation="Skipped (FIRMS_MAP_KEY not set)",
                total=1,
            )
            reporter.advance("nasa_firms", skipped=1)
            reporter.finish_task("nasa_firms")

        refresh_duckdb_views(config.paths.duckdb_path, processed_dir)
        manifest = IngestionManifest(
            last_run_utc=now_utc,
            mode=mode,
            openaq_watermarks_utc=openaq_watermarks,
            open_meteo_archive_last_date=meteo_last,
            cams_last_date=cams_last,
            firms_last_date=firms_last,
            table_row_counts=row_counts,
            failed_openaq_chunks=len(failed_openaq),
        )
        save_ingestion_manifest(config.paths.ingestion_manifest_path, manifest)
        return manifest
    finally:
        if oaq is not None:
            oaq.set_on_retry(None)
        om.set_on_retry(None)
        if firms is not None:
            firms.set_on_retry(None)
        if owns_oaq and oaq is not None:
            oaq.close()
        if owns_om:
            om.close()
        if owns_firms and firms is not None:
            firms.close()
