"""Initialization of the managed Quirk directory and package at setup."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from .const import DATA_QUIRK_SOURCE_STATUS, DOMAIN
from .managed_quirks import (
    DirectoryStatus,
    QuirkDeploymentError,
    deploy_package,
    ensure_managed_directory,
    read_manifest,
)
from .quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
    async_get_quirk_source,
)

_LOGGER = logging.getLogger(__name__)
QuirkSourceLoader = Callable[[Any], Awaitable[QuirkSourceResult]]


async def async_initialize_managed_quirks(
    hass: Any,
    source_loader: QuirkSourceLoader | None = None,
) -> QuirkSourceStatus:
    """Ensure the managed directory and install an initial package when allowed."""
    loader = source_loader or async_get_quirk_source
    config_dir = Path(hass.config.config_dir)

    directory = await hass.async_add_executor_job(
        ensure_managed_directory, config_dir
    )
    source_status = QuirkSourceStatus.ERROR
    if directory is DirectoryStatus.READY:
        manifest = await hass.async_add_executor_job(read_manifest, config_dir)
        if manifest is not None:
            # An installed package is kept; setup never overwrites it.
            source_status = QuirkSourceStatus.OK
        else:
            source_status = await _async_install_initial_package(
                hass, config_dir, loader
            )

    domain_data = hass.data.setdefault(DOMAIN, {})
    domain_data[DATA_QUIRK_SOURCE_STATUS] = source_status
    return source_status


async def _async_install_initial_package(
    hass: Any,
    config_dir: Path,
    loader: QuirkSourceLoader,
) -> QuirkSourceStatus:
    try:
        result = await loader(hass)
    except Exception:  # noqa: BLE001 - source failures must not break setup
        _LOGGER.warning("Unable to resolve the configured Quirk source")
        return QuirkSourceStatus.ERROR

    if not isinstance(result, QuirkSourceResult):
        _LOGGER.warning("Quirk source returned an invalid result")
        return QuirkSourceStatus.ERROR
    if result.status is QuirkSourceStatus.NOT_CONFIGURED:
        return QuirkSourceStatus.NOT_CONFIGURED
    if result.status is not QuirkSourceStatus.OK or result.package is None:
        return QuirkSourceStatus.ERROR

    try:
        await hass.async_add_executor_job(
            deploy_package, config_dir, result.package
        )
    except (QuirkDeploymentError, OSError):
        _LOGGER.warning("Unable to deploy the initial managed Quirk package")
        return QuirkSourceStatus.ERROR
    return QuirkSourceStatus.OK
