"""Tests for the ezAIoT WebSocket API commands."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import custom_components.ezaiot.websocket as websocket
from custom_components.ezaiot.const import DOMAIN, INTEGRATION_VERSION


def test_status_and_recheck_handlers_return_live_payload(
    monkeypatch,
) -> None:
    """Both read-only commands return the freshly computed panel status."""
    payload = {
        "domain": DOMAIN,
        "version": INTEGRATION_VERSION,
        "state": "scenario_a",
    }

    async def fake_builder(hass: object) -> dict[str, object]:
        return payload

    monkeypatch.setattr(websocket, "async_build_status_payload", fake_builder)
    for handler, command in (
        (websocket.websocket_status, "ezaiot/status"),
        (websocket.websocket_recheck, "ezaiot/recheck"),
    ):
        connection = SimpleNamespace(send_result=Mock())
        message = {"id": 7, "type": command}
        asyncio.run(
            handler.__wrapped__(SimpleNamespace(), connection, message)
        )
        connection.send_result.assert_called_once_with(7, payload)
        assert handler._ws_command == command


def test_websocket_commands_are_declared_with_expected_types() -> None:
    """Only the documented read-only command types are declared."""
    assert websocket.websocket_status._ws_command == "ezaiot/status"
    assert websocket.websocket_recheck._ws_command == "ezaiot/recheck"


def test_register_websocket_commands_is_idempotent(monkeypatch) -> None:
    """Registering the read-only commands twice does not duplicate them."""
    calls: list[object] = []
    monkeypatch.setattr(
        websocket.websocket_api,
        "async_register_command",
        lambda hass, handler: calls.append(handler),
    )
    hass = SimpleNamespace(data={})

    websocket.async_register_websocket_commands(hass)
    websocket.async_register_websocket_commands(hass)

    assert calls == [websocket.websocket_status, websocket.websocket_recheck]
