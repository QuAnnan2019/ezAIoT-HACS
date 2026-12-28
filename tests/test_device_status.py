"""Tests for ezAIoT device summaries and Quirk self-report joining."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.ezaiot.device_status import (
    PanelDevice,
    build_panel_devices,
    extract_zha_ieee,
    normalize_ieee,
)

IEEE_A = "00:11:22:33:44:55:66:77"
IEEE_Z = "aa:bb:cc:dd:ee:ff:00:11"


def _device(
    device_id: str,
    *,
    name: str | None = "Device",
    manufacturer: str | None = "Rti-Tek",
    model: str | None = "STHZB",
    identifiers: set[tuple[str, str]] | None = None,
) -> Any:
    return SimpleNamespace(
        id=device_id,
        name=name,
        manufacturer=manufacturer,
        model=model,
        identifiers=identifiers if identifiers is not None else {("zha", IEEE_A)},
    )


def _entity(device_id: str | None) -> Any:
    return SimpleNamespace(device_id=device_id)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (IEEE_A, IEEE_A),
        (IEEE_A.upper(), IEEE_A),
        ("00-11-22-33-44-55-66-77", IEEE_A),
        ("00 11 22 33 44 55 66 77", IEEE_A),
        ("0011223344556677", IEEE_A),
        ("0:1:2:3:4:5:6:7", "00:01:02:03:04:05:06:07"),
        (None, None),
        (123, None),
        ("", None),
        ("zha_group_01", None),
        ("00:11:22:33:44:55:66", None),
        ("00:11:22:33:44:55:66:zz", None),
    ],
)
def test_normalize_ieee(raw: object, expected: str | None) -> None:
    """Different Zigbee address spellings normalize to one comparison key."""
    assert normalize_ieee(raw) == expected


def test_extract_zha_ieee_ignores_other_domains_and_group_ids() -> None:
    """Only valid ZHA IEEE identifiers are recognized."""
    identifiers = {
        ("other", IEEE_Z),
        ("zha", "zha_group_01"),
        ("zha", IEEE_A.upper()),
    }
    assert extract_zha_ieee(identifiers) == IEEE_A
    assert extract_zha_ieee({("zha", "zha_group_01")}) is None
    assert extract_zha_ieee(None) is None
    assert extract_zha_ieee({("zha",)}) is None  # type: ignore[arg-type]


def test_build_panel_devices_filters_and_joins_reports() -> None:
    """Only Rti-Tek devices are listed; ready requires a matching report."""
    devices = [
        _device("z-device", identifiers={("zha", IEEE_Z)}),
        _device("a-device", identifiers={("zha", IEEE_A)}),
        _device("other", manufacturer="Other", identifiers={("zha", IEEE_Z)}),
    ]
    entities = [
        _entity("a-device"),
        _entity("a-device"),
        _entity(None),
        _entity("z-device"),
    ]
    reports = {
        IEEE_A.upper(): SimpleNamespace(version="1.2.0", ieee=IEEE_A),
        IEEE_Z: SimpleNamespace(version="1.1.0", ieee=IEEE_Z),
    }

    summaries = build_panel_devices(
        devices, entities, reports, installed_version="1.2.0"
    )

    assert [item.device_id for item in summaries] == ["a-device", "z-device"]
    by_id = {item.device_id: item for item in summaries}
    assert by_id["a-device"].status == "ready"
    assert by_id["a-device"].entity_count == 2
    assert by_id["z-device"].status == "pending"
    assert by_id["z-device"].entity_count == 1


def test_build_panel_devices_requires_installed_version() -> None:
    """A self-report alone never marks a device ready without a deployment."""
    devices = [_device("a-device")]
    reports = {IEEE_A: SimpleNamespace(version="1.2.0", ieee=IEEE_A)}

    assert (
        build_panel_devices(devices, [], reports, installed_version=None)[0].status
        == "pending"
    )
    assert (
        build_panel_devices(
            devices, [], {}, installed_version="1.2.0"
        )[0].status
        == "pending"
    )


def test_panel_device_payload_excludes_ieee_address() -> None:
    """The frontend payload never carries the raw IEEE identifier."""
    device = PanelDevice(
        device_id="dev-1",
        name="Living room valve",
        manufacturer="Rti-Tek",
        model="STHZB",
        entity_count=4,
        status="pending",
    )
    payload = device.to_payload()
    assert set(payload) == {
        "device_id",
        "name",
        "manufacturer",
        "model",
        "entity_count",
        "status",
    }
    assert IEEE_A not in json.dumps(payload)


def test_device_name_falls_back_to_manufacturer_and_model() -> None:
    """Devices without a registry name still have a readable label."""
    summary = build_panel_devices(
        [_device("a-device", name=None)], [], {}, installed_version=None
    )[0]
    assert summary.name == "Rti-Tek STHZB"
