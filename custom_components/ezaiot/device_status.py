"""Summaries of paired ezAIoT devices and their Quirk application state."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final, Protocol

from . import quirk_runtime

ZHA_DEVICE_DOMAIN: Final = "zha"
# Provisional rule until the authoritative model list arrives (PRD 13.2).
PROVISIONAL_EZAIOT_MANUFACTURER: Final = "Rti-Tek"
# Release-check marker; remove after replacing the provisional identification rule.
PROVISIONAL_DEVICE_IDENTIFICATION_RULE: Final = "manufacturer_only"
_HEX_DIGITS: Final = frozenset("0123456789abcdef")


class DeviceLike(Protocol):
    """Fields used from a Home Assistant device registry entry."""

    id: str
    name: str | None
    manufacturer: str | None
    model: str | None
    identifiers: set[tuple[str, str]]


class EntityLike(Protocol):
    """Fields used from a Home Assistant entity registry entry."""

    device_id: str | None


@dataclass(frozen=True, slots=True)
class PanelDevice:
    """Device summary safe to send to the sidebar panel (no IEEE address)."""

    device_id: str
    name: str
    manufacturer: str
    model: str
    entity_count: int
    status: str

    def to_payload(self) -> dict[str, object]:
        """Return the JSON-serializable panel representation."""
        return {
            "device_id": self.device_id,
            "name": self.name,
            "manufacturer": self.manufacturer,
            "model": self.model,
            "entity_count": self.entity_count,
            "status": self.status,
        }


def normalize_ieee(value: object) -> str | None:
    """Normalize Zigbee EUI-64 spellings into colon-separated lowercase hex."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower().replace("-", ":").replace(" ", "")
    if not cleaned:
        return None
    if ":" not in cleaned and len(cleaned) == 16:
        cleaned = ":".join(
            cleaned[index : index + 2] for index in range(0, 16, 2)
        )
    parts = cleaned.split(":")
    if len(parts) != 8:
        return None
    normalized: list[str] = []
    for part in parts:
        if not 1 <= len(part) <= 2 or any(ch not in _HEX_DIGITS for ch in part):
            return None
        normalized.append(part.zfill(2))
    return ":".join(normalized)


def extract_zha_ieee(
    identifiers: Iterable[tuple[str, str]] | None,
) -> str | None:
    """Extract the ZHA device IEEE address from registry identifiers."""
    if not identifiers:
        return None
    for item in identifiers:
        try:
            domain, identifier = item
        except (TypeError, ValueError):
            continue
        if domain != ZHA_DEVICE_DOMAIN:
            continue
        normalized = normalize_ieee(identifier)
        if normalized is not None:
            return normalized
    return None


def is_ezaiot_device(manufacturer: str | None, model: str | None) -> bool:
    """Identify ezAIoT devices using the current provisional rule."""
    del model
    return manufacturer == PROVISIONAL_EZAIOT_MANUFACTURER


def build_panel_devices(
    devices: Iterable[DeviceLike],
    entities: Iterable[EntityLike],
    reports: Mapping[str, Any],
    installed_version: str | None,
) -> tuple[PanelDevice, ...]:
    """Join paired ezAIoT devices with in-memory Quirk self-reports."""
    entity_counts = Counter(
        entity.device_id
        for entity in entities
        if getattr(entity, "device_id", None) is not None
    )
    normalized_reports: dict[str, Any] = {}
    for key, report in (reports or {}).items():
        normalized = normalize_ieee(key)
        if normalized is None:
            normalized = normalize_ieee(getattr(report, "ieee", None))
        if normalized is not None:
            normalized_reports[normalized] = report

    summaries: list[PanelDevice] = []
    for device in devices:
        if not is_ezaiot_device(device.manufacturer, device.model):
            continue
        ieee = extract_zha_ieee(getattr(device, "identifiers", None))
        report = normalized_reports.get(ieee) if ieee is not None else None
        report_version = getattr(report, "version", None) if report else None
        ready = bool(
            installed_version is not None
            and report is not None
            and report_version == installed_version
        )
        name = device.name or " ".join(
            part for part in (device.manufacturer, device.model) if part
        )
        summaries.append(
            PanelDevice(
                device_id=str(device.id),
                name=name or "ezAIoT device",
                manufacturer=device.manufacturer or "",
                model=device.model or "",
                entity_count=entity_counts.get(device.id, 0),
                status="ready" if ready else "pending",
            )
        )
    return tuple(sorted(summaries, key=lambda item: item.device_id))


def collect_ezaiot_devices(
    hass: Any, installed_version: str | None
) -> tuple[PanelDevice, ...]:
    """Collect paired ezAIoT device summaries from Home Assistant registries."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    # HA 2026.11 deprecates mapping-style device_registry.devices.values().
    # Iterating registry.devices yields DeviceEntry values.
    return build_panel_devices(
        device_registry.devices,
        entity_registry.entities.values(),
        quirk_runtime.snapshot(),
        installed_version,
    )
