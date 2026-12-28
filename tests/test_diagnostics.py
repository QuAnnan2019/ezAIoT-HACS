"""Tests for redacted support diagnostics."""

from __future__ import annotations

import asyncio
import json
import platform
import sys
from datetime import UTC, datetime, timedelta, timezone
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from homeassistant import const as ha_const

from custom_components.ezaiot import diagnostics
from custom_components.ezaiot.const import (
    DATA_QUIRK_SOURCE_STATUS,
    DATA_QUIRK_UPDATE_SERVICE,
    DOMAIN,
    INTEGRATION_VERSION,
)
from custom_components.ezaiot.managed_quirks import (
    DirectoryStatus,
    QuirkPackage,
    deploy_package,
)
from custom_components.ezaiot.quirk_source import QuirkSourceStatus
from custom_components.ezaiot.yaml_status import YamlStatus


class FakeHass:
    """Minimal hass stand-in with executor support."""

    def __init__(self, config_dir: Path) -> None:
        self.config = SimpleNamespace(config_dir=str(config_dir))
        self.data: dict[str, Any] = {}

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


def _device(
    device_id: str,
    name: str,
    manufacturer: str = "Rti-Tek",
    model: str = "STHZB",
    ieee: str | None = "AA:BB:CC:DD:EE:FF:00:11",
) -> SimpleNamespace:
    identifiers = {("zha", ieee)} if ieee is not None else set()
    return SimpleNamespace(
        id=device_id,
        name=name,
        manufacturer=manufacturer,
        model=model,
        identifiers=identifiers,
    )


def _entity(entity_id: str, device_id: str | None) -> SimpleNamespace:
    return SimpleNamespace(entity_id=entity_id, device_id=device_id)


def test_ieee_hash_normalizes_and_hides_raw_address() -> None:
    """Hashes stay stable across IEEE spellings and never expose the input."""
    digest = diagnostics.ieee_hash("AA:BB:CC:DD:EE:FF:00:11")
    assert digest is not None
    assert len(digest) == 12
    assert set(digest) <= set("0123456789abcdef")
    assert digest == diagnostics.ieee_hash("aabbccddeeff0011")
    assert digest == diagnostics.ieee_hash(" aa-bb-cc-dd-ee-ff-00-11 ")
    assert "aa:bb" not in digest
    assert "aabbccddeeff0011" not in digest

    for bad in (None, "", "not-an-ieee", 123, "AA:BB:CC:DD:EE:FF:00:11:22"):
        assert diagnostics.ieee_hash(bad) is None


