"""Assemble the live panel status from Home Assistant state."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .const import (
    DATA_QUIRK_SOURCE_STATUS,
    DATA_RESTART_STATE,
    DOMAIN,
    EXPECTED_QUIRK_PATH,
    INTEGRATION_VERSION,
)
from .device_status import collect_ezaiot_devices
from .managed_quirks import (
    DirectoryStatus,
    directory_status,
    managed_directory_path,
    read_manifest,
)
from .quirk_source import QuirkSourceStatus
from .restart_manager import RestartState
from .state_machine import build_panel_status
from .yaml_status import async_get_yaml_status


def current_quirk_source_status(hass: Any) -> QuirkSourceStatus:
    """Return the Quirk source status recorded during integration setup."""
    domain_data = hass.data.get(DOMAIN)
    raw: object = None
    if isinstance(domain_data, dict):
        raw = domain_data.get(DATA_QUIRK_SOURCE_STATUS)
    if isinstance(raw, QuirkSourceStatus):
        return raw
    if isinstance(raw, str):
        try:
            return QuirkSourceStatus(raw)
        except ValueError:
            return QuirkSourceStatus.ERROR
    return QuirkSourceStatus.NOT_CONFIGURED


def current_restart_state(hass: Any) -> RestartState:
    """Return the restart state recorded for this Home Assistant process."""
    domain_data = hass.data.get(DOMAIN)
    if isinstance(domain_data, dict):
        raw = domain_data.get(DATA_RESTART_STATE)
        if isinstance(raw, RestartState):
            return raw
    return RestartState()


async def async_build_status_payload(hass: Any) -> dict[str, Any]:
    """Compute a fresh, redacted status payload for the sidebar panel."""
    config_dir = Path(hass.config.config_dir)
    managed_dir = managed_directory_path(config_dir)

    current_directory = await hass.async_add_executor_job(
        directory_status, config_dir
    )
    installed_version: str | None = None
    if current_directory is DirectoryStatus.READY:
        manifest = await hass.async_add_executor_job(read_manifest, config_dir)
        if manifest is not None:
            installed_version = manifest.version

    current_yaml = await async_get_yaml_status(hass, managed_dir)
    devices = collect_ezaiot_devices(hass, installed_version)
    source_status = current_quirk_source_status(hass)
    restart = current_restart_state(hass)

    status = build_panel_status(
        devices=devices,
        yaml_status=current_yaml,
        directory_status=current_directory,
        installed_version=installed_version,
        source_status=source_status,
        expected_path=EXPECTED_QUIRK_PATH,
        integration_version=INTEGRATION_VERSION,
        restart=restart,
    )
    return status.to_payload()
