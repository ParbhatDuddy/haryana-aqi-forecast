"""Atomic, content-idempotent Parquet storage via DuckDB and manifest tracking."""

from __future__ import annotations

import os
import types
from collections.abc import Callable, Hashable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

import duckdb
from pydantic import BaseModel

from haryana_aqi.http_base import atomic_write_text
from haryana_aqi.timestamps import ensure_utc


class IngestionManifest(BaseModel):
    """Watermarks and summary counts for Phase 1 ingestion runs."""

    last_run_utc: datetime
    mode: str
    openaq_watermarks_utc: dict[str, datetime]
    open_meteo_archive_last_date: dict[str, str]
    cams_last_date: dict[str, str]
    firms_last_date: dict[str, str]
    table_row_counts: dict[str, int]
    failed_openaq_chunks: int = 0


def _unwrap_optional(annotation: Any) -> Any:
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0]
    return annotation


def _duckdb_sql_type(annotation: Any) -> str:
    base = _unwrap_optional(annotation)
    origin = get_origin(base)
    if origin is list:
        return "VARCHAR[]"
    if origin is Literal:
        return "VARCHAR"
    if base is datetime:
        return "TIMESTAMPTZ"
    if base is date:
        return "DATE"
    if base is bool:
        return "BOOLEAN"
    if base is int:
        return "BIGINT"
    if base is float:
        return "DOUBLE"
    return "VARCHAR"


def _normalize_loaded_value(val: Any, annotation: Any) -> Any:
    if val is None:
        return None
    base = _unwrap_optional(annotation)
    if base is datetime and isinstance(val, datetime):
        return ensure_utc(val)
    return val


def read_parquet_models[TModel: BaseModel](path: Path, model_cls: type[TModel]) -> list[TModel]:
    """Read existing Parquet file via DuckDB into validated Pydantic models."""
    if not path.exists():
        return []
    con = duckdb.connect(":memory:")
    try:
        con.execute("SET TimeZone='UTC'")
        escaped = str(path.resolve()).replace("'", "''")
        cur = con.execute(f"SELECT * FROM read_parquet('{escaped}')")
        cols = [desc[0] for desc in (cur.description or [])]
        rows = cur.fetchall()
        out: list[TModel] = []
        for raw_row in rows:
            row_dict = {
                col: _normalize_loaded_value(val, model_cls.model_fields[col].annotation)
                for col, val in zip(cols, raw_row, strict=True)
            }
            out.append(model_cls.model_validate(row_dict))
        return out
    finally:
        con.close()


def upsert_parquet_models[TModel: BaseModel](
    *,
    path: Path,
    new_rows: Sequence[TModel],
    model_cls: type[TModel],
    pk_fn: Callable[[TModel], Hashable],
    sort_fn: Callable[[TModel], tuple[object, ...]],
    validator_fn: Callable[[Sequence[TModel]], None] | None = None,
) -> int:
    """Atomically upsert `new_rows` into `path` with deterministic PK deduplication."""
    existing = read_parquet_models(path, model_cls)
    merged: dict[Hashable, TModel] = {pk_fn(row): row for row in existing}
    for row in new_rows:
        merged[pk_fn(row)] = row

    ordered = sorted(merged.values(), key=sort_fn)  # type: ignore[arg-type]
    if validator_fn is not None:
        validator_fn(ordered)

    path.parent.mkdir(parents=True, exist_ok=True)
    if not ordered:
        return 0

    field_names = list(model_cls.model_fields.keys())
    col_defs = ", ".join(
        f"{name} {_duckdb_sql_type(model_cls.model_fields[name].annotation)}"
        for name in field_names
    )
    placeholders = ", ".join("?" for _ in field_names)
    tuple_rows = [tuple(getattr(row, name) for name in field_names) for row in ordered]

    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_escaped = str(tmp_path.resolve()).replace("'", "''")
    con = duckdb.connect(":memory:")
    try:
        con.execute("SET TimeZone='UTC'")
        con.execute(f"CREATE TABLE staging ({col_defs})")
        con.executemany(f"INSERT INTO staging VALUES ({placeholders})", tuple_rows)
        con.execute(f"COPY staging TO '{tmp_escaped}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    finally:
        con.close()

    os.replace(tmp_path, path)
    return len(ordered)


def save_ingestion_manifest(path: Path, manifest: IngestionManifest) -> None:
    """Atomically persist `ingestion_manifest.json`."""
    atomic_write_text(path, manifest.model_dump_json(indent=2))


def load_ingestion_manifest(path: Path) -> IngestionManifest | None:
    """Load existing `ingestion_manifest.json` if present."""
    if not path.exists():
        return None
    return IngestionManifest.model_validate_json(path.read_text(encoding="utf-8"))
