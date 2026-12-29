"""Tests for the live panel status aggregator."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.ezaiot import managed_quirks as mq
from custom_components.ezaiot import panel_status
from custom_components.ezaiot.const import (
    DATA_QUIRK_SOURCE_STATUS,
    DATA_RESTART_STATE,
    DOMAIN,
)
from custom_components.ezaiot.device_status import PanelDevice
from custom_components.ezaiot.quirk_lifecycle import (
    async_initialize_managed_quirks,
)
from custom_components.ezaiot.quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
)
from custom_components.ezaiot.restart_manager import RestartState
from custom_components.ezaiot.yaml_status import YamlStatus


class FakeHass:
    """Minimal hass stand-in with executor support."""

    def __init__(self, config_dir: Path) -> None:
        self.config = SimpleNamespace(config_dir=str(config_dir))
        self.data: dict[str, Any] = {}

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


def _device(status: str = "pending") -> PanelDevice:
    return PanelDevice(
        device_id="dev-1",
        name="Living room valve",
        manufacturer="Rti-Tek",
        model="STHZB",
        entity_count=2,
        status=status,
    )


def test_current_source_status_normalizes_values(tmp_path: Path) -> None:
    """Stored source statuses are normalized defensively."""
    hass = FakeHass(tmp_path)
    assert (
        panel_status.current_quirk_source_status(hass)
        is QuirkSourceStatus.NOT_CONFIGURED
    )

    hass.data[DOMAIN] = {
        DATA_QUIRK_SOURCE_STATUS: QuirkSourceStatus.OK,
    }
    assert (
        panel_status.current_quirk_source_status(hass)
        is QuirkSourceStatus.OK
    )

    hass.data[DOMAIN] = {DATA_QUIRK_SOURCE_STATUS: "error"}
    assert (
        panel_status.current_quirk_source_status(hass)
        is QuirkSourceStatus.ERROR
    )

    hass.data[DOMAIN] = {DATA_QUIRK_SOURCE_STATUS: "bogus"}
    assert (
        panel_status.current_quirk_source_status(hass)
        is QuirkSourceStatus.ERROR
    )


def test_build_status_payload_uses_live_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The aggregator combines registry, YAML and managed package state."""
    hass = FakeHass(tmp_path)

    async def loader(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(
            status=QuirkSourceStatus.OK,
            package=mq.QuirkPackage(
                version="1.2.0",
                files={"rti_tek_sthzb.py": "QUIRK = 1\n"},
            ),
        )

    asyncio.run(
        async_initialize_managed_quirks(hass, loader)  # type: ignore[arg-type]
    )

    seen_versions: list[str | None] = []

    async def fake_yaml(hass_arg: object, expected: Path) -> YamlStatus:
        assert expected == mq.managed_directory_path(tmp_path)
        return YamlStatus.CONFIGURED

    def fake_devices(hass_arg: object, version: str | None) -> tuple[PanelDevice, ...]:
        seen_versions.append(version)
        return (_device(),)

    monkeypatch.setattr(panel_status, "async_get_yaml_status", fake_yaml)
    monkeypatch.setattr(panel_status, "collect_ezaiot_devices", fake_devices)

    payload = asyncio.run(panel_status.async_build_status_payload(hass))

    assert payload["state"] == "step3"
    assert payload["error"] is None
    assert payload["quirks"] == {
        "directory": "ready",
        "installed_version": "1.2.0",
        "source_status": "ok",
    }
    assert payload["yaml"]["status"] == "configured"
    assert payload["devices"][0]["device_id"] == "dev-1"
    assert payload["restart"] == {
        "requested": False,
        "requested_at": None,
        "last_restart_at": None,
    }
    assert seen_versions == ["1.2.0"]

    hass.data[DOMAIN][DATA_RESTART_STATE] = RestartState(
        requested_at="2026-12-28T04:00:00+00:00"
    )
    payload = asyncio.run(panel_status.async_build_status_payload(hass))
    assert payload["restart"]["requested"] is True
    assert payload["restart"]["requested_at"] == "2026-12-28T04:00:00+00:00"


def test_build_status_payload_scenario_a_without_devices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No devices produces scenario A while directory creation still ran."""
    hass = FakeHass(tmp_path)

    async def unconfigured(loader_hass: object) -> QuirkSourceResult:
        return QuirkSourceResult(status=QuirkSourceStatus.NOT_CONFIGURED)

    asyncio.run(async_initialize_managed_quirks(hass, unconfigured))

    async def fake_yaml(hass_arg: object, expected: Path) -> YamlStatus:
        return YamlStatus.MISSING

    monkeypatch.setattr(panel_status, "async_get_yaml_status", fake_yaml)
    monkeypatch.setattr(
        panel_status,
        "collect_ezaiot_devices",
        lambda hass_arg, version: (),
    )

    payload = asyncio.run(panel_status.async_build_status_payload(hass))
    assert payload["state"] == "scenario_a"
    assert payload["error"] is None
    assert payload["devices"] == []
    assert payload["quirks"]["directory"] == "ready"
    assert payload["quirks"]["installed_version"] is None
    assert payload["quirks"]["source_status"] == "not_configured"
