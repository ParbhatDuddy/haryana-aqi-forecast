"""Shared Rich progress reporting and summary tables for long-running CLI commands."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Column, Table


@dataclass
class OperationStats:
    """Counters tracked for a single source/operation in a CLI run."""

    source: str
    operation: str
    fetched: int = 0
    processed: int = 0
    failed: int = 0
    skipped: int = 0
    retries: int = 0
    include_in_summary: bool = True


class ProgressReporter(Protocol):
    """Protocol for reporting progress without coupling core logic to Rich."""

    def start_task(
        self,
        key: str,
        *,
        source: str,
        operation: str,
        total: int | None,
        include_in_summary: bool = True,
    ) -> None:
        """Start a tracked operation (`total=None` uses an indeterminate spinner)."""
        ...

    def advance(
        self,
        key: str,
        *,
        step: int = 1,
        station: str = "",
        date_range: str = "",
        retry_status: str = "",
        fetched: int = 0,
        processed: int = 0,
        failed: int = 0,
        skipped: int = 0,
        retries: int = 0,
    ) -> None:
        """Advance progress and update live metadata and counters."""
        ...

    def set_total(self, key: str, total: int | None) -> None:
        """Update task total once known."""
        ...

    def finish_task(self, key: str) -> None:
        """Mark a task completed."""
        ...

    def get_detail(self, key: str) -> str:
        """Return the current formatted status detail string for `key`."""
        ...

    def get_stats(self) -> list[OperationStats]:
        """Return collected per-operation statistics."""
        ...


def _empty_stats() -> dict[str, OperationStats]:
    return {}


@dataclass
class NullProgressReporter:
    """No-op reporter used by non-CLI callers and tests that do not need terminal output."""

    _stats: dict[str, OperationStats] = field(default_factory=_empty_stats)

    def start_task(
        self,
        key: str,
        *,
        source: str,
        operation: str,
        total: int | None,
        include_in_summary: bool = True,
    ) -> None:
        self._stats[key] = OperationStats(
            source=source, operation=operation, include_in_summary=include_in_summary
        )

    def advance(
        self,
        key: str,
        *,
        step: int = 1,
        station: str = "",
        date_range: str = "",
        retry_status: str = "",
        fetched: int = 0,
        processed: int = 0,
        failed: int = 0,
        skipped: int = 0,
        retries: int = 0,
    ) -> None:
        st = self._stats.get(key)
        if st is None:
            return
        st.fetched += fetched
        st.processed += processed
        st.failed += failed
        st.skipped += skipped
        st.retries += retries

    def set_total(self, key: str, total: int | None) -> None:
        return None

    def finish_task(self, key: str) -> None:
        return None

    def get_detail(self, key: str) -> str:
        return ""

    def get_stats(self) -> list[OperationStats]:
        return list(self._stats.values())


class RichProgressReporter:
    """Context-managed Rich progress bar + indeterminate spinner for CLI commands."""

    def __init__(self, console: Console | None = None, *, transient: bool = False) -> None:
        self._console = console or Console()
        self._progress = Progress(
            SpinnerColumn(),
            TextColumn(
                "[bold cyan]{task.fields[source]}[/bold cyan] · {task.fields[operation]}",
                table_column=Column(no_wrap=True),
            ),
            BarColumn(bar_width=18),
            TaskProgressColumn(table_column=Column(no_wrap=True)),
            MofNCompleteColumn(table_column=Column(no_wrap=True)),
            TimeElapsedColumn(table_column=Column(no_wrap=True)),
            TextColumn("[dim]{task.fields[detail]}[/dim]"),
            console=self._console,
            transient=transient,
            refresh_per_second=6,
        )
        self._tasks: dict[str, TaskID] = {}
        self._stats: dict[str, OperationStats] = {}

    def __enter__(self) -> RichProgressReporter:
        self._progress.__enter__()
        return self

    def __exit__(self, *args: object) -> None:
        self._progress.__exit__(*args)  # type: ignore[arg-type]

    def start_task(
        self,
        key: str,
        *,
        source: str,
        operation: str,
        total: int | None,
        include_in_summary: bool = True,
    ) -> None:
        self._stats[key] = OperationStats(
            source=source, operation=operation, include_in_summary=include_in_summary
        )
        task_id = self._progress.add_task(
            operation,
            total=total,
            source=source,
            operation=operation,
            detail="starting...",
        )
        self._tasks[key] = task_id

    def _format_detail(
        self,
        st: OperationStats,
        *,
        station: str,
        date_range: str,
        retry_status: str,
    ) -> str:
        parts: list[str] = []
        if station:
            parts.append(station)
        if date_range:
            parts.append(date_range)
        if retry_status:
            parts.append(f"[yellow]{retry_status}[/yellow]")
        parts.append(f"fetched={st.fetched} proc={st.processed} fail={st.failed} skip={st.skipped}")
        return " | ".join(parts)

    def advance(
        self,
        key: str,
        *,
        step: int = 1,
        station: str = "",
        date_range: str = "",
        retry_status: str = "",
        fetched: int = 0,
        processed: int = 0,
        failed: int = 0,
        skipped: int = 0,
        retries: int = 0,
    ) -> None:
        st = self._stats.get(key)
        task_id = self._tasks.get(key)
        if st is None or task_id is None:
            return
        st.fetched += fetched
        st.processed += processed
        st.failed += failed
        st.skipped += skipped
        st.retries += retries
        detail = self._format_detail(
            st, station=station, date_range=date_range, retry_status=retry_status
        )
        self._progress.update(task_id, advance=step, detail=detail)
        self._progress.refresh()

    def set_total(self, key: str, total: int | None) -> None:
        task_id = self._tasks.get(key)
        if task_id is not None:
            self._progress.update(task_id, total=total)

    def finish_task(self, key: str) -> None:
        task_id = self._tasks.get(key)
        st = self._stats.get(key)
        if task_id is not None and st is not None:
            detail = self._format_detail(st, station="", date_range="", retry_status="")
            task = self._progress.tasks[task_id]
            completed = task.total if task.total is not None else task.completed
            self._progress.update(task_id, completed=completed, detail=detail)
            self._progress.refresh()

    def get_detail(self, key: str) -> str:
        """Return the current formatted status detail string for `key`."""
        task_id = self._tasks.get(key)
        if task_id is None:
            return ""
        return str(self._progress.tasks[task_id].fields.get("detail", ""))

    def get_stats(self) -> list[OperationStats]:
        return list(self._stats.values())

    def render_summary_table(self, title: str = "Run Summary") -> Table:
        """Build a compact Rich summary table of fetched/processed/failed/skipped counts."""
        table = Table(title=title)
        table.add_column("Source")
        table.add_column("Operation")
        table.add_column("Fetched", justify="right")
        table.add_column("Processed", justify="right")
        table.add_column("Failed", justify="right")
        table.add_column("Skipped", justify="right")
        table.add_column("Retries", justify="right")
        for st in self._stats.values():
            if not st.include_in_summary:
                continue
            fail_str = f"[red]{st.failed}[/red]" if st.failed > 0 else "0"
            table.add_row(
                st.source,
                st.operation,
                str(st.fetched),
                str(st.processed),
                fail_str,
                str(st.skipped),
                str(st.retries),
            )
        return table
