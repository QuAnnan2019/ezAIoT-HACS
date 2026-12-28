"""Quirk package source resolution."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .managed_quirks import QuirkPackage


class QuirkSourceStatus(StrEnum):
    """Availability of the configured Quirk package source."""

    NOT_CONFIGURED = "not_configured"
    OK = "ok"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class QuirkSourceResult:
    """Result of resolving the latest Quirk package from the source."""

    status: QuirkSourceStatus
    package: QuirkPackage | None = None


async def async_get_quirk_source(hass: Any) -> QuirkSourceResult:
    """Return the latest Quirk package from the configured source.

    M1 placeholder: the GitHub Quirk source repository is not configured yet
    (see docs/PRD.md). The GitHub Release client is added in M3.
    """
    return QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED)
