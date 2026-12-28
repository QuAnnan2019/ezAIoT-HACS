"""Tests for the ezAIoT WebSocket API commands."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import Unauthorized

import custom_components.ezaiot.websocket as websocket
from custom_components.ezaiot import restart_manager
from custom_components.ezaiot.const import (
    DATA_RESTART_MANAGER,
    DOMAIN,
    INTEGRATION_VERSION,
)
from custom_components.ezaiot.restart_manager import RestartManager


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
    """The documented command types are declared on the handlers."""
    assert websocket.websocket_status._ws_command == "ezaiot/status"
    assert websocket.websocket_recheck._ws_command == "ezaiot/recheck"
    assert websocket.websocket_restart._ws_command == "ezaiot/restart"
    assert (
        websocket.websocket_download_diagnostics._ws_command
        == "ezaiot/download_diagnostics"
    )


def test_register_websocket_commands_is_idempotent(monkeypatch) -> None:
    """Registering the commands twice does not duplicate them."""
    calls: list[object] = []
    monkeypatch.setattr(
        websocket.websocket_api,
        "async_register_command",
        lambda hass, handler: calls.append(handler),
    )
    hass = SimpleNamespace(data={})

    websocket.async_register_websocket_commands(hass)
    websocket.async_register_websocket_commands(hass)

    assert calls == [
        websocket.websocket_status,
        websocket.websocket_recheck,
        websocket.websocket_restart,
        websocket.websocket_download_diagnostics,
    ]


class _FakeStore:
    def __init__(self) -> None:
        self.data: dict[str, object] | None = None

    async def async_load(self) -> dict[str, object] | None:
        return self.data

    async def async_save(self, data: dict[str, object]) -> None:
        self.data = data


def _admin_connection():
    return SimpleNamespace(
        user=SimpleNamespace(is_admin=True),
        send_result=Mock(),
        send_error=Mock(),
    )


def _restart_hass(error: Exception | None = None):
    service_mock = AsyncMock()
    if error is not None:
        service_mock.side_effect = error
    services = SimpleNamespace(async_call=service_mock)
    hass = SimpleNamespace(data={}, services=services)
    manager = RestartManager(hass, store=_FakeStore())
    manager.register()
    return hass, service_mock


def test_restart_command_requires_admin() -> None:
    """Non-admin and unauthenticated connections are rejected."""
    msg = {"id": 3, "type": "ezaiot/restart"}
    for user in (None, SimpleNamespace(is_admin=False)):
        connection = SimpleNamespace(
            user=user,
            send_result=Mock(),
            send_error=Mock(),
        )
        with pytest.raises(Unauthorized):
            websocket.websocket_restart(
                SimpleNamespace(data={}),
                connection,
                msg,
            )
        connection.send_result.assert_not_called()


def test_restart_command_sends_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """The admin command persists the request and reports it."""
    monkeypatch.setattr(
        restart_manager, "_utc_now", lambda: "2026-12-28T04:00:00+00:00"
    )
    hass, service_call = _restart_hass()
    connection = _admin_connection()

    asyncio.run(
        websocket.websocket_restart.__wrapped__.__wrapped__(
            hass,
            connection,
            {"id": 9, "type": "ezaiot/restart"},
        )
    )

    service_call.assert_awaited_once_with(
        "homeassistant", "restart", {}, blocking=True
    )
    connection.send_result.assert_called_once_with(
        9,
        {
            "restart": {
                "requested": True,
                "requested_at": "2026-12-28T04:00:00+00:00",
                "last_restart_at": None,
            }
        },
    )
    connection.send_error.assert_not_called()
    assert hass.data[DOMAIN][DATA_RESTART_MANAGER].state.requested is True


def test_restart_command_reports_service_failure() -> None:
    """A refused Home Assistant restart becomes a client error."""
    hass, _ = _restart_hass(error=RuntimeError("config invalid"))
    connection = _admin_connection()

    asyncio.run(
        websocket.websocket_restart.__wrapped__.__wrapped__(
            hass,
            connection,
            {"id": 10, "type": "ezaiot/restart"},
        )
    )

    connection.send_error.assert_called_once_with(
        10, "restart_failed", "Unable to restart Home Assistant"
    )
    connection.send_result.assert_not_called()


def test_restart_command_reports_unavailable_without_manager() -> None:
    """A missing manager returns a safe error instead of crashing."""
    connection = _admin_connection()

    asyncio.run(
        websocket.websocket_restart.__wrapped__.__wrapped__(
            SimpleNamespace(data={}),
            connection,
            {"id": 11, "type": "ezaiot/restart"},
        )
    )

    connection.send_error.assert_called_once_with(
        11, "restart_unavailable", "Restart is not available"
    )


def test_download_diagnostics_requires_admin() -> None:
    """Non-admin and unauthenticated connections cannot export diagnostics."""
    msg = {"id": 20, "type": "ezaiot/download_diagnostics"}
    for user in (None, SimpleNamespace(is_admin=False)):
        connection = SimpleNamespace(
            user=user,
            send_result=Mock(),
            send_error=Mock(),
        )
        with pytest.raises(Unauthorized):
            websocket.websocket_download_diagnostics(
                SimpleNamespace(data={}),
                connection,
                msg,
            )
        connection.send_result.assert_not_called()
        connection.send_error.assert_not_called()


def test_download_diagnostics_returns_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Administrators receive the redacted filename and data payload."""
    export = {
        "filename": "ezaiot-diagnostics-20261228-123456.json",
        "data": {"integration_version": "0.1.0"},
    }
    seen: list[object] = []

    async def fake_export(hass: object) -> dict[str, object]:
        seen.append(hass)
        return export

    monkeypatch.setattr(
        websocket, "async_build_diagnostics_export", fake_export
    )
    hass = SimpleNamespace(data={})
    connection = _admin_connection()

    asyncio.run(
        websocket.websocket_download_diagnostics.__wrapped__.__wrapped__(
            hass,
            connection,
            {"id": 21, "type": "ezaiot/download_diagnostics"},
        )
    )

    assert seen == [hass]
    connection.send_result.assert_called_once_with(21, export)
    connection.send_error.assert_not_called()


def test_download_diagnostics_reports_build_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Build failures return a generic error without internal details."""

    async def broken_export(hass: object) -> dict[str, object]:
        raise RuntimeError("secret /config/.storage/private")

    monkeypatch.setattr(
        websocket, "async_build_diagnostics_export", broken_export
    )
    connection = _admin_connection()

    asyncio.run(
        websocket.websocket_download_diagnostics.__wrapped__.__wrapped__(
            SimpleNamespace(data={}),
            connection,
            {"id": 22, "type": "ezaiot/download_diagnostics"},
        )
    )

    connection.send_error.assert_called_once_with(
        22, "diagnostics_failed", "Unable to build diagnostics"
    )
    connection.send_result.assert_not_called()
    assert "secret" not in str(connection.send_error.call_args)
