"""Shared rate-limited, disk-cached, retryable HTTP transport and manifest logging."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal, cast

import httpx
from pydantic import BaseModel

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
PARSER_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0.0"


class ApiAuthError(RuntimeError):
    """Raised when an API rejects credentials (401/403) or required key is missing."""


class ApiRequestError(RuntimeError):
    """Raised when an HTTP request fails after retries."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_count: int = 0,
        endpoint: str = "",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_count = retry_count
        self.endpoint = endpoint


class CacheManifestEntry(BaseModel):
    """Append-only raw cache manifest entry with redacted parameters."""

    source: str
    endpoint: str
    redacted_params: dict[str, Any]
    fetched_at_utc: datetime
    http_status: int | None
    response_sha256: str | None
    byte_size: int
    parser_version: str = PARSER_VERSION
    schema_version: str = SCHEMA_VERSION
    request_status: Literal["ok", "cached_hit", "failed_retry_exhausted"]


def redact_secrets(text: str, secrets: Iterable[str]) -> str:
    """Replace any sensitive credential strings with `[REDACTED]`."""
    redacted = text
    for secret in secrets:
        cleaned = secret.strip()
        if cleaned:
            redacted = redacted.replace(cleaned, "[REDACTED]")
    return redacted


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write text to `path` using a sibling `.tmp` file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_path.write_text(content, encoding=encoding)
    os.replace(tmp_path, path)


