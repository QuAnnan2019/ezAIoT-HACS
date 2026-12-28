"""WebSocket API for the ezAIoT sidebar panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DATA_WEBSOCKET_REGISTERED, DOMAIN
from .panel_status import async_build_status_payload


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


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register the ezAIoT WebSocket commands once."""
    if hass.data.get(DATA_WEBSOCKET_REGISTERED):
        return
    websocket_api.async_register_command(hass, websocket_status)
    websocket_api.async_register_command(hass, websocket_recheck)
    hass.data[DATA_WEBSOCKET_REGISTERED] = True
