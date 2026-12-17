"""DuckDB analytical views over Phase 1 Parquet tables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

PARQUET_TABLE_FILES: dict[str, str] = {
    "openaq_raw_observations": "openaq_raw_observations.parquet",
    "openaq_canonical_observations": "openaq_canonical_observations.parquet",
    "openaq_aux_pollutants": "openaq_aux_pollutants.parquet",
    "open_meteo_archive_weather": "open_meteo_archive_weather.parquet",
    "open_meteo_operational_forecasts": "open_meteo_operational_forecasts.parquet",
    "open_meteo_cams_air_quality": "open_meteo_cams_air_quality.parquet",
    "firms_raw_detections": "firms_raw_detections.parquet",
    "firms_fire_detections": "firms_fire_detections.parquet",
}


def refresh_duckdb_views(duckdb_path: Path, processed_dir: Path) -> list[str]:
    """Create or replace DuckDB views for every materialized Parquet dataset."""
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    con = duckdb.connect(str(duckdb_path))
    try:
        for view_name, filename in PARQUET_TABLE_FILES.items():
            pq_path = processed_dir / filename
            if pq_path.exists():
                escaped = str(pq_path.resolve()).replace("'", "''")
                con.execute(
                    f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM read_parquet('{escaped}')"
                )
                created.append(view_name)
    finally:
        con.close()
    return created


def query_qc_summary(duckdb_path: Path) -> list[dict[str, Any]]:
    """Return per-station QC flag counts from `openaq_canonical_observations`."""
    if not duckdb_path.exists():
        return []
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        if "openaq_canonical_observations" not in tables:
            return []
        rows = con.execute(
            """
            SELECT
                location_id,
                sensor_id,
                primary_qc_flag,
                is_usable,
                COUNT(*) AS hours_count
            FROM openaq_canonical_observations
            GROUP BY 1, 2, 3, 4
            ORDER BY 1, 3
            """
        ).fetchall()
        return [
            {
                "location_id": int(r[0]),
                "sensor_id": int(r[1]),
                "primary_qc_flag": str(r[2]),
                "is_usable": bool(r[3]),
                "hours_count": int(r[4]),
            }
            for r in rows
        ]
    finally:
        con.close()
