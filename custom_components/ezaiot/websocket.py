"""WebSocket API for the ezAIoT sidebar panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DATA_RESTART_MANAGER, DATA_WEBSOCKET_REGISTERED, DOMAIN
from .panel_status import async_build_status_payload
from .restart_manager import RestartManager, RestartRequestError


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/status"})
@websocket_api.async_response
async def websocket_status(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the live, read-only ezAIoT panel status."""
    connection.send_result(msg["id"], await async_build_status_payload(hass))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/recheck"})
@websocket_api.async_response
async def websocket_recheck(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Re-run local checks and return a fresh status payload."""
    connection.send_result(msg["id"], await async_build_status_payload(hass))


def _restart_manager(hass: HomeAssistant) -> RestartManager | None:
    domain_data = hass.data.get(DOMAIN)
    if isinstance(domain_data, dict):
        manager = domain_data.get(DATA_RESTART_MANAGER)
        if isinstance(manager, RestartManager):
            return manager
    return None


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/restart"})
@websocket_api.async_response
async def websocket_restart(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Request a Home Assistant Core restart (administrators only)."""
    manager = _restart_manager(hass)
    if manager is None:
        connection.send_error(
            msg["id"],
            "restart_unavailable",
            "Restart is not available",
        )
        return
    try:
        state = await manager.async_request_restart()
    except RestartRequestError as err:
        connection.send_error(
            msg["id"],
            err.code,
            "Unable to restart Home Assistant",
        )
        return
    connection.send_result(msg["id"], {"restart": state.to_payload()})


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register the ezAIoT WebSocket commands once."""
    if hass.data.get(DATA_WEBSOCKET_REGISTERED):
        return
    websocket_api.async_register_command(hass, websocket_status)
    websocket_api.async_register_command(hass, websocket_recheck)
    websocket_api.async_register_command(hass, websocket_restart)
    hass.data[DATA_WEBSOCKET_REGISTERED] = True
