"""Rotating file logging setup with secret redaction for Story-to-Video Studio."""

from __future__ import annotations

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Iterable

from app.providers.registry import redact_secrets

DEFAULT_LOG_MAX_BYTES = 2 * 1024 * 1024  # 2 MB
DEFAULT_LOG_BACKUP_COUNT = 3
_HANDLER_TAG = "_studio_rotating_file_handler"

_KEY_PATTERN = re.compile(
    r"(?:"
    r"AIza[0-9A-Za-z_\-]{8,}"
    r"|gsk_[0-9A-Za-z_\-]{8,}"
    r"|key_[0-9A-Za-z_\-]{8,}"
    r"|sk_[0-9A-Za-z_\-]{8,}"
    r"|sk-[0-9A-Za-z_\-]{8,}"
    r"|Bearer\s+[0-9A-Za-z_\-\.=]{8,}"
    r")"
)


def scrub_log_text(text: str, extra_secrets: Iterable[str | None] = ()) -> str:
    """Redact explicit secret substrings and common API key / bearer token patterns."""
    cleaned = redact_secrets(str(text or ""), extra_secrets)
    return _KEY_PATTERN.sub(
        lambda m: "Bearer [REDACTED]" if m.group(0).startswith("Bearer ") else "[REDACTED]",
        cleaned,
    )


class SecretRedactingFilter(logging.Filter):
    """Logging filter that scrubs secrets from record message and args before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = scrub_log_text(rendered)
            if scrubbed != rendered:
                record.msg = scrubbed
                record.args = ()
        except Exception:
            # Never break logging or swallow record emission on formatting surprises.
            record.msg = "[LOG MESSAGE REDACTION FALLBACK]"
            record.args = ()
        return True


def _is_running_under_unittest() -> bool:
    return "unittest" in sys.modules and "pytest" not in sys.modules


def _parse_pos_int(raw: str | None, default: int, *, minimum: int = 1) -> int:
    try:
        val = int(str(raw or "").strip())
        return val if val >= minimum else default
    except (TypeError, ValueError):
        return default


def configure_backend_logging(
    log_path: Path | None = None,
    *,
    max_bytes: int | None = None,
    backup_count: int | None = None,
    force_in_tests: bool = False,
) -> RotatingFileHandler | None:
    """Attach a secret-redacting RotatingFileHandler to the 'app' logger namespace.

    - Skips attaching to the live storage/logs path when running under unittest unless
      force_in_tests=True (or an explicit log_path is provided).
    - Guarded against duplicate handlers.
    - Wraps I/O in try/except OSError so logging failures never crash startup.
    """
    if log_path is None and not force_in_tests and _is_running_under_unittest():
        return None

    target_logger = logging.getLogger("app")
    if target_logger.level == logging.NOTSET:
        target_logger.setLevel(logging.INFO)

    for existing in target_logger.handlers:
        if getattr(existing, _HANDLER_TAG, False):
            return existing if isinstance(existing, RotatingFileHandler) else None

    repo_root = Path(__file__).resolve().parents[2]
    resolved_path = Path(log_path) if log_path is not None else (repo_root / "storage" / "logs" / "backend.log")
    resolved_max = (
        max(1024, int(max_bytes))
        if max_bytes is not None
        else _parse_pos_int(os.getenv("STUDIO_LOG_MAX_BYTES"), DEFAULT_LOG_MAX_BYTES, minimum=1024)
    )
    resolved_backups = (
        max(0, int(backup_count))
        if backup_count is not None
        else _parse_pos_int(os.getenv("STUDIO_LOG_BACKUP_COUNT"), DEFAULT_LOG_BACKUP_COUNT, minimum=0)
    )

    try:
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            str(resolved_path),
            maxBytes=resolved_max,
            backupCount=resolved_backups,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
        handler.addFilter(SecretRedactingFilter())
        setattr(handler, _HANDLER_TAG, True)
        target_logger.addHandler(handler)
        return handler
    except OSError as exc:
        print(f"[logging_setup] Could not initialize file logger at {resolved_path}: {exc}", file=sys.stderr)
        return None
