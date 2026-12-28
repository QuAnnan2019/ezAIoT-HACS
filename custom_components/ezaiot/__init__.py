"""ezAIoT Home Assistant custom integration.

Keep this module free of import-time side effects: Quirk files loaded by ZHA
import the sibling `quirk_runtime` module, which imports this package first.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    DATA_ENTRIES,
    DATA_QUIRK_UPDATE_SERVICE,
    DATA_RESTART_MANAGER,
    DOMAIN,
    PLATFORMS,
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up ezAIoT from a config entry."""
    from .panel import async_register_panel
    from .quirk_lifecycle import async_initialize_managed_quirks
    from .quirk_update import QuirkUpdateService, async_start_update_tracking
    from .restart_manager import RestartManager
    from .websocket import async_register_websocket_commands

    domain_data = hass.data.setdefault(DOMAIN, {})
    entries = domain_data.setdefault(DATA_ENTRIES, set())
    entries.add(entry.entry_id)
    restart_manager = RestartManager(hass)
    await restart_manager.async_initialize()
    domain_data[DATA_RESTART_MANAGER] = restart_manager
    await async_initialize_managed_quirks(hass)

    update_service = QuirkUpdateService(hass)
    await update_service.async_initialize()
    domain_data[DATA_QUIRK_UPDATE_SERVICE] = update_service

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_start_update_tracking(hass, entry, update_service)

    await async_register_panel(hass)
    async_register_websocket_commands(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry and remove the panel after the last entry."""
    from .panel import async_remove_panel
    from .quirk_update import async_stop_update_tracking

    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        return True

    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    entries = domain_data.get(DATA_ENTRIES)
    if isinstance(entries, set):
        entries.discard(entry.entry_id)
        if not entries:
            async_stop_update_tracking(hass)
            async_remove_panel(hass)
            hass.data.pop(DOMAIN, None)
    return True
