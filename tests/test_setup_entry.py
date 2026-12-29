"""Tests for config-entry setup and unload wiring."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import custom_components.ezaiot as ezaiot
from custom_components.ezaiot import (
    panel,
    quirk_lifecycle,
    quirk_update,
    restart_manager,
    websocket,
)
from custom_components.ezaiot.const import (
    DATA_ENTRIES,
    DATA_QUIRK_SOURCE_STATUS,
    DATA_QUIRK_UPDATE_SERVICE,
    DATA_RESTART_MANAGER,
    DATA_RESTART_STATE,
    DOMAIN,
    PLATFORMS,
)
from custom_components.ezaiot.quirk_source import QuirkSourceStatus
from custom_components.ezaiot.restart_manager import RestartState

TOKEN_A = "a" * 64
TOKEN_B = "b" * 64
REQUESTED_AT = "2026-12-28T04:00:00+00:00"
PREVIOUS_RESTART_AT = "2026-12-20T01:02:03+00:00"


class FakeConfigEntries:
    """Config-entry manager double recording platform lifecycle calls."""

    def __init__(self, calls: list[str], *, unload_result: bool = True) -> None:
        self.calls = calls
        self.unload_result = unload_result
        self.forwarded: list[tuple[str, tuple[str, ...]]] = []
        self.unloaded: list[tuple[str, tuple[str, ...]]] = []

    async def async_forward_entry_setups(
        self, entry: Any, platforms: list[str]
    ) -> None:
        self.calls.append("forward")
        self.forwarded.append((entry.entry_id, tuple(platforms)))

    async def async_unload_platforms(
        self, entry: Any, platforms: list[str]
    ) -> bool:
        self.calls.append("unload_platforms")
        self.unloaded.append((entry.entry_id, tuple(platforms)))
        return self.unload_result


class MemoryStore:
    """Persisted storage shared across resetups and simulated processes."""

    def __init__(self, data: dict[str, object]) -> None:
        self.data: object = data
        self.saved: list[object] = []

    async def async_load(self) -> object:
        return self.data

    async def async_save(self, data: object) -> None:
        self.saved.append(data)
        self.data = data


class SetupHass:
    """Minimal Home Assistant double for real setup service wiring."""

    def __init__(self, config_dir: Any, entries: FakeConfigEntries) -> None:
        self.data: dict[str, Any] = {}
        self.config = SimpleNamespace(config_dir=str(config_dir))
        self.config_entries = entries

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


def _patch_integration(
    monkeypatch: pytest.MonkeyPatch, calls: list[str]
) -> tuple[type, type]:
    class FakeRestartManager:
        def __init__(self, hass: object) -> None:
            self.hass = hass

        async def async_initialize(self) -> RestartState:
            calls.append("restart")
            return RestartState()

    class FakeUpdateService:
        def __init__(self, hass: object) -> None:
            calls.append("update_service")
            self.hass = hass

        async def async_initialize(self) -> None:
            calls.append("update_service_init")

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

    def fake_start_tracking(
        hass: object, entry: object, service: object
    ) -> None:
        calls.append("tracking")

    def fake_stop_tracking(hass: object) -> None:
        calls.append("stop_tracking")

    monkeypatch.setattr(restart_manager, "RestartManager", FakeRestartManager)
    monkeypatch.setattr(
        quirk_lifecycle,
        "async_initialize_managed_quirks",
        fake_initialize,
    )
    monkeypatch.setattr(
        quirk_update, "QuirkUpdateService", FakeUpdateService
    )
    monkeypatch.setattr(
        quirk_update, "async_start_update_tracking", fake_start_tracking
    )
    monkeypatch.setattr(
        quirk_update, "async_stop_update_tracking", fake_stop_tracking
    )
    monkeypatch.setattr(panel, "async_register_panel", fake_register_panel)
    monkeypatch.setattr(
        websocket,
        "async_register_websocket_commands",
        fake_register_websocket,
    )
    monkeypatch.setattr(panel, "async_remove_panel", fake_remove_panel)
    return FakeRestartManager, FakeUpdateService


def test_setup_entry_initializes_services_then_registers_panel_and_ws(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Setup orders services, platform forwarding, tracking and panel UI."""
    calls: list[str] = []
    fake_restart, fake_update = _patch_integration(monkeypatch, calls)
    config_entries = FakeConfigEntries(calls)
    hass = SimpleNamespace(data={}, config_entries=config_entries)
    entry = SimpleNamespace(entry_id="entry-1")

    assert asyncio.run(ezaiot.async_setup_entry(hass, entry)) is True
    assert calls == [
        "restart",
        "quirks",
        "update_service",
        "update_service_init",
        "forward",
        "tracking",
        "panel",
        "websocket",
    ]
    assert hass.data[DOMAIN][DATA_ENTRIES] == {"entry-1"}
    assert isinstance(
        hass.data[DOMAIN][DATA_RESTART_MANAGER], fake_restart
    )
    assert (
        hass.data[DOMAIN][DATA_QUIRK_SOURCE_STATUS]
        is QuirkSourceStatus.OK
    )
    assert isinstance(
        hass.data[DOMAIN][DATA_QUIRK_UPDATE_SERVICE], fake_update
    )
    assert config_entries.forwarded == [("entry-1", tuple(PLATFORMS))]

    assert asyncio.run(ezaiot.async_unload_entry(hass, entry)) is True
    assert calls[-3:] == ["unload_platforms", "stop_tracking", "remove_panel"]
    assert config_entries.unloaded == [("entry-1", tuple(PLATFORMS))]
    assert DOMAIN not in hass.data
    assert asyncio.run(ezaiot.async_unload_entry(hass, entry)) is True
    assert len(config_entries.unloaded) == 1


