"""Structured logging with automatic secret redaction."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from rich.logging import RichHandler


class SecretRedactionFilter(logging.Filter):
    """Redact known secret values from log messages and formatted arguments."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = [secret for secret in secrets if secret]

    def _redact(self, text: str) -> str:
        redacted = text
        for secret in self._secrets:
            redacted = redacted.replace(secret, "***REDACTED***")
        return redacted

    def filter(self, record: logging.LogRecord) -> bool:
        if not self._secrets:
            return True

        # Render first when args exist so secrets inside args are also scrubbed.
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = self._redact(rendered)
        record.args = ()
        return True


def configure_logging(
    level: int = logging.INFO,
    secrets: Iterable[str] = (),
) -> logging.Logger:
    """Configure package logging with Rich output and secret redaction."""
    logger = logging.getLogger("haryana_aqi")
    logger.setLevel(level)
    logger.handlers.clear()
    logger.propagate = False

    handler = RichHandler(
        rich_tracebacks=True,
        show_path=False,
        markup=False,
    )
    handler.setLevel(level)
    handler.addFilter(SecretRedactionFilter(secrets=secrets))
    logger.addHandler(handler)
    return logger
