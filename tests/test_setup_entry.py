"""Tests for config-entry setup and unload wiring."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import custom_components.ezaiot as ezaiot
from custom_components.ezaiot import (
    panel,
    quirk_lifecycle,
    restart_manager,
    websocket,
)
from custom_components.ezaiot.const import (
    DATA_ENTRIES,
    DATA_QUIRK_SOURCE_STATUS,
    DATA_RESTART_MANAGER,
    DOMAIN,
)
from custom_components.ezaiot.quirk_source import QuirkSourceStatus
from custom_components.ezaiot.restart_manager import RestartState


def test_setup_entry_initializes_quirks_then_registers_panel_and_ws(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Setup ensures managed quirks, then registers panel and WebSocket."""
    calls: list[str] = []

    class FakeRestartManager:
        def __init__(self, hass: object) -> None:
            self.hass = hass

        async def async_initialize(self) -> RestartState:
            calls.append("restart")
            return RestartState()

    monkeypatch.setattr(restart_manager, "RestartManager", FakeRestartManager)

    async def fake_initialize(hass: object) -> QuirkSourceStatus:
        calls.append("quirks")
        hass.data.setdefault(DOMAIN, {})[DATA_QUIRK_SOURCE_STATUS] = (
            QuirkSourceStatus.OK
        )
        return QuirkSourceStatus.OK

    async def fake_register_panel(hass: object) -> None:
        calls.append("panel")

    def fake_register_websocket(hass: object) -> None:
        calls.append("websocket")

    def fake_remove_panel(hass: object) -> None:
        calls.append("remove_panel")

    monkeypatch.setattr(
        quirk_lifecycle,
        "async_initialize_managed_quirks",
        fake_initialize,
    )
    monkeypatch.setattr(panel, "async_register_panel", fake_register_panel)
    monkeypatch.setattr(
        websocket,
        "async_register_websocket_commands",
        fake_register_websocket,
    )
    monkeypatch.setattr(panel, "async_remove_panel", fake_remove_panel)
    hass = SimpleNamespace(data={})
    entry = SimpleNamespace(entry_id="entry-1")

    assert asyncio.run(ezaiot.async_setup_entry(hass, entry)) is True
    assert calls == ["restart", "quirks", "panel", "websocket"]
    assert hass.data[DOMAIN][DATA_ENTRIES] == {"entry-1"}
    assert isinstance(hass.data[DOMAIN][DATA_RESTART_MANAGER], FakeRestartManager)
    assert (
        hass.data[DOMAIN][DATA_QUIRK_SOURCE_STATUS]
        is QuirkSourceStatus.OK
    )

    assert asyncio.run(ezaiot.async_unload_entry(hass, entry)) is True
    assert calls[-1] == "remove_panel"
    assert DOMAIN not in hass.data
    assert asyncio.run(ezaiot.async_unload_entry(hass, entry)) is True
