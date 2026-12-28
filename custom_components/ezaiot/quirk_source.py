"""Quirk package source resolution."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from homeassistant.helpers import aiohttp_client

from .const import QUIRK_RELEASE_REPOSITORY
from .managed_quirks import QuirkPackage
from .quirk_release import QuirkRelease, QuirkReleaseError
from .quirk_release_client import GitHubQuirkReleaseClient

_LOGGER = logging.getLogger(__name__)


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
    release: QuirkRelease | None = None


async def async_get_quirk_source(hass: Any) -> QuirkSourceResult:
    """Return the latest verified Quirk package from the configured source."""
    repository = QUIRK_RELEASE_REPOSITORY
    if not isinstance(repository, str) or not repository.strip():
        return QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED)
    try:
        session = aiohttp_client.async_get_clientsession(hass)
        client = GitHubQuirkReleaseClient(session, repository.strip())
        release = await client.async_fetch_latest()
    except QuirkReleaseError as err:
        _LOGGER.warning("Unable to resolve Quirk release: %s", err.code)
        return QuirkSourceResult(status=QuirkSourceStatus.ERROR)
    except Exception:  # noqa: BLE001 - never break setup on source failures
        _LOGGER.warning("Unexpected failure resolving Quirk release")
        return QuirkSourceResult(status=QuirkSourceStatus.ERROR)
    return QuirkSourceResult(
        status=QuirkSourceStatus.OK,
        package=release.package,
        release=release,
    )
