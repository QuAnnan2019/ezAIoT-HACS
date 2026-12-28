"""WebSocket API for the ezAIoT sidebar panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DATA_WEBSOCKET_REGISTERED, DOMAIN, INTEGRATION_VERSION


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/status"})
@websocket_api.async_response
async def websocket_status(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return minimal read-only integration status."""
    connection.send_result(
        msg["id"],
        {
            "domain": DOMAIN,
            "version": INTEGRATION_VERSION,
            "status": "scaffold",
        },
    )


@callback
def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register the ezAIoT WebSocket commands once."""
    if hass.data.get(DATA_WEBSOCKET_REGISTERED):
        return
    websocket_api.async_register_command(hass, websocket_status)
    hass.data[DATA_WEBSOCKET_REGISTERED] = True
