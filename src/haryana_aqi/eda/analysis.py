"""DuckDB-backed Phase 2 Exploratory Data Analysis functions."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from haryana_aqi.config import StationsConfig, StationSpec


@dataclass(frozen=True)
class StationCoverageRow:
    """Per-station coverage, QC, and outage summary."""

    location_id: int
    name: str
    city: str
    state: str
    subregion: str
    role: str
    provider: str
    min_ts_utc: str
    max_ts_utc: str
    min_ts_ist: str
    max_ts_ist: str
    total_hours: int
    usable_hours: int
    usable_pct: float
    valid_hours: int
    stuck_suspect_hours: int
    stuck_confirmed_hours: int
    missing_hours: int
    null_hours: int
    invalid_hours: int
    extreme_unresolved_hours: int
    raw_total_rows: int
    raw_00z_rows: int
    raw_30z_rows: int
    outage_count: int
    max_outage_hours: int
    median_outage_hours: float


@dataclass(frozen=True)
class StationDistributionRow:
    """Per-station usable PM2.5 distribution statistics."""

    location_id: int
    name: str
    city: str
    state: str
    role: str
    n_usable: int
    mean_ug_m3: float
    std_ug_m3: float
    p10: float
    p25: float
    median: float
    p75: float
    p90: float
    p95: float
    p99: float
    max_ug_m3: float
    severe_hours_ge_250: int


@dataclass(frozen=True)
class AuxCoverageRow:
    """Auxiliary pollutant coverage summary."""

    location_id: int
    parameter: str
    total_rows: int
    usable_rows: int
    usable_pct: float


@dataclass(frozen=True)
class WeatherCamsCoverageRow:
    """Weather and CAMS coverage and null audit."""

    dataset: str
    location_count: int
    total_rows: int
    min_ts_utc: str
    max_ts_utc: str
    null_summary: dict[str, int]


@dataclass(frozen=True)
class FirmsCoverageRow:
    """FIRMS satellite and product-tier summary."""

    product_tier: str
    satellite: str
    total_rows: int
    matched_nrt_rows: int
    min_acq_utc: str
    max_acq_utc: str
    active_days: int
    mean_frp_mw: float
    max_frp_mw: float


@dataclass(frozen=True)
class MonthlyStationStat:
    """Monthly coverage and usable PM2.5 summary per station."""

    location_id: int
    month_ist: str
    total_hours: int
    usable_hours: int
    usable_pct: float
    mean_pm25: float | None
    median_pm25: float | None
    p95_pm25: float | None


@dataclass(frozen=True)
class DiurnalPoint:
    """IST hour-of-day PM2.5 profile per station."""

    location_id: int
    hour_ist: int
    n_usable: int
    mean_pm25: float
    median_pm25: float
    p25_pm25: float
    p75_pm25: float


@dataclass(frozen=True)
class WeekdayPoint:
    """IST day-of-week PM2.5 profile per station."""

    location_id: int
    dow_iso: int
    dow_name: str
    n_usable: int
    mean_pm25: float
    median_pm25: float


@dataclass(frozen=True)
class SeasonalStationStat:
    """Indian meteorological season PM2.5 summary per station."""

    location_id: int
    season: str
    n_usable: int
    mean_pm25: float
    median_pm25: float
    p90_pm25: float
    severe_hours_ge_250: int


@dataclass(frozen=True)
class ExtremeEpisodeRow:
    """Top extreme PM2.5 episode day per station."""

    location_id: int
    city: str
    date_ist: str
    usable_hours: int
    daily_mean_pm25: float
    daily_max_pm25: float
    hours_ge_250: int


@dataclass(frozen=True)
class WeatherCorrelationRow:
    """Correlation between usable PM2.5 and weather variables."""

    scope: str
    variable: str
    n_obs: int
    pearson_r: float | None
    spearman_r: float | None


@dataclass(frozen=True)
class WeatherBinRow:
    """Binned nonlinear PM2.5 response to a meteorological variable."""

    variable: str
    bin_label: str
    bin_order: int
    n_obs: int
    mean_pm25: float
    median_pm25: float
    p90_pm25: float


@dataclass(frozen=True)
class FireDailyPoint:
    """Daily regional FIRMS detections and mean PM2.5."""

    date_ist: str
    total_detections: int
    snpp_detections: int
    noaa20_detections: int
    total_frp_mw: float
    regional_mean_pm25: float | None


@dataclass(frozen=True)
class FireLagCorrelationRow:
    """Lagged correlation between nearby/upwind FIRMS activity and PM2.5."""

    location_id: int
    city: str
    season_scope: str
    lag_hours: int
    n_obs: int
    corr_count_300km: float | None
    corr_frp_300km: float | None
    corr_upwind_count_300km: float | None
    corr_upwind_frp_300km: float | None


@dataclass(frozen=True)
class StationPairCorrRow:
    """Pairwise Pearson correlation of hourly usable PM2.5."""

    loc_a: int
    loc_b: int
    n_overlap: int
    pearson_r: float | None


@dataclass(frozen=True)
class EdaSummary:
    """Complete structured output of Phase 2 EDA."""

    generated_at_utc: str
    station_coverage: list[StationCoverageRow]
    station_distributions: list[StationDistributionRow]
    aux_coverage: list[AuxCoverageRow]
    weather_cams_coverage: list[WeatherCamsCoverageRow]
    firms_coverage: list[FirmsCoverageRow]
    monthly_stats: list[MonthlyStationStat]
    diurnal_profiles: list[DiurnalPoint]
    weekday_profiles: list[WeekdayPoint]
    seasonal_stats: list[SeasonalStationStat]
    top_extreme_episodes: list[ExtremeEpisodeRow]
    weather_correlations: list[WeatherCorrelationRow]
    weather_bins: list[WeatherBinRow]
    fire_daily: list[FireDailyPoint]
    fire_lag_correlations: list[FireLagCorrelationRow]
    station_pair_correlations: list[StationPairCorrRow]
    cams_vs_obs_summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Serialize summary to plain JSON-compatible dictionary."""
        return asdict(self)


