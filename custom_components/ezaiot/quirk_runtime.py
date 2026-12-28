"""In-memory registry for Quirk self-reports.

Quirk device classes loaded by ZHA call `report_applied()` when they are
instantiated. The registry lives only in the current Home Assistant process
and is never persisted, so every report belongs to the current boot.

This module must stay free of Home Assistant imports and must never raise
when called from a Quirk file: reporting failures must not break device
recognition.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Lock
from typing import Final

_MAX_IDENTIFIER_LENGTH: Final = 128
_MAX_VERSION_LENGTH: Final = 64
_MAX_SOURCE_LENGTH: Final = 512


@dataclass(frozen=True, slots=True)
class AppliedQuirk:
    """A single Quirk application report."""

    ieee: str
    version: str
    source_file: str
    reported_at: float


_LOCK: Final = Lock()
_APPLIED: dict[str, AppliedQuirk] = {}


def _clean(value: object, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > max_length:
        return None
    return cleaned


def report_applied(ieee: object, version: object, source_file: object) -> bool:
    """Record that a Quirk device class was instantiated for a device.

    Invalid input is ignored and never raises. Returns True when a report was
    stored and False otherwise.
    """
    ieee_text = _clean(ieee, _MAX_IDENTIFIER_LENGTH)
    version_text = _clean(version, _MAX_VERSION_LENGTH)
    source_text = _clean(source_file, _MAX_SOURCE_LENGTH)
    if ieee_text is None or version_text is None or source_text is None:
        return False

    record = AppliedQuirk(
        ieee=ieee_text,
        version=version_text,
        source_file=source_text,
        reported_at=time.monotonic(),
    )
    with _LOCK:
        _APPLIED[ieee_text] = record
    return True


def snapshot() -> dict[str, AppliedQuirk]:
    """Return a copy of the current reports."""
    with _LOCK:
        return dict(_APPLIED)


def clear() -> None:
    """Remove all reports; intended for tests."""
    with _LOCK:
        _APPLIED.clear()