def test_unload_failure_keeps_domain_state_and_panel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed platform unload leaves the integration registered."""
    calls: list[str] = []
    _patch_integration(monkeypatch, calls)
    config_entries = FakeConfigEntries(calls, unload_result=False)
    hass = SimpleNamespace(data={}, config_entries=config_entries)
    entry = SimpleNamespace(entry_id="entry-1")
    domain_data = {DATA_ENTRIES: {"entry-1"}, "marker": object()}
    hass.data[DOMAIN] = domain_data

    assert asyncio.run(ezaiot.async_unload_entry(hass, entry)) is False

    assert calls == ["unload_platforms"]
    assert hass.data[DOMAIN] is domain_data
    assert domain_data[DATA_ENTRIES] == {"entry-1"}
    assert len(config_entries.unloaded) == 1


def test_resetup_keeps_restart_markers_until_new_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Integration resetup retains markers; only a new process clears them."""
    restart_store = MemoryStore(
        {
            "requested_at": REQUESTED_AT,
            "last_restart_at": PREVIOUS_RESTART_AT,
            "process_token": TOKEN_A,
        }
    )
    update_store = MemoryStore(
        {
            "restart_required": True,
            "pending_version": "1.2.0",
            "process_token": TOKEN_A,
        }
    )
    stores = {
        "ezaiot.restart_state": restart_store,
        "ezaiot.quirk_update_state": update_store,
    }

    def provide_store(
        hass: object,
        version: int,
        key: str,
        *,
        private: bool,
        atomic_writes: bool,
    ) -> MemoryStore:
        assert version == 1
        assert private is True
        assert atomic_writes is True
        return stores[key]

    async def no_op(*args: Any, **kwargs: Any) -> None:
        return None

    def no_op_sync(*args: Any, **kwargs: Any) -> None:
        return None

    token = [TOKEN_A]
    monkeypatch.setattr(restart_manager, "Store", provide_store)
    monkeypatch.setattr(quirk_update, "Store", provide_store)
    monkeypatch.setattr(
        restart_manager, "current_process_token", lambda: token[0]
    )
    monkeypatch.setattr(
        quirk_update, "current_process_token", lambda: token[0]
    )
    monkeypatch.setattr(
        quirk_lifecycle, "async_initialize_managed_quirks", no_op
    )
    monkeypatch.setattr(panel, "async_register_panel", no_op)
    monkeypatch.setattr(panel, "async_remove_panel", no_op_sync)
    monkeypatch.setattr(
        websocket, "async_register_websocket_commands", no_op_sync
    )
    monkeypatch.setattr(
        quirk_update, "async_start_update_tracking", no_op_sync
    )
    monkeypatch.setattr(
        quirk_update, "async_stop_update_tracking", no_op_sync
    )

    entry = SimpleNamespace(entry_id="entry-1")
    for _ in range(2):
        hass = SetupHass(tmp_path, FakeConfigEntries([]))
        assert asyncio.run(ezaiot.async_setup_entry(hass, entry)) is True
        assert (
            hass.data[DOMAIN][DATA_RESTART_STATE].requested_at
            == REQUESTED_AT
        )
        assert (
            hass.data[DOMAIN][DATA_QUIRK_UPDATE_SERVICE].restart_required
            is True
        )
        assert asyncio.run(ezaiot.async_unload_entry(hass, entry)) is True

    assert restart_store.saved == []
    assert update_store.saved == []

    token[0] = TOKEN_B
    restarted_hass = SetupHass(tmp_path, FakeConfigEntries([]))
    assert (
        asyncio.run(ezaiot.async_setup_entry(restarted_hass, entry)) is True
    )
    assert restarted_hass.data[DOMAIN][DATA_RESTART_STATE] == RestartState(
        requested_at=None,
        last_restart_at=REQUESTED_AT,
    )
    assert (
        restarted_hass.data[DOMAIN][
            DATA_QUIRK_UPDATE_SERVICE
        ].restart_required
        is False
    )
    assert restart_store.saved == [
        {"requested_at": None, "last_restart_at": REQUESTED_AT}
    ]
    assert update_store.saved == [
        {"restart_required": False, "pending_version": None}
    ]
