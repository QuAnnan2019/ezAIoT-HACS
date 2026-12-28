"""Tests for the native ezAIoT Quirk update platform."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant.components.update import UpdateEntityFeature
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import system_state

from custom_components.ezaiot import update as update_platform
from custom_components.ezaiot.const import (
    DATA_QUIRK_UPDATE_SERVICE,
    DOMAIN,
)
from custom_components.ezaiot.quirk_update import QuirkUpdateError
from custom_components.ezaiot.update import EzaiotQuirksUpdateEntity


class FakeService:
    """Mutable service double mirroring QuirkUpdateService's public surface."""

    def __init__(self) -> None:
        self.installed_version: str | None = "1.2.0"
        self.latest_version: str | None = "1.3.0"
        self.release_summary: str | None = "Fixes a device issue."
        self.in_progress = False
        self.restart_required = False
        self.listeners: list[Any] = []
        self.install_calls: list[str | None] = []
        self.install_error: Exception | None = None
        self.mark_restart_on_install = False
        self.installed_after_install: str | None = None

    def add_listener(self, listener: Any) -> Any:
        self.listeners.append(listener)

        def remove() -> None:
            if listener in self.listeners:
                self.listeners.remove(listener)

        return remove

    def notify(self) -> None:
        for listener in list(self.listeners):
            listener()

    async def async_install(self, version: str | None = None) -> str:
        self.install_calls.append(version)
        if self.install_error is not None:
            raise self.install_error
        if self.installed_after_install is not None:
            self.installed_version = self.installed_after_install
            self.latest_version = self.installed_after_install
            self.release_summary = None
        if self.mark_restart_on_install:
            self.restart_required = True
        return self.installed_version or ""


def _entity(
    service: FakeService, entry_id: str = "entry-1"
) -> EzaiotQuirksUpdateEntity:
    entry = SimpleNamespace(entry_id=entry_id)
    return EzaiotQuirksUpdateEntity(entry, service)  # type: ignore[arg-type]


def test_update_entity_maps_service_state_and_native_state() -> None:
    """Entity metadata and properties reflect the update service."""
    service = FakeService()
    entity = _entity(service)

    assert entity.unique_id == "entry-1_quirk_release"
    assert entity.name == "ezAIoT Quirks"
    assert entity.title == "ezAIoT Quirks"
    assert entity.auto_update is False
    assert entity.supported_features == (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS
    )
    assert entity.available is True
    assert entity.installed_version == "1.2.0"
    assert entity.latest_version == "1.3.0"
    assert entity.release_summary == "Fixes a device issue."
    assert entity.in_progress is False
    assert entity.restart_required is False
    assert entity.extra_state_attributes == {"restart_required": False}
    assert entity.state == STATE_ON

    service.latest_version = "1.2.0"
    service.release_summary = None
    assert entity.state == STATE_OFF
    assert entity.release_summary is None

    service.in_progress = True
    service.restart_required = True
    assert entity.in_progress is True
    assert entity.restart_required is True
    assert entity.extra_state_attributes == {"restart_required": True}

    service.installed_version = None
    service.latest_version = "1.3.0"
    assert entity.available is True
    assert entity.state is None

    service.latest_version = None
    assert entity.available is False
    assert entity.state is None


def test_update_entity_install_delegates_to_service() -> None:
    """Native install requests call the service and map failures."""
    service = FakeService()
    entity = _entity(service)

    async def scenario() -> None:
        await entity.async_install("1.3.0", False)
        await entity.async_install(None, True, extra="ignored")

        service.install_error = QuirkUpdateError("no_update_available")
        with pytest.raises(HomeAssistantError) as exc_info:
            await entity.async_install("1.3.0", False)

        assert isinstance(exc_info.value.__cause__, QuirkUpdateError)

    asyncio.run(scenario())
    assert service.install_calls == ["1.3.0", None, "1.3.0"]


def test_update_entity_listens_for_changes_while_added(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """State writes follow service notifications until entity removal."""
    service = FakeService()
    entity = _entity(service)
    writes: list[bool] = []

    def record_write(self: EzaiotQuirksUpdateEntity) -> None:
        writes.append(True)

    monkeypatch.setattr(
        EzaiotQuirksUpdateEntity, "async_write_ha_state", record_write
    )

    async def scenario() -> None:
        await entity.async_added_to_hass()
        assert len(service.listeners) == 1

        service.notify()
        assert writes == [True]

        await entity.async_will_remove_from_hass()
        assert service.listeners == []
        service.notify()
        assert writes == [True]

        await entity.async_will_remove_from_hass()
        assert service.listeners == []

    asyncio.run(scenario())


def test_update_platform_setup_adds_single_entity() -> None:
    """Platform setup reads the service from hass data and adds one entity."""
    service = FakeService()
    hass = SimpleNamespace(data={DOMAIN: {DATA_QUIRK_UPDATE_SERVICE: service}})
    entry = SimpleNamespace(entry_id="entry-1")
    added: list[Any] = []

    asyncio.run(
        update_platform.async_setup_entry(
            hass, entry, lambda entities: added.extend(entities)
        )
    )

    assert len(added) == 1
    entity = added[0]
    assert isinstance(entity, EzaiotQuirksUpdateEntity)
    assert entity.unique_id == "entry-1_quirk_release"
    assert entity.installed_version == "1.2.0"


def test_native_install_flow_flags_home_assistant_restart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The native update flow requests a restart when the Quirk needs one."""
    recorded: list[tuple[object, str]] = []

    def fake_set_restart_required(hass: object, domain: str) -> None:
        recorded.append((hass, domain))

    monkeypatch.setattr(
        system_state,
        "async_set_home_assistant_restart_required",
        fake_set_restart_required,
    )
    hass = SimpleNamespace(data={})

    def attach(entity: EzaiotQuirksUpdateEntity) -> None:
        entity.hass = hass  # type: ignore[assignment]
        entity.platform = SimpleNamespace(platform_name="ezaiot")  # type: ignore[assignment]
        entity.async_write_ha_state = lambda: None  # type: ignore[method-assign]

    async def scenario() -> None:
        service = FakeService()
        service.mark_restart_on_install = True
        service.installed_after_install = "1.3.0"
        entity = _entity(service)
        attach(entity)

        await entity.async_install_with_progress("1.3.0", False)

        assert service.install_calls == ["1.3.0"]
        assert entity.restart_required is True
        assert entity.in_progress is False
        assert recorded == [(hass, "ezaiot")]

        no_restart_service = FakeService()
        no_restart_service.installed_after_install = "1.3.0"
        no_restart_entity = _entity(no_restart_service)
        attach(no_restart_entity)

        await no_restart_entity.async_install_with_progress("1.3.0", False)

        assert recorded == [(hass, "ezaiot")]

    asyncio.run(scenario())