def _open_ro_duckdb(db_path: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(db_path), read_only=True)
    con.execute("SET TimeZone = 'UTC'")
    return con


def _station_meta_sql_table(con: duckdb.DuckDBPyConnection, stations: list[StationSpec]) -> None:
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE _eda_stations (
            location_id BIGINT,
            name VARCHAR,
            city VARCHAR,
            state VARCHAR,
            subregion VARCHAR,
            role VARCHAR,
            provider VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE
        )
        """
    )
    con.executemany(
        "INSERT INTO _eda_stations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                s.location_id,
                s.name,
                s.city,
                s.state,
                s.subregion,
                s.role,
                s.provider,
                s.latitude,
                s.longitude,
            )
            for s in stations
        ],
    )


def compute_station_coverage(
    con: duckdb.DuckDBPyConnection,
    stations: list[StationSpec],
) -> list[StationCoverageRow]:
    """Compute per-station coverage, QC flag counts, raw counts, and outage metrics."""
    _station_meta_sql_table(con, stations)
    rows = con.execute(
        """
        WITH canon AS (
            SELECT
                location_id,
                MIN(canonical_timestamp_utc) AS min_ts_utc,
                MAX(canonical_timestamp_utc) AS max_ts_utc,
                COUNT(*) AS total_hours,
                SUM(CASE WHEN is_usable THEN 1 ELSE 0 END) AS usable_hours,
                SUM(CASE WHEN primary_qc_flag = 'VALID' THEN 1 ELSE 0 END) AS valid_hours,
                SUM(CASE WHEN primary_qc_flag = 'STUCK_SUSPECT' THEN 1 ELSE 0 END)
                    AS stuck_suspect_hours,
                SUM(CASE WHEN primary_qc_flag = 'STUCK_CONFIRMED' THEN 1 ELSE 0 END)
                    AS stuck_confirmed_hours,
                SUM(CASE WHEN primary_qc_flag = 'MISSING_HOUR' THEN 1 ELSE 0 END) AS missing_hours,
                SUM(CASE WHEN primary_qc_flag = 'NULL_MEASUREMENT' THEN 1 ELSE 0 END) AS null_hours,
                SUM(CASE WHEN primary_qc_flag = 'INVALID_VALUE' THEN 1 ELSE 0 END) AS invalid_hours,
                SUM(CASE WHEN primary_qc_flag = 'EXTREME_UNRESOLVED' THEN 1 ELSE 0 END)
                    AS extreme_unresolved_hours
            FROM openaq_canonical_observations
            GROUP BY location_id
        ),
        raw_agg AS (
            SELECT
                location_id,
                COUNT(*) AS raw_total_rows,
                SUM(CASE WHEN raw_minute_utc = 0 THEN 1 ELSE 0 END) AS raw_00z_rows,
                SUM(CASE WHEN raw_minute_utc = 30 THEN 1 ELSE 0 END) AS raw_30z_rows
            FROM openaq_raw_observations
            GROUP BY location_id
        ),
        ordered_flags AS (
            SELECT
                location_id,
                canonical_timestamp_utc,
                is_usable,
                CASE
                    WHEN NOT is_usable AND (
                        LAG(is_usable) OVER (
                            PARTITION BY location_id ORDER BY canonical_timestamp_utc
                        ) IS NULL
                        OR LAG(is_usable) OVER (
                            PARTITION BY location_id ORDER BY canonical_timestamp_utc
                        ) = TRUE
                    ) THEN 1 ELSE 0
                END AS is_outage_start
            FROM openaq_canonical_observations
        ),
        outage_groups AS (
            SELECT
                location_id,
                is_usable,
                SUM(is_outage_start) OVER (
                    PARTITION BY location_id ORDER BY canonical_timestamp_utc
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS grp
            FROM ordered_flags
        ),
        outage_lengths AS (
            SELECT
                location_id,
                grp,
                COUNT(*) AS outage_len
            FROM outage_groups
            WHERE NOT is_usable
            GROUP BY location_id, grp
        ),
        outage_stats AS (
            SELECT
                location_id,
                COUNT(*) AS outage_count,
                MAX(outage_len) AS max_outage_hours,
                MEDIAN(outage_len) AS median_outage_hours
            FROM outage_lengths
            GROUP BY location_id
        )
        SELECT
            s.location_id,
            s.name,
            s.city,
            s.state,
            s.subregion,
            s.role,
            s.provider,
            STRFTIME(TIMEZONE('UTC', c.min_ts_utc), '%Y-%m-%d %H:%MZ') AS min_ts_utc,
            STRFTIME(TIMEZONE('UTC', c.max_ts_utc), '%Y-%m-%d %H:%MZ') AS max_ts_utc,
            STRFTIME(TIMEZONE('Asia/Kolkata', c.min_ts_utc), '%Y-%m-%d %H:%M IST') AS min_ts_ist,
            STRFTIME(TIMEZONE('Asia/Kolkata', c.max_ts_utc), '%Y-%m-%d %H:%M IST') AS max_ts_ist,
            c.total_hours,
            c.usable_hours,
            ROUND(100.0 * c.usable_hours / NULLIF(c.total_hours, 0), 2) AS usable_pct,
            c.valid_hours,
            c.stuck_suspect_hours,
            c.stuck_confirmed_hours,
            c.missing_hours,
            c.null_hours,
            c.invalid_hours,
            c.extreme_unresolved_hours,
            COALESCE(r.raw_total_rows, 0),
            COALESCE(r.raw_00z_rows, 0),
            COALESCE(r.raw_30z_rows, 0),
            COALESCE(o.outage_count, 0),
            COALESCE(o.max_outage_hours, 0),
            COALESCE(o.median_outage_hours, 0.0)
        FROM _eda_stations s
        JOIN canon c ON s.location_id = c.location_id
        LEFT JOIN raw_agg r ON s.location_id = r.location_id
        LEFT JOIN outage_stats o ON s.location_id = o.location_id
        ORDER BY s.role, usable_pct DESC, s.location_id
        """
    ).fetchall()
    return [
        StationCoverageRow(
            location_id=int(r[0]),
            name=str(r[1]),
            city=str(r[2]),
            state=str(r[3]),
            subregion=str(r[4]),
            role=str(r[5]),
            provider=str(r[6]),
            min_ts_utc=str(r[7]),
            max_ts_utc=str(r[8]),
            min_ts_ist=str(r[9]),
            max_ts_ist=str(r[10]),
            total_hours=int(r[11]),
            usable_hours=int(r[12]),
            usable_pct=float(r[13]),
            valid_hours=int(r[14]),
            stuck_suspect_hours=int(r[15]),
            stuck_confirmed_hours=int(r[16]),
            missing_hours=int(r[17]),
            null_hours=int(r[18]),
            invalid_hours=int(r[19]),
            extreme_unresolved_hours=int(r[20]),
            raw_total_rows=int(r[21]),
            raw_00z_rows=int(r[22]),
            raw_30z_rows=int(r[23]),
            outage_count=int(r[24]),
            max_outage_hours=int(r[25]),
            median_outage_hours=round(float(r[26]), 2),
        )
        for r in rows
    ]


def compute_station_distributions(
    con: duckdb.DuckDBPyConnection,
    stations: list[StationSpec],
) -> list[StationDistributionRow]:
    """Compute usable PM2.5 summary quantiles per station."""
    _station_meta_sql_table(con, stations)
    rows = con.execute(
        """
        SELECT
            s.location_id,
            s.name,
            s.city,
            s.state,
            s.role,
            COUNT(*) AS n_usable,
            ROUND(AVG(c.pm25_clean), 2),
            ROUND(STDDEV_SAMP(c.pm25_clean), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.10), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.25), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.50), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.75), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.90), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.95), 2),
            ROUND(QUANTILE_CONT(c.pm25_clean, 0.99), 2),
            ROUND(MAX(c.pm25_clean), 2),
            SUM(CASE WHEN c.pm25_clean >= 250.0 THEN 1 ELSE 0 END)
        FROM openaq_canonical_observations c
        JOIN _eda_stations s ON c.location_id = s.location_id
        WHERE c.is_usable = TRUE AND c.pm25_clean IS NOT NULL
        GROUP BY s.location_id, s.name, s.city, s.state, s.role
        ORDER BY s.role, s.location_id
        """
    ).fetchall()
    return [
        StationDistributionRow(
            location_id=int(r[0]),
            name=str(r[1]),
            city=str(r[2]),
            state=str(r[3]),
            role=str(r[4]),
            n_usable=int(r[5]),
            mean_ug_m3=float(r[6]),
            std_ug_m3=float(r[7] or 0.0),
            p10=float(r[8]),
            p25=float(r[9]),
            median=float(r[10]),
            p75=float(r[11]),
            p90=float(r[12]),
            p95=float(r[13]),
            p99=float(r[14]),
            max_ug_m3=float(r[15]),
            severe_hours_ge_250=int(r[16]),
        )
        for r in rows
    ]


def compute_aux_and_external_coverage(
    con: duckdb.DuckDBPyConnection,
) -> tuple[list[AuxCoverageRow], list[WeatherCamsCoverageRow], list[FirmsCoverageRow]]:
    """Inspect auxiliary pollutants, Open-Meteo weather/CAMS, and NASA FIRMS coverage."""
    aux_rows = con.execute(
        """
        SELECT
            location_id,
            parameter,
            COUNT(*) AS total_rows,
            SUM(CASE WHEN is_usable THEN 1 ELSE 0 END) AS usable_rows,
            ROUND(100.0 * SUM(CASE WHEN is_usable THEN 1 ELSE 0 END) / COUNT(*), 2) AS usable_pct
        FROM openaq_aux_pollutants
        GROUP BY location_id, parameter
        ORDER BY location_id, parameter
        """
    ).fetchall()
    aux = [
        AuxCoverageRow(
            location_id=int(r[0]),
            parameter=str(r[1]),
            total_rows=int(r[2]),
            usable_rows=int(r[3]),
            usable_pct=float(r[4]),
        )
        for r in aux_rows
    ]

    w_row = con.execute(
        """
        SELECT
            COUNT(DISTINCT location_id),
            COUNT(*),
            STRFTIME(TIMEZONE('UTC', MIN(timestamp_utc)), '%Y-%m-%d %H:%MZ'),
            STRFTIME(TIMEZONE('UTC', MAX(timestamp_utc)), '%Y-%m-%d %H:%MZ'),
            SUM(CASE WHEN temperature_2m_c IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN relative_humidity_2m_pct IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN surface_pressure_hpa IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN precipitation_mm IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN wind_speed_10m_ms IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN wind_direction_10m_deg IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN boundary_layer_height_m IS NULL THEN 1 ELSE 0 END)
        FROM open_meteo_archive_weather
        """
    ).fetchone()
    assert w_row is not None
    weather_cov = WeatherCamsCoverageRow(
        dataset="open_meteo_archive_weather",
        location_count=int(w_row[0]),
        total_rows=int(w_row[1]),
        min_ts_utc=str(w_row[2]),
        max_ts_utc=str(w_row[3]),
        null_summary={
            "temperature_2m_c": int(w_row[4] or 0),
            "relative_humidity_2m_pct": int(w_row[5] or 0),
            "surface_pressure_hpa": int(w_row[6] or 0),
            "precipitation_mm": int(w_row[7] or 0),
            "wind_speed_10m_ms": int(w_row[8] or 0),
            "wind_direction_10m_deg": int(w_row[9] or 0),
            "boundary_layer_height_m": int(w_row[10] or 0),
        },
    )

    c_row = con.execute(
        """
        SELECT
            COUNT(DISTINCT location_id),
            COUNT(*),
            STRFTIME(TIMEZONE('UTC', MIN(timestamp_utc)), '%Y-%m-%d %H:%MZ'),
            STRFTIME(TIMEZONE('UTC', MAX(timestamp_utc)), '%Y-%m-%d %H:%MZ'),
            SUM(CASE WHEN pm2_5_ug_m3 IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN pm10_ug_m3 IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN nitrogen_dioxide_ug_m3 IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN ozone_ug_m3 IS NULL THEN 1 ELSE 0 END)
        FROM open_meteo_cams_air_quality
        """
    ).fetchone()
    assert c_row is not None
    cams_cov = WeatherCamsCoverageRow(
        dataset="open_meteo_cams_air_quality",
        location_count=int(c_row[0]),
        total_rows=int(c_row[1]),
        min_ts_utc=str(c_row[2]),
        max_ts_utc=str(c_row[3]),
        null_summary={
            "pm2_5_ug_m3": int(c_row[4] or 0),
            "pm10_ug_m3": int(c_row[5] or 0),
            "nitrogen_dioxide_ug_m3": int(c_row[6] or 0),
            "ozone_ug_m3": int(c_row[7] or 0),
        },
    )

    firms_rows = con.execute(
        """
        SELECT
            product_tier,
            satellite,
            COUNT(*) AS total_rows,
            SUM(CASE WHEN matched_nrt_flag THEN 1 ELSE 0 END) AS matched_nrt_rows,
            STRFTIME(TIMEZONE('UTC', MIN(acq_datetime_utc)), '%Y-%m-%d %H:%MZ'),
            STRFTIME(TIMEZONE('UTC', MAX(acq_datetime_utc)), '%Y-%m-%d %H:%MZ'),
            COUNT(DISTINCT CAST(TIMEZONE('UTC', acq_datetime_utc) AS DATE)) AS active_days,
            ROUND(AVG(frp), 2),
            ROUND(MAX(frp), 2)
        FROM firms_fire_detections
        GROUP BY product_tier, satellite
        ORDER BY product_tier, satellite
        """
    ).fetchall()
    firms = [
        FirmsCoverageRow(
            product_tier=str(r[0]),
            satellite=str(r[1]),
            total_rows=int(r[2]),
            matched_nrt_rows=int(r[3] or 0),
            min_acq_utc=str(r[4]),
            max_acq_utc=str(r[5]),
            active_days=int(r[6]),
            mean_frp_mw=float(r[7] or 0.0),
            max_frp_mw=float(r[8] or 0.0),
        )
        for r in firms_rows
    ]
    return aux, [weather_cov, cams_cov], firms


def compute_temporal_patterns(
    con: duckdb.DuckDBPyConnection,
    stations: list[StationSpec],
) -> tuple[
    list[MonthlyStationStat],
    list[DiurnalPoint],
    list[WeekdayPoint],
    list[SeasonalStationStat],
    list[ExtremeEpisodeRow],
    list[StationPairCorrRow],
]:
    """Compute monthly, diurnal, weekday, seasonal, episode, and correlation metrics."""
    _station_meta_sql_table(con, stations)

    monthly_rows = con.execute(
        """
        SELECT
            location_id,
            STRFTIME(TIMEZONE('Asia/Kolkata', canonical_timestamp_utc), '%Y-%m') AS month_ist,
            COUNT(*) AS total_hours,
            SUM(CASE WHEN is_usable THEN 1 ELSE 0 END) AS usable_hours,
            ROUND(100.0 * SUM(CASE WHEN is_usable THEN 1 ELSE 0 END) / COUNT(*), 2) AS usable_pct,
            ROUND(AVG(CASE WHEN is_usable THEN pm25_clean END), 2) AS mean_pm25,
            ROUND(MEDIAN(CASE WHEN is_usable THEN pm25_clean END), 2) AS median_pm25,
            ROUND(QUANTILE_CONT(CASE WHEN is_usable THEN pm25_clean END, 0.95), 2) AS p95_pm25
        FROM openaq_canonical_observations
        GROUP BY location_id, month_ist
        ORDER BY location_id, month_ist
        """
    ).fetchall()
    monthly = [
        MonthlyStationStat(
            location_id=int(r[0]),
            month_ist=str(r[1]),
            total_hours=int(r[2]),
            usable_hours=int(r[3]),
            usable_pct=float(r[4]),
            mean_pm25=float(r[5]) if r[5] is not None else None,
            median_pm25=float(r[6]) if r[6] is not None else None,
            p95_pm25=float(r[7]) if r[7] is not None else None,
        )
        for r in monthly_rows
    ]

    diurnal_rows = con.execute(
        """
        SELECT
            location_id,
            EXTRACT(HOUR FROM TIMEZONE('Asia/Kolkata', canonical_timestamp_utc))::INT AS hour_ist,
            COUNT(*) AS n_usable,
            ROUND(AVG(pm25_clean), 2),
            ROUND(MEDIAN(pm25_clean), 2),
            ROUND(QUANTILE_CONT(pm25_clean, 0.25), 2),
            ROUND(QUANTILE_CONT(pm25_clean, 0.75), 2)
        FROM openaq_canonical_observations
        WHERE is_usable = TRUE AND pm25_clean IS NOT NULL
        GROUP BY location_id, hour_ist
        ORDER BY location_id, hour_ist
        """
    ).fetchall()
    diurnal = [
        DiurnalPoint(
            location_id=int(r[0]),
            hour_ist=int(r[1]),
            n_usable=int(r[2]),
            mean_pm25=float(r[3]),
            median_pm25=float(r[4]),
            p25_pm25=float(r[5]),
            p75_pm25=float(r[6]),
        )
        for r in diurnal_rows
    ]

    dow_names = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}
    weekday_rows = con.execute(
        """
        SELECT
            location_id,
            ISODOW(TIMEZONE('Asia/Kolkata', canonical_timestamp_utc))::INT AS dow_iso,
            COUNT(*) AS n_usable,
            ROUND(AVG(pm25_clean), 2),
            ROUND(MEDIAN(pm25_clean), 2)
        FROM openaq_canonical_observations
        WHERE is_usable = TRUE AND pm25_clean IS NOT NULL
        GROUP BY location_id, dow_iso
        ORDER BY location_id, dow_iso
        """
    ).fetchall()
    weekday = [
        WeekdayPoint(
            location_id=int(r[0]),
            dow_iso=int(r[1]),
            dow_name=dow_names[int(r[1])],
            n_usable=int(r[2]),
            mean_pm25=float(r[3]),
            median_pm25=float(r[4]),
        )
        for r in weekday_rows
    ]

    seasonal_rows = con.execute(
        """
        WITH tagged AS (
            SELECT
                location_id,
                pm25_clean,
                CASE
                    WHEN MONTH(TIMEZONE('Asia/Kolkata', canonical_timestamp_utc)) IN (12, 1, 2)
                        THEN 'Winter (DJF)'
                    WHEN MONTH(TIMEZONE('Asia/Kolkata', canonical_timestamp_utc)) IN (3, 4, 5)
                        THEN 'Summer (MAM)'
                    WHEN MONTH(TIMEZONE('Asia/Kolkata', canonical_timestamp_utc)) IN (6, 7, 8, 9)
                        THEN 'Monsoon (JJAS)'
                    ELSE 'Post-Monsoon (ON)'
                END AS season
            FROM openaq_canonical_observations
            WHERE is_usable = TRUE AND pm25_clean IS NOT NULL
        )
        SELECT
            location_id,
            season,
            COUNT(*) AS n_usable,
            ROUND(AVG(pm25_clean), 2),
            ROUND(MEDIAN(pm25_clean), 2),
            ROUND(QUANTILE_CONT(pm25_clean, 0.90), 2),
            SUM(CASE WHEN pm25_clean >= 250.0 THEN 1 ELSE 0 END)
        FROM tagged
        GROUP BY location_id, season
        ORDER BY location_id, season
        """
    ).fetchall()
    seasonal = [
        SeasonalStationStat(
            location_id=int(r[0]),
            season=str(r[1]),
            n_usable=int(r[2]),
            mean_pm25=float(r[3]),
            median_pm25=float(r[4]),
            p90_pm25=float(r[5]),
            severe_hours_ge_250=int(r[6]),
        )
        for r in seasonal_rows
    ]

    ep_rows = con.execute(
        """
        SELECT
            c.location_id,
            s.city,
            STRFTIME(TIMEZONE('Asia/Kolkata', c.canonical_timestamp_utc), '%Y-%m-%d') AS date_ist,
            COUNT(*) AS usable_hours,
            ROUND(AVG(c.pm25_clean), 2) AS daily_mean_pm25,
            ROUND(MAX(c.pm25_clean), 2) AS daily_max_pm25,
            SUM(CASE WHEN c.pm25_clean >= 250.0 THEN 1 ELSE 0 END) AS hours_ge_250
        FROM openaq_canonical_observations c
        JOIN _eda_stations s ON c.location_id = s.location_id
        WHERE c.is_usable = TRUE AND c.pm25_clean IS NOT NULL
        GROUP BY c.location_id, s.city, date_ist
        HAVING COUNT(*) >= 12
        ORDER BY daily_mean_pm25 DESC
        LIMIT 25
        """
    ).fetchall()
    episodes = [
        ExtremeEpisodeRow(
            location_id=int(r[0]),
            city=str(r[1]),
            date_ist=str(r[2]),
            usable_hours=int(r[3]),
            daily_mean_pm25=float(r[4]),
            daily_max_pm25=float(r[5]),
            hours_ge_250=int(r[6]),
        )
        for r in ep_rows
    ]

    pair_rows = con.execute(
        """
        WITH usable AS (
            SELECT location_id, canonical_timestamp_utc, pm25_clean
            FROM openaq_canonical_observations
            WHERE is_usable = TRUE AND pm25_clean IS NOT NULL
        )
        SELECT
            a.location_id AS loc_a,
            b.location_id AS loc_b,
            COUNT(*) AS n_overlap,
            ROUND(CORR(a.pm25_clean, b.pm25_clean), 4) AS pearson_r
        FROM usable a
        JOIN usable b
          ON a.canonical_timestamp_utc = b.canonical_timestamp_utc
         AND a.location_id <= b.location_id
        GROUP BY a.location_id, b.location_id
        ORDER BY a.location_id, b.location_id
        """
    ).fetchall()
    pairs = [
        StationPairCorrRow(
            loc_a=int(r[0]),
            loc_b=int(r[1]),
            n_overlap=int(r[2]),
            pearson_r=float(r[3]) if r[3] is not None else None,
        )
        for r in pair_rows
    ]
    return monthly, diurnal, weekday, seasonal, episodes, pairs


def compute_weather_relationships(
    con: duckdb.DuckDBPyConnection,
) -> tuple[list[WeatherCorrelationRow], list[WeatherBinRow], dict[str, Any]]:
    """Analyze correlations, nonlinear bins, and CAMS vs observed agreement."""
    weather_vars = [
        "temperature_2m_c",
        "relative_humidity_2m_pct",
        "surface_pressure_hpa",
        "precipitation_mm",
        "wind_speed_10m_ms",
        "boundary_layer_height_m",
    ]
    corrs: list[WeatherCorrelationRow] = []
    scopes = [
        ("all_seasons", "TRUE"),
        (
            "post_monsoon_oct_nov",
            "MONTH(TIMEZONE('Asia/Kolkata', c.canonical_timestamp_utc)) IN (10, 11)",
        ),
        (
            "winter_dec_feb",
            "MONTH(TIMEZONE('Asia/Kolkata', c.canonical_timestamp_utc)) IN (12, 1, 2)",
        ),
        (
            "summer_mar_may",
            "MONTH(TIMEZONE('Asia/Kolkata', c.canonical_timestamp_utc)) IN (3, 4, 5)",
        ),
        (
            "monsoon_jun_sep",
            "MONTH(TIMEZONE('Asia/Kolkata', c.canonical_timestamp_utc)) IN (6, 7, 8, 9)",
        ),
    ]
    for scope_name, scope_cond in scopes:
        for var in weather_vars:
            row = con.execute(
                f"""
                WITH joined AS (
                    SELECT
                        c.pm25_clean AS y,
                        w.{var} AS x
                    FROM openaq_canonical_observations c
                    JOIN open_meteo_archive_weather w
                      ON c.location_id = w.location_id
                     AND c.weather_join_timestamp_utc = w.timestamp_utc
                    WHERE c.is_usable = TRUE
                      AND c.pm25_clean IS NOT NULL
                      AND w.{var} IS NOT NULL
                      AND ({scope_cond})
                ),
                ranked AS (
                    SELECT
                        y,
                        x,
                        RANK() OVER (ORDER BY y) AS ry,
                        RANK() OVER (ORDER BY x) AS rx
                    FROM joined
                )
                SELECT
                    COUNT(*),
                    ROUND(CORR(y, x), 4),
                    ROUND(CORR(ry, rx), 4)
                FROM ranked
                """
            ).fetchone()
            assert row is not None
            corrs.append(
                WeatherCorrelationRow(
                    scope=scope_name,
                    variable=var,
                    n_obs=int(row[0]),
                    pearson_r=float(row[1]) if row[1] is not None else None,
                    spearman_r=float(row[2]) if row[2] is not None else None,
                )
            )

    bins: list[WeatherBinRow] = []
    bin_queries = [
        (
            "boundary_layer_height_m",
            """
            CASE
                WHEN w.boundary_layer_height_m < 150 THEN '<150 m'
                WHEN w.boundary_layer_height_m < 350 THEN '150-350 m'
                WHEN w.boundary_layer_height_m < 750 THEN '350-750 m'
                WHEN w.boundary_layer_height_m < 1500 THEN '750-1500 m'
                ELSE '>=1500 m'
            END
            """,
            """
            CASE
                WHEN w.boundary_layer_height_m < 150 THEN 1
                WHEN w.boundary_layer_height_m < 350 THEN 2
                WHEN w.boundary_layer_height_m < 750 THEN 3
                WHEN w.boundary_layer_height_m < 1500 THEN 4
                ELSE 5
            END
            """,
            "w.boundary_layer_height_m IS NOT NULL",
        ),
        (
            "wind_speed_10m_ms",
            """
            CASE
                WHEN w.wind_speed_10m_ms < 1.5 THEN '<1.5 m/s'
                WHEN w.wind_speed_10m_ms < 3.0 THEN '1.5-3.0 m/s'
                WHEN w.wind_speed_10m_ms < 5.0 THEN '3.0-5.0 m/s'
                ELSE '>=5.0 m/s'
            END
            """,
            """
            CASE
                WHEN w.wind_speed_10m_ms < 1.5 THEN 1
                WHEN w.wind_speed_10m_ms < 3.0 THEN 2
                WHEN w.wind_speed_10m_ms < 5.0 THEN 3
                ELSE 4
            END
            """,
            "w.wind_speed_10m_ms IS NOT NULL",
        ),
        (
            "wind_sector_from",
            """
            CASE
                WHEN w.wind_direction_10m_deg >= 337.5 OR w.wind_direction_10m_deg < 22.5 THEN 'N'
                WHEN w.wind_direction_10m_deg < 67.5 THEN 'NE'
                WHEN w.wind_direction_10m_deg < 112.5 THEN 'E'
                WHEN w.wind_direction_10m_deg < 157.5 THEN 'SE'
                WHEN w.wind_direction_10m_deg < 202.5 THEN 'S'
                WHEN w.wind_direction_10m_deg < 247.5 THEN 'SW'
                WHEN w.wind_direction_10m_deg < 292.5 THEN 'W'
                ELSE 'NW'
            END
            """,
            """
            CASE
                WHEN w.wind_direction_10m_deg >= 337.5 OR w.wind_direction_10m_deg < 22.5 THEN 1
                WHEN w.wind_direction_10m_deg < 67.5 THEN 2
                WHEN w.wind_direction_10m_deg < 112.5 THEN 3
                WHEN w.wind_direction_10m_deg < 157.5 THEN 4
                WHEN w.wind_direction_10m_deg < 202.5 THEN 5
                WHEN w.wind_direction_10m_deg < 247.5 THEN 6
                WHEN w.wind_direction_10m_deg < 292.5 THEN 7
                ELSE 8
            END
            """,
            "w.wind_direction_10m_deg IS NOT NULL",
        ),
    ]
    for var_name, label_expr, order_expr, not_null_cond in bin_queries:
        rows = con.execute(
            f"""
            SELECT
                {label_expr} AS bin_label,
                {order_expr} AS bin_order,
                COUNT(*) AS n_obs,
                ROUND(AVG(c.pm25_clean), 2),
                ROUND(MEDIAN(c.pm25_clean), 2),
                ROUND(QUANTILE_CONT(c.pm25_clean, 0.90), 2)
            FROM openaq_canonical_observations c
            JOIN open_meteo_archive_weather w
              ON c.location_id = w.location_id
             AND c.weather_join_timestamp_utc = w.timestamp_utc
            WHERE c.is_usable = TRUE
              AND c.pm25_clean IS NOT NULL
              AND {not_null_cond}
            GROUP BY bin_label, bin_order
            ORDER BY bin_order
            """
        ).fetchall()
        for r in rows:
            bins.append(
                WeatherBinRow(
                    variable=var_name,
                    bin_label=str(r[0]),
                    bin_order=int(r[1]),
                    n_obs=int(r[2]),
                    mean_pm25=float(r[3]),
                    median_pm25=float(r[4]),
                    p90_pm25=float(r[5]),
                )
            )

    cams_row = con.execute(
        """
        SELECT
            COUNT(*) AS n_obs,
            ROUND(AVG(c.pm25_clean), 2) AS obs_mean,
            ROUND(AVG(q.pm2_5_ug_m3), 2) AS cams_mean,
            ROUND(AVG(ABS(q.pm2_5_ug_m3 - c.pm25_clean)), 2) AS cams_mae,
            ROUND(SQRT(AVG(POWER(q.pm2_5_ug_m3 - c.pm25_clean, 2))), 2) AS cams_rmse,
            ROUND(CORR(c.pm25_clean, q.pm2_5_ug_m3), 4) AS cams_corr
        FROM openaq_canonical_observations c
        JOIN open_meteo_cams_air_quality q
          ON c.location_id = q.location_id
         AND c.weather_join_timestamp_utc = q.timestamp_utc
        WHERE c.is_usable = TRUE
          AND c.pm25_clean IS NOT NULL
          AND q.pm2_5_ug_m3 IS NOT NULL
        """
    ).fetchone()
    assert cams_row is not None
    cams_summary = {
        "n_obs": int(cams_row[0]),
        "obs_mean_ug_m3": float(cams_row[1] or 0.0),
        "cams_mean_ug_m3": float(cams_row[2] or 0.0),
        "cams_mae_ug_m3": float(cams_row[3] or 0.0),
        "cams_rmse_ug_m3": float(cams_row[4] or 0.0),
        "cams_pearson_r": float(cams_row[5]) if cams_row[5] is not None else None,
    }
    return corrs, bins, cams_summary


def compute_fire_analysis(
    con: duckdb.DuckDBPyConnection,
    stations: list[StationSpec],
) -> tuple[list[FireDailyPoint], list[FireLagCorrelationRow]]:
    """Compute daily regional fire activity and station-level lag correlations in DuckDB."""
    _station_meta_sql_table(con, stations)

    daily_rows = con.execute(
        """
        WITH fire_daily AS (
            SELECT
                STRFTIME(TIMEZONE('Asia/Kolkata', acq_datetime_utc), '%Y-%m-%d') AS date_ist,
                COUNT(*) AS total_detections,
                SUM(CASE WHEN satellite = 'N' THEN 1 ELSE 0 END) AS snpp_detections,
                SUM(CASE WHEN satellite = 'N20' THEN 1 ELSE 0 END) AS noaa20_detections,
                ROUND(SUM(frp), 2) AS total_frp_mw
            FROM firms_fire_detections
            GROUP BY date_ist
        ),
        pm_daily AS (
            SELECT
                STRFTIME(TIMEZONE('Asia/Kolkata', canonical_timestamp_utc), '%Y-%m-%d') AS date_ist,
                ROUND(AVG(pm25_clean), 2) AS regional_mean_pm25
            FROM openaq_canonical_observations
            WHERE is_usable = TRUE AND pm25_clean IS NOT NULL
            GROUP BY date_ist
        )
        SELECT
            COALESCE(f.date_ist, p.date_ist) AS date_ist,
            COALESCE(f.total_detections, 0),
            COALESCE(f.snpp_detections, 0),
            COALESCE(f.noaa20_detections, 0),
            COALESCE(f.total_frp_mw, 0.0),
            p.regional_mean_pm25
        FROM fire_daily f
        FULL OUTER JOIN pm_daily p ON f.date_ist = p.date_ist
        ORDER BY date_ist
        """
    ).fetchall()
    fire_daily = [
        FireDailyPoint(
            date_ist=str(r[0]),
            total_detections=int(r[1]),
            snpp_detections=int(r[2]),
            noaa20_detections=int(r[3]),
            total_frp_mw=float(r[4]),
            regional_mean_pm25=float(r[5]) if r[5] is not None else None,
        )
        for r in daily_rows
    ]

    # Compute 6-hourly bucketed fire-to-station distance & upwind-sector counts inside DuckDB SQL
    # without materializing 437k rows in Python.
    # Upwind sector: station->fire bearing within +-45 deg of wind_direction_10m_deg
    # (which is "wind FROM").
    lag_rows = con.execute(
        """
        WITH fire_6h AS (
            SELECT
                TIME_BUCKET(INTERVAL '6 hours', acq_datetime_utc) AS bucket_6h,
                ROUND(canonical_lat, 1) AS lat_bin,
                ROUND(canonical_lon, 1) AS lon_bin,
                COUNT(*) AS det_count,
                SUM(frp) AS frp_sum
            FROM firms_fire_detections
            GROUP BY bucket_6h, lat_bin, lon_bin
        ),
        station_fire_6h AS (
            SELECT
                s.location_id,
                s.city,
                f.bucket_6h,
                f.lat_bin,
                f.lon_bin,
                f.det_count,
                f.frp_sum,
                6371.0 * 2.0 * ASIN(SQRT(
                    POWER(SIN(RADIANS(f.lat_bin - s.latitude) / 2.0), 2)
                    + COS(RADIANS(s.latitude)) * COS(RADIANS(f.lat_bin))
                    * POWER(SIN(RADIANS(f.lon_bin - s.longitude) / 2.0), 2)
                )) AS dist_km,
                MOD(
                    DEGREES(ATAN2(
                        SIN(RADIANS(f.lon_bin - s.longitude)) * COS(RADIANS(f.lat_bin)),
                        COS(RADIANS(s.latitude)) * SIN(RADIANS(f.lat_bin))
                        - SIN(RADIANS(s.latitude))
                        * COS(RADIANS(f.lat_bin))
                        * COS(RADIANS(f.lon_bin - s.longitude))
                    )) + 360.0,
                    360.0
                ) AS bearing_deg
            FROM _eda_stations s
            CROSS JOIN fire_6h f
        ),
        obs_6h AS (
            SELECT
                c.location_id,
                s.city,
                TIME_BUCKET(INTERVAL '6 hours', c.weather_join_timestamp_utc) AS obs_bucket_6h,
                AVG(c.pm25_clean) AS pm25_6h,
                AVG(w.wind_direction_10m_deg) AS wind_dir_deg,
                BOOL_OR(
                    MONTH(TIMEZONE('Asia/Kolkata', c.canonical_timestamp_utc)) IN (10, 11)
                ) AS is_post_monsoon
            FROM openaq_canonical_observations c
            JOIN _eda_stations s ON c.location_id = s.location_id
            LEFT JOIN open_meteo_archive_weather w
              ON c.location_id = w.location_id
             AND c.weather_join_timestamp_utc = w.timestamp_utc
            WHERE c.is_usable = TRUE AND c.pm25_clean IS NOT NULL
            GROUP BY c.location_id, s.city, obs_bucket_6h
        ),
        lags AS (
            SELECT UNNEST([0, 6, 12, 24, 48, 72]) AS lag_hours
        ),
        fire_per_obs_lag AS (
            SELECT
                o.location_id,
                o.city,
                o.obs_bucket_6h,
                o.pm25_6h,
                o.is_post_monsoon,
                l.lag_hours,
                COALESCE(
                    SUM(CASE WHEN sf.dist_km <= 300.0 THEN sf.det_count ELSE 0 END), 0
                ) AS count_300km,
                COALESCE(
                    SUM(CASE WHEN sf.dist_km <= 300.0 THEN sf.frp_sum ELSE 0.0 END), 0.0
                ) AS frp_300km,
                COALESCE(SUM(
                    CASE
                        WHEN sf.dist_km <= 300.0
                         AND o.wind_dir_deg IS NOT NULL
                         AND ABS(
                             MOD((sf.bearing_deg - o.wind_dir_deg + 540.0), 360.0) - 180.0
                         ) <= 45.0
                        THEN sf.det_count ELSE 0
                    END
                ), 0) AS upwind_count_300km,
                COALESCE(SUM(
                    CASE
                        WHEN sf.dist_km <= 300.0
                         AND o.wind_dir_deg IS NOT NULL
                         AND ABS(
                             MOD((sf.bearing_deg - o.wind_dir_deg + 540.0), 360.0) - 180.0
                         ) <= 45.0
                        THEN sf.frp_sum ELSE 0.0
                    END
                ), 0.0) AS upwind_frp_300km
            FROM obs_6h o
            CROSS JOIN lags l
            LEFT JOIN station_fire_6h sf
              ON sf.location_id = o.location_id
             AND sf.bucket_6h = o.obs_bucket_6h - (l.lag_hours * INTERVAL '1 hour')
             AND sf.dist_km <= 300.0
            GROUP BY
                o.location_id,
                o.city,
                o.obs_bucket_6h,
                o.pm25_6h,
                o.is_post_monsoon,
                l.lag_hours
        )
        SELECT
            location_id,
            city,
            'all_seasons' AS season_scope,
            lag_hours,
            COUNT(*),
            ROUND(CORR(pm25_6h, count_300km), 4),
            ROUND(CORR(pm25_6h, frp_300km), 4),
            ROUND(CORR(pm25_6h, upwind_count_300km), 4),
            ROUND(CORR(pm25_6h, upwind_frp_300km), 4)
        FROM fire_per_obs_lag
        GROUP BY location_id, city, lag_hours
        UNION ALL
        SELECT
            location_id,
            city,
            'post_monsoon_oct_nov' AS season_scope,
            lag_hours,
            COUNT(*),
            ROUND(CORR(pm25_6h, count_300km), 4),
            ROUND(CORR(pm25_6h, frp_300km), 4),
            ROUND(CORR(pm25_6h, upwind_count_300km), 4),
            ROUND(CORR(pm25_6h, upwind_frp_300km), 4)
        FROM fire_per_obs_lag
        WHERE is_post_monsoon
        GROUP BY location_id, city, lag_hours
        ORDER BY season_scope, location_id, lag_hours
        """
    ).fetchall()
    fire_lags = [
        FireLagCorrelationRow(
            location_id=int(r[0]),
            city=str(r[1]),
            season_scope=str(r[2]),
            lag_hours=int(r[3]),
            n_obs=int(r[4]),
            corr_count_300km=float(r[5]) if r[5] is not None else None,
            corr_frp_300km=float(r[6]) if r[6] is not None else None,
            corr_upwind_count_300km=float(r[7]) if r[7] is not None else None,
            corr_upwind_frp_300km=float(r[8]) if r[8] is not None else None,
        )
        for r in lag_rows
    ]
    return fire_daily, fire_lags


def run_eda_analysis(
    db_path: Path,
    stations_cfg: StationsConfig,
) -> EdaSummary:
    """Run all Phase 2 EDA queries against DuckDB read-only."""
    con = _open_ro_duckdb(db_path)
    try:
        stations = stations_cfg.stations
        coverage = compute_station_coverage(con, stations)
        distributions = compute_station_distributions(con, stations)
        aux, weather_cams, firms = compute_aux_and_external_coverage(con)
        monthly, diurnal, weekday, seasonal, episodes, pairs = compute_temporal_patterns(
            con, stations
        )
        weather_corrs, weather_bins, cams_summary = compute_weather_relationships(con)
        fire_daily, fire_lags = compute_fire_analysis(con, stations)
        now_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return EdaSummary(
            generated_at_utc=now_utc,
            station_coverage=coverage,
            station_distributions=distributions,
            aux_coverage=aux,
            weather_cams_coverage=weather_cams,
            firms_coverage=firms,
            monthly_stats=monthly,
            diurnal_profiles=diurnal,
            weekday_profiles=weekday,
            seasonal_stats=seasonal,
            top_extreme_episodes=episodes,
            weather_correlations=weather_corrs,
            weather_bins=weather_bins,
            fire_daily=fire_daily,
            fire_lag_correlations=fire_lags,
            station_pair_correlations=pairs,
            cams_vs_obs_summary=cams_summary,
        )
    finally:
        con.close()