def test_environment_versions_tolerate_missing_packages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Version lookups degrade to None instead of failing diagnostics."""
    real_version = metadata.version

    def fake_version(name: str) -> str:
        if name == "zigpy":
            return "2.4.3"
        return real_version(name)

    monkeypatch.setattr(diagnostics.metadata, "version", fake_version)
    assert diagnostics.environment_versions() == {
        "python": platform.python_version(),
        "zigpy": "2.4.3",
    }

    def missing(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(diagnostics.metadata, "version", missing)
    assert diagnostics.environment_versions() == {
        "python": platform.python_version(),
        "zigpy": None,
    }


def test_home_assistant_version_reads_runtime_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The HA version is read from the runtime, then package metadata."""
    assert diagnostics.home_assistant_version() == ha_const.__version__

    monkeypatch.setitem(sys.modules, "homeassistant.const", None)
    assert diagnostics.home_assistant_version() == metadata.version(
        "homeassistant"
    )

    def missing(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(diagnostics.metadata, "version", missing)
    assert diagnostics.home_assistant_version() is None


def test_summarize_endpoints_supports_zha_endpoint_shapes() -> None:
    """Endpoint summaries handle direct, zigpy and signature shapes."""
    direct = SimpleNamespace(
        in_clusters={"0x0000": object(), 6: object(), "bad": object()},
        out_clusters=[0x0019, -1, True, "0x0021"],
    )
    zigpy = SimpleNamespace(
        zigpy_endpoint=SimpleNamespace(
            in_clusters={1: object()},
            out_clusters={0x000A: object()},
        )
    )
    signature = SimpleNamespace(
        zigbee_signature=(
            3,
            {
                "in_clusters": ["0x0006", "0x0000", "nope"],
                "out_clusters": ["0x0019"],
            },
        )
    )
    id_only = SimpleNamespace(id=4, in_clusters={0x0402: object()})

    summaries = diagnostics.summarize_endpoints(
        {
            0: SimpleNamespace(in_clusters={6: object()}),
            3: signature,
            1: direct,
            2: zigpy,
            "not-an-endpoint": id_only,
            "bad": SimpleNamespace(in_clusters={6: object()}),
            5: SimpleNamespace(in_clusters="bad", out_clusters=None),
        }
    )

    assert summaries == [
        {"id": 1, "in_clusters": [0, 6], "out_clusters": [25, 33]},
        {"id": 2, "in_clusters": [1], "out_clusters": [10]},
        {"id": 3, "in_clusters": [0, 6], "out_clusters": [25]},
        {"id": 4, "in_clusters": [1026], "out_clusters": []},
        {"id": 5, "in_clusters": [], "out_clusters": []},
    ]
    assert diagnostics.summarize_endpoints(None) == []
    assert diagnostics.summarize_endpoints([1, 2]) == []


def test_build_device_summaries_redacts_and_counts_entities() -> None:
    """Only ezAIoT devices are summarized and no raw identifiers leak."""
    devices = [
        _device("dev-2", "Living room valve"),
        _device("dev-1", "Other vendor", manufacturer="OtherCorp"),
        _device("dev-3", "No voltage valve", model="STHZQ", ieee=None),
    ]
    entities = [
        _entity("sensor.living_room_temperature", "dev-2"),
        _entity("binary_sensor.valve", "dev-2"),
        _entity("switch.other", "dev-1"),
        _entity("sensor.orphan", None),
    ]
    seen: list[str] = []

    def endpoints_for_device(device: SimpleNamespace) -> list[dict[str, object]]:
        seen.append(device.id)
        if device.id == "dev-2":
            return [
                {"id": 1, "in_clusters": [0, 6], "out_clusters": [25]}
            ]
        raise diagnostics.ZhaEndpointsUnavailable()

    summaries, issues = diagnostics.build_device_summaries(
        devices, entities, endpoints_for_device
    )

    assert seen == ["dev-2", "dev-3"]
    assert issues == {"zha_endpoints_unavailable"}
    assert summaries == [
        {
            "ieee_hash": diagnostics.ieee_hash("AA:BB:CC:DD:EE:FF:00:11"),
            "manufacturer": "Rti-Tek",
            "model": "STHZB",
            "entity_count": 2,
            "endpoints": [
                {"id": 1, "in_clusters": [0, 6], "out_clusters": [25]}
            ],
        },
        {
            "ieee_hash": None,
            "manufacturer": "Rti-Tek",
            "model": "STHZQ",
            "entity_count": 0,
            "endpoints": [],
        },
    ]

    serialized = json.dumps(summaries)
    for secret in (
        "Living room valve",
        "Other vendor",
        "dev-1",
        "dev-2",
        "dev-3",
        "sensor.living_room_temperature",
        "binary_sensor.valve",
        "AA:BB:CC:DD:EE:FF:00:11",
        "aa:bb:cc:dd:ee:ff:00:11",
        "aabbccddeeff0011",
        "device_id",
        "entity_id",
    ):
        assert secret not in serialized


def test_build_device_summaries_handles_missing_adapter_and_errors() -> None:
    """A missing endpoint adapter or unexpected failure never breaks export."""
    devices = [_device("dev-1", "Valve")]
    summaries, issues = diagnostics.build_device_summaries(devices, [])
    assert issues == set()
    assert summaries == [
        {
            "ieee_hash": diagnostics.ieee_hash("AA:BB:CC:DD:EE:FF:00:11"),
            "manufacturer": "Rti-Tek",
            "model": "STHZB",
            "entity_count": 0,
            "endpoints": [],
        }
    ]

    def broken(device: SimpleNamespace) -> list[dict[str, object]]:
        raise RuntimeError("internal zha detail")

    summaries, issues = diagnostics.build_device_summaries(
        devices, [], broken
    )
    assert issues == {"zha_endpoints_unavailable"}
    assert len(summaries) == 1
    assert "internal zha detail" not in json.dumps(summaries)


def test_derive_issues_is_sorted_and_complete() -> None:
    """Issue codes reflect YAML, directory, source and restart state."""
    assert diagnostics.derive_issues(
        yaml_status=YamlStatus.CONFIGURED,
        directory=DirectoryStatus.READY,
        source_status=QuirkSourceStatus.OK,
        installed_version="1.2.0",
        restart_required=False,
    ) == []

    issues = diagnostics.derive_issues(
        yaml_status=YamlStatus.UNREADABLE,
        directory=DirectoryStatus.INVALID,
        source_status=QuirkSourceStatus.ERROR,
        installed_version=None,
        restart_required=True,
        extra_issues={"zha_endpoints_unavailable", "restart_required"},
    )
    assert issues == [
        "managed_directory_invalid",
        "quirk_not_installed",
        "quirk_source_error",
        "restart_required",
        "yaml_unreadable",
        "zha_endpoints_unavailable",
    ]
    assert diagnostics.derive_issues(
        yaml_status=YamlStatus.MISSING,
        directory=DirectoryStatus.MISSING,
        source_status=QuirkSourceStatus.NOT_CONFIGURED,
        installed_version="1.2.0",
        restart_required=False,
    ) == [
        "managed_directory_missing",
        "quirk_source_not_configured",
        "yaml_missing",
    ]


def test_current_restart_required_reads_update_service() -> None:
    """Missing or malformed update service data means no pending restart."""
    assert diagnostics._current_restart_required(SimpleNamespace(data={})) is False
    assert diagnostics._current_restart_required(
        SimpleNamespace(data={DOMAIN: {}})
    ) is False
    assert diagnostics._current_restart_required(
        SimpleNamespace(
            data={
                DOMAIN: {
                    DATA_QUIRK_UPDATE_SERVICE: SimpleNamespace(
                        restart_required="yes"
                    )
                }
            }
        )
    ) is False
    assert diagnostics._current_restart_required(
        SimpleNamespace(
            data={
                DOMAIN: {
                    DATA_QUIRK_UPDATE_SERVICE: SimpleNamespace(
                        restart_required=True
                    )
                }
            }
        )
    ) is True


def _seed_installed_package(config_dir: Path) -> None:
    deploy_package(
        config_dir,
        QuirkPackage(
            version="1.2.0",
            files={"rti_tek_sthzb.py": "QUIRK = 1\n"},
        ),
    )


def _fake_now() -> datetime:
    return datetime(2026, 12, 28, 12, 34, 56, tzinfo=UTC)


def test_async_build_diagnostics_redacts_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The complete report carries versions, quirks and redacted devices."""
    _seed_installed_package(tmp_path)
    hass = FakeHass(tmp_path)
    hass.data[DOMAIN] = {
        DATA_QUIRK_SOURCE_STATUS: QuirkSourceStatus.OK,
        DATA_QUIRK_UPDATE_SERVICE: SimpleNamespace(restart_required=True),
    }

    async def fake_yaml(hass_arg: object, expected: Path) -> YamlStatus:
        assert expected.name == "ezaiot"
        return YamlStatus.CONFIGURED

    monkeypatch.setattr(diagnostics, "async_get_yaml_status", fake_yaml)
    monkeypatch.setattr(
        diagnostics,
        "_collect_registries",
        lambda hass_arg: (
            [
                _device("secret-device-id", "Living room valve"),
                _device(
                    "other-device-id",
                    "Unrelated",
                    manufacturer="OtherCorp",
                ),
            ],
            [
                _entity("sensor.living_room_temperature", "secret-device-id"),
                _entity("binary_sensor.valve", "secret-device-id"),
            ],
        ),
    )
    monkeypatch.setattr(
        diagnostics,
        "_zha_endpoints_for_device",
        lambda hass_arg, device_id: [
            {"id": 1, "in_clusters": [0, 6], "out_clusters": [25]}
        ],
    )
    monkeypatch.setattr(
        diagnostics,
        "environment_versions",
        lambda: {"python": "3.14.6", "zigpy": "2.4.3"},
    )
    monkeypatch.setattr(
        diagnostics, "home_assistant_version", lambda: "2026.11.2"
    )

    doc = asyncio.run(
        diagnostics.async_build_diagnostics(hass, now=_fake_now())
    )

    assert doc == {
        "generated_at": "2026-12-28T12:34:56Z",
        "integration_version": INTEGRATION_VERSION,
        "home_assistant_version": "2026.11.2",
        "environment": {"python": "3.14.6", "zigpy": "2.4.3"},
        "quirks": {
            "directory_status": "ready",
            "yaml_status": "configured",
            "installed_version": "1.2.0",
            "source_status": "ok",
            "restart_required": True,
            "managed_quirk_files": ["rti_tek_sthzb.py"],
        },
        "devices": [
            {
                "ieee_hash": diagnostics.ieee_hash(
                    "AA:BB:CC:DD:EE:FF:00:11"
                ),
                "manufacturer": "Rti-Tek",
                "model": "STHZB",
                "entity_count": 2,
                "endpoints": [
                    {
                        "id": 1,
                        "in_clusters": [0, 6],
                        "out_clusters": [25],
                    }
                ],
            }
        ],
        "issues": ["restart_required"],
    }

    serialized = json.dumps(doc)
    for secret in (
        "Living room valve",
        "Unrelated",
        "OtherCorp",
        "secret-device-id",
        "other-device-id",
        "sensor.living_room_temperature",
        "binary_sensor.valve",
        "AA:BB:CC:DD:EE:FF:00:11",
        "aa:bb:cc:dd:ee:ff:00:11",
        "aabbccddeeff0011",
        str(tmp_path),
        str(tmp_path).replace("\\", "/"),
        "device_id",
        "entity_id",
    ):
        assert secret not in serialized


def test_async_build_diagnostics_degrades_on_missing_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Missing installation and ZHA endpoints become issue codes."""
    hass = FakeHass(tmp_path)

    async def fake_yaml(hass_arg: object, expected: Path) -> YamlStatus:
        return YamlStatus.MISSING

    monkeypatch.setattr(diagnostics, "async_get_yaml_status", fake_yaml)
    monkeypatch.setattr(
        diagnostics,
        "_collect_registries",
        lambda hass_arg: (
            [_device("secret-device-id", "Living room valve")],
            [],
        ),
    )

    def unavailable(
        hass_arg: object, device_id: str
    ) -> list[dict[str, object]]:
        raise diagnostics.ZhaEndpointsUnavailable()

    monkeypatch.setattr(
        diagnostics, "_zha_endpoints_for_device", unavailable
    )
    monkeypatch.setattr(
        diagnostics,
        "environment_versions",
        lambda: {"python": "3.14.6", "zigpy": None},
    )
    monkeypatch.setattr(
        diagnostics, "home_assistant_version", lambda: "2026.11.2"
    )

    doc = asyncio.run(
        diagnostics.async_build_diagnostics(hass, now=_fake_now())
    )

    assert doc["quirks"] == {
        "directory_status": "missing",
        "yaml_status": "missing",
        "installed_version": None,
        "source_status": "not_configured",
        "restart_required": False,
        "managed_quirk_files": [],
    }
    assert doc["devices"] == [
        {
            "ieee_hash": diagnostics.ieee_hash(
                "AA:BB:CC:DD:EE:FF:00:11"
            ),
            "manufacturer": "Rti-Tek",
            "model": "STHZB",
            "entity_count": 0,
            "endpoints": [],
        }
    ]
    assert doc["issues"] == [
        "managed_directory_missing",
        "quirk_not_installed",
        "quirk_source_not_configured",
        "yaml_missing",
        "zha_endpoints_unavailable",
    ]


def test_diagnostics_filename_is_timestamped_utc() -> None:
    """File names contain a UTC timestamp without local paths."""
    assert diagnostics.diagnostics_filename(_fake_now()) == (
        "ezaiot-diagnostics-20261228-123456.json"
    )
    shifted = datetime(
        2026, 12, 28, 20, 34, 56, tzinfo=timezone(timedelta(hours=8))
    )
    assert diagnostics.diagnostics_filename(shifted) == (
        "ezaiot-diagnostics-20261228-123456.json"
    )
    naive = datetime(2026, 12, 28, 12, 34, 56)
    assert diagnostics.diagnostics_filename(naive) == (
        "ezaiot-diagnostics-20261228-123456.json"
    )


def test_export_and_native_entry_share_redacted_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The panel export and native diagnostics return the same data."""
    seen: list[datetime | None] = []
    document: dict[str, object] = {
        "integration_version": INTEGRATION_VERSION,
        "devices": [],
    }

    async def fake_build(
        hass: object, now: datetime | None = None
    ) -> dict[str, Any]:
        if now is not None:
            assert now.tzinfo is UTC
        seen.append(now)
        return document

    monkeypatch.setattr(diagnostics, "async_build_diagnostics", fake_build)
    hass = FakeHass(tmp_path)

    export = asyncio.run(
        diagnostics.async_build_diagnostics_export(hass, now=_fake_now())
    )
    assert export == {
        "filename": "ezaiot-diagnostics-20261228-123456.json",
        "data": document,
    }
    assert seen == [_fake_now()]

    native = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(hass, object())
    )
    assert native is document
    assert seen == [_fake_now(), None]


def test_export_defaults_to_current_utc_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a fixed clock the export still returns a timestamped name."""
    _seed_installed_package(tmp_path)
    hass = FakeHass(tmp_path)

    async def fake_yaml(hass_arg: object, expected: Path) -> YamlStatus:
        return YamlStatus.CONFIGURED

    monkeypatch.setattr(diagnostics, "async_get_yaml_status", fake_yaml)
    monkeypatch.setattr(
        diagnostics, "_collect_registries", lambda hass_arg: ([], [])
    )
    export = asyncio.run(diagnostics.async_build_diagnostics_export(hass))

    filename = export["filename"]
    assert isinstance(filename, str)
    assert filename.startswith("ezaiot-diagnostics-")
    assert filename.endswith(".json")
    data = export["data"]
    assert isinstance(data, dict)
    assert data["generated_at"].endswith("Z")
