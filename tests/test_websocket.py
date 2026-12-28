"""Tests for the ezAIoT WebSocket API skeleton."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import custom_components.ezaiot.websocket as websocket
from custom_components.ezaiot.const import DOMAIN, INTEGRATION_VERSION


def test_status_handler_returns_minimal_payload() -> None:
    """ezaiot/status reports only public integration metadata."""
    connection = SimpleNamespace(send_result=Mock())
    message = {"id": 7, "type": "ezaiot/status"}

    asyncio.run(
        websocket.websocket_status.__wrapped__(
            SimpleNamespace(), connection, message
        )
    )

    connection.send_result.assert_called_once_with(
        7,
        {
            "domain": DOMAIN,
            "version": INTEGRATION_VERSION,
            "status": "scaffold",
        },
    )
    assert websocket.websocket_status._ws_command == "ezaiot/status"


def test_register_websocket_commands_is_idempotent(monkeypatch) -> None:
    """Registering the same status command twice does not duplicate it."""
    calls: list[object] = []
    monkeypatch.setattr(
        websocket.websocket_api,
        "async_register_command",
        lambda hass, handler: calls.append(handler),
    )
    hass = SimpleNamespace(data={})

    websocket.async_register_websocket_commands(hass)
    websocket.async_register_websocket_commands(hass)

    assert calls == [websocket.websocket_status]