def atomic_append_jsonl(path: Path, line_obj: BaseModel) -> None:
    """Append one JSON line to `path` safely."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line_obj.model_dump_json() + "\n")


def _parse_int_header(headers: httpx.Headers, key: str) -> int | None:
    raw = headers.get(key)
    if raw is None:
        return None
    try:
        return int(raw.strip())
    except ValueError:
        return None


def _parse_retry_after_seconds(headers: httpx.Headers) -> float | None:
    raw = headers.get("retry-after")
    if raw is None:
        return None
    stripped = raw.strip()
    try:
        return max(float(stripped), 0.0)
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(stripped)
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        return max((target.astimezone(UTC) - datetime.now(UTC)).total_seconds(), 0.0)
    except TypeError, ValueError:
        return None


class CachedHttpClient:
    """Rate-limited, disk-cached HTTP client with retries and redacted manifest."""

    def __init__(
        self,
        *,
        source: str,
        base_url: str,
        cache_dir: Path,
        manifest_path: Path | None = None,
        safe_requests_per_minute: int = 55,
        timeout_seconds: float = 30.0,
        max_retries: int = 5,
        backoff_base_seconds: float = 1.5,
        max_backoff_seconds: float = 30.0,
        secrets: Iterable[str] = (),
        headers: dict[str, str] | None = None,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        min_request_interval_seconds: float | None = None,
        refresh: bool = False,
        on_retry: Callable[[int, int, int | None, float], None] | None = None,
    ) -> None:
        self._source = source
        self._base_url = base_url.rstrip("/")
        self._cache_dir = cache_dir
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._manifest_path = manifest_path
        self._max_retries = max_retries
        self._backoff_base = backoff_base_seconds
        self._max_backoff = max_backoff_seconds
        self._secrets = [s.strip() for s in secrets if s.strip()]
        self._headers = headers or {}
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            base_url=self._base_url,
            timeout=timeout_seconds,
        )
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._jitter = jitter_fn
        self._min_interval = (
            60.0 / safe_requests_per_minute
            if min_request_interval_seconds is None
            else min_request_interval_seconds
        )
        self._refresh = refresh
        self._on_retry = on_retry
        self._last_request_ts: float | None = None
        self._requests_made = 0

    def __enter__(self) -> CachedHttpClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close owned httpx client."""
        if self._owns_client:
            self._client.close()

    @property
    def requests_made(self) -> int:
        """Total live HTTP requests executed."""
        return self._requests_made

    def set_on_retry(self, callback: Callable[[int, int, int | None, float], None] | None) -> None:
        """Attach or clear live retry callback `(attempt, max_retries, status_code, delay)`."""
        self._on_retry = callback

    def _cache_path(self, endpoint: str, params: dict[str, Any], ext: str) -> Path:
        redacted_ep = redact_secrets(endpoint, self._secrets)
        redacted_prm = {
            k: redact_secrets(str(v), self._secrets) if isinstance(v, str) else v
            for k, v in params.items()
        }
        payload = json.dumps({"endpoint": redacted_ep, "params": redacted_prm}, sort_keys=True)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
        return self._cache_dir / f"{self._source}_{digest}.{ext}"

    def _pace_request(self) -> None:
        if self._last_request_ts is None or self._min_interval <= 0:
            return
        elapsed = self._monotonic() - self._last_request_ts
        remaining = self._min_interval - elapsed
        if remaining > 0:
            self._sleep(remaining)

    def _compute_backoff_delay(self, attempt: int, retry_after: float | None = None) -> float:
        exp_delay = min(self._backoff_base * (2**attempt), self._max_backoff)
        jitter = self._jitter(0.0, 0.25 * exp_delay)
        delay = min(exp_delay + jitter, self._max_backoff)
        if retry_after is not None:
            delay = max(delay, min(retry_after, self._max_backoff))
        return delay

    def _record_manifest(
        self,
        *,
        endpoint: str,
        params: dict[str, Any],
        http_status: int | None,
        raw_text: str | None,
        request_status: Literal["ok", "cached_hit", "failed_retry_exhausted"],
    ) -> None:
        if self._manifest_path is None:
            return
        redacted_ep = redact_secrets(endpoint, self._secrets)
        redacted_prm: dict[str, Any] = {
            k: redact_secrets(str(v), self._secrets) if isinstance(v, str) else v
            for k, v in params.items()
        }
        encoded = raw_text.encode("utf-8") if raw_text is not None else b""
        entry = CacheManifestEntry(
            source=self._source,
            endpoint=redacted_ep,
            redacted_params=redacted_prm,
            fetched_at_utc=datetime.now(UTC),
            http_status=http_status,
            response_sha256=hashlib.sha256(encoded).hexdigest() if raw_text is not None else None,
            byte_size=len(encoded),
            request_status=request_status,
        )
        atomic_append_jsonl(self._manifest_path, entry)

    def _fetch_raw_with_retries(self, endpoint: str, params: dict[str, Any]) -> tuple[int, str]:
        url = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        if self._client.base_url == httpx.URL(""):
            url = f"{self._base_url}{url}"
        redacted_ep = redact_secrets(endpoint, self._secrets)

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            self._pace_request()
            try:
                self._last_request_ts = self._monotonic()
                response = self._client.get(url, params=params, headers=self._headers)
                self._requests_made += 1
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt >= self._max_retries:
                    self._record_manifest(
                        endpoint=endpoint,
                        params=params,
                        http_status=None,
                        raw_text=None,
                        request_status="failed_retry_exhausted",
                    )
                    raise ApiRequestError(
                        redact_secrets(
                            f"{self._source} transport error on {redacted_ep}: {exc}",
                            self._secrets,
                        ),
                        status_code=None,
                        retry_count=attempt,
                        endpoint=redacted_ep,
                    ) from exc
                delay = self._compute_backoff_delay(attempt)
                if self._on_retry is not None:
                    self._on_retry(attempt + 1, self._max_retries, None, delay)
                logger.warning(
                    "%s transport error on %s (attempt %d/%d); sleeping %.2fs",
                    self._source,
                    redacted_ep,
                    attempt + 1,
                    self._max_retries + 1,
                    delay,
                )
                self._sleep(delay)
                continue

            if response.status_code in (401, 403):
                self._record_manifest(
                    endpoint=endpoint,
                    params=params,
                    http_status=response.status_code,
                    raw_text=None,
                    request_status="failed_retry_exhausted",
                )
                raise ApiAuthError(
                    f"{self._source} rejected credentials (HTTP {response.status_code}) "
                    f"on {redacted_ep}."
                )

            if response.status_code in RETRYABLE_STATUS_CODES:
                retry_after = _parse_retry_after_seconds(response.headers)
                if attempt >= self._max_retries:
                    self._record_manifest(
                        endpoint=endpoint,
                        params=params,
                        http_status=response.status_code,
                        raw_text=None,
                        request_status="failed_retry_exhausted",
                    )
                    raise ApiRequestError(
                        f"{self._source} HTTP {response.status_code} on {redacted_ep} "
                        f"after {attempt} retries.",
                        status_code=response.status_code,
                        retry_count=attempt,
                        endpoint=redacted_ep,
                    )
                delay = self._compute_backoff_delay(attempt, retry_after=retry_after)
                if self._on_retry is not None:
                    self._on_retry(attempt + 1, self._max_retries, response.status_code, delay)
                logger.warning(
                    "%s HTTP %d on %s (attempt %d/%d); sleeping %.2fs",
                    self._source,
                    response.status_code,
                    redacted_ep,
                    attempt + 1,
                    self._max_retries + 1,
                    delay,
                )
                self._sleep(delay)
                continue

            if response.status_code >= 400:
                self._record_manifest(
                    endpoint=endpoint,
                    params=params,
                    http_status=response.status_code,
                    raw_text=None,
                    request_status="failed_retry_exhausted",
                )
                raise ApiRequestError(
                    f"{self._source} HTTP {response.status_code} on {redacted_ep}: "
                    f"{redact_secrets(response.text[:200], self._secrets)}",
                    status_code=response.status_code,
                    retry_count=attempt,
                    endpoint=redacted_ep,
                )

            remaining = _parse_int_header(response.headers, "x-ratelimit-remaining")
            reset_sec = _parse_int_header(response.headers, "x-ratelimit-reset")
            if remaining is not None and remaining <= 2:
                pause = float(reset_sec + 1 if reset_sec is not None else 5)
                self._sleep(max(pause, 1.0))

            return response.status_code, response.text

        raise ApiRequestError(
            f"{self._source} failed on {redacted_ep}: {last_exc}",
            status_code=None,
            retry_count=self._max_retries,
            endpoint=redacted_ep,
        )

    def get_json(
        self, endpoint: str, params: dict[str, Any], *, bypass_cache: bool = False
    ) -> dict[str, Any]:
        """Fetch JSON endpoint with disk cache and redacted manifest logging."""
        cache_path = self._cache_path(endpoint, params, "json")
        if not self._refresh and not bypass_cache and cache_path.exists():
            try:
                cached: object = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(cached, dict):
                    cached_map = cast(dict[str, Any], cached)
                    raw_payload: object = cached_map.get("payload")
                    if isinstance(raw_payload, dict):
                        payload = cast(dict[str, Any], raw_payload)
                        self._record_manifest(
                            endpoint=endpoint,
                            params=params,
                            http_status=200,
                            raw_text=json.dumps(payload),
                            request_status="cached_hit",
                        )
                        return payload
            except OSError, json.JSONDecodeError:
                pass

        status_code, raw_text = self._fetch_raw_with_retries(endpoint, params)
        parsed: object = json.loads(raw_text)
        if not isinstance(parsed, dict):
            redacted_ep = redact_secrets(endpoint, self._secrets)
            raise ApiRequestError(
                f"Expected JSON object from {self._source} {redacted_ep}",
                status_code=status_code,
                endpoint=redacted_ep,
            )
        payload = cast(dict[str, Any], parsed)
        if not bypass_cache:
            wrapper = {
                "source": self._source,
                "endpoint": redact_secrets(endpoint, self._secrets),
                "params": {
                    k: redact_secrets(str(v), self._secrets) if isinstance(v, str) else v
                    for k, v in params.items()
                },
                "cached_at_utc": datetime.now(UTC).isoformat(),
                "payload": payload,
            }
            atomic_write_text(cache_path, json.dumps(wrapper, indent=2))
        self._record_manifest(
            endpoint=endpoint,
            params=params,
            http_status=status_code,
            raw_text=raw_text,
            request_status="ok",
        )
        return payload

    def get_text(
        self, endpoint: str, params: dict[str, Any] | None = None, *, bypass_cache: bool = False
    ) -> str:
        """Fetch text/CSV endpoint with disk cache and redacted manifest logging."""
        prm = params or {}
        cache_path = self._cache_path(endpoint, prm, "txt")
        if not self._refresh and not bypass_cache and cache_path.exists():
            try:
                text = cache_path.read_text(encoding="utf-8")
                self._record_manifest(
                    endpoint=endpoint,
                    params=prm,
                    http_status=200,
                    raw_text=text,
                    request_status="cached_hit",
                )
                return text
            except OSError:
                pass

        status_code, raw_text = self._fetch_raw_with_retries(endpoint, prm)
        if not bypass_cache:
            atomic_write_text(cache_path, raw_text)
        self._record_manifest(
            endpoint=endpoint,
            params=prm,
            http_status=status_code,
            raw_text=raw_text,
            request_status="ok",
        )
        return raw_text
