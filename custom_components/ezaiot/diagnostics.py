"""Redacted diagnostics for ezAIoT support reports."""

from __future__ import annotations

import platform
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from typing import Any, Final

from .const import (
    DATA_QUIRK_UPDATE_SERVICE,
    DOMAIN,
    INTEGRATION_VERSION,
)
from .device_status import (
    DeviceLike,
    EntityLike,
    extract_zha_ieee,
    is_ezaiot_device,
    normalize_ieee,
)
from .managed_quirks import (
    DirectoryStatus,
    ManagedManifest,
    directory_status,
    managed_directory_path,
    read_manifest,
)
from .panel_status import current_quirk_source_status
from .quirk_source import QuirkSourceStatus
from .yaml_status import YamlStatus, async_get_yaml_status

_HASH_LENGTH: Final = 12
_FILENAME_FORMAT: Final = "ezaiot-diagnostics-%Y%m%d-%H%M%S.json"


class ZhaEndpointsUnavailable(RuntimeError):
    """Raised when ZHA endpoint summaries cannot be read safely."""

    def __init__(self, code: str = "zha_endpoints_unavailable") -> None:
        super().__init__(code)
        self.code = code


def ieee_hash(value: object) -> str | None:
    """Return a stable short hash of a normalized IEEE address."""
    ieee = normalize_ieee(value)
    if ieee is None:
        return None
    return sha256(ieee.encode("ascii")).hexdigest()[:_HASH_LENGTH]


def environment_versions() -> dict[str, str | None]:
    """Return runtime versions relevant to ZHA support diagnosis."""
    try:
        zigpy_version: str | None = metadata.version("zigpy")
    except Exception:  # noqa: BLE001 - diagnostics must remain available
        zigpy_version = None
    return {"python": platform.python_version(), "zigpy": zigpy_version}


def home_assistant_version() -> str | None:
    """Return the running Home Assistant version without failing export."""
    try:
        from homeassistant.const import __version__

        return str(__version__)
    except Exception:  # noqa: BLE001 - fall back to package metadata
        try:
            return metadata.version("homeassistant")
        except Exception:  # noqa: BLE001 - diagnostics must remain available
            return None


def _coerce_cluster_id(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        try:
            parsed = int(value.strip(), 0)
        except ValueError:
            return None
        return parsed if parsed >= 0 else None
    return None


def _cluster_ids(clusters: object) -> list[int]:
    if isinstance(clusters, Mapping):
        values = list(clusters.keys())
    elif isinstance(clusters, Sequence) and not isinstance(
        clusters, (str, bytes, bytearray)
    ):
        values = list(clusters)
    else:
        return []
    ids = {
        cluster_id
        for cluster_id in (_coerce_cluster_id(value) for value in values)
        if cluster_id is not None
    }
    return sorted(ids)


def _endpoint_cluster_ids(endpoint: object, attribute: str) -> list[int]:
    ids = _cluster_ids(getattr(endpoint, attribute, None))
    if ids:
        return ids
    zigpy_endpoint = getattr(endpoint, "zigpy_endpoint", None)
    if zigpy_endpoint is not None:
        ids = _cluster_ids(getattr(zigpy_endpoint, attribute, None))
        if ids:
            return ids
    signature = getattr(endpoint, "zigbee_signature", None)
    if (
        isinstance(signature, (tuple, list))
        and len(signature) == 2
        and isinstance(signature[1], Mapping)
    ):
        return _cluster_ids(signature[1].get(attribute))
    return []


def summarize_endpoints(endpoints: object) -> list[dict[str, object]]:
    """Return sorted endpoint and cluster IDs without attribute values."""
    if not isinstance(endpoints, Mapping):
        return []
    items: list[tuple[int, object]] = []
    for raw_id, endpoint in endpoints.items():
        endpoint_id = _coerce_cluster_id(raw_id)
        if endpoint_id is None:
            endpoint_id = _coerce_cluster_id(getattr(endpoint, "id", None))
        if endpoint_id is None or endpoint_id == 0:
            continue
        items.append((endpoint_id, endpoint))
    summaries: list[dict[str, object]] = []
    for endpoint_id, endpoint in sorted(items, key=lambda item: item[0]):
        summaries.append(
            {
                "id": endpoint_id,
                "in_clusters": _endpoint_cluster_ids(endpoint, "in_clusters"),
                "out_clusters": _endpoint_cluster_ids(endpoint, "out_clusters"),
            }
        )
    return summaries


def _zha_endpoints_for_device(
    hass: Any, device_id: str
) -> list[dict[str, object]]:
    try:
        from homeassistant.components.zha.helpers import (
            async_get_zha_device_proxy,
        )
    except Exception as exc:  # noqa: BLE001 - ZHA may not be installed/loaded
        raise ZhaEndpointsUnavailable() from exc
    try:
        device_proxy = async_get_zha_device_proxy(hass, device_id)
        endpoints = getattr(getattr(device_proxy, "device", None), "endpoints", None)
    except Exception as exc:  # noqa: BLE001 - internal ZHA API may change
        raise ZhaEndpointsUnavailable() from exc
    if not isinstance(endpoints, Mapping):
        raise ZhaEndpointsUnavailable()
    return summarize_endpoints(endpoints)


def build_device_summaries(
    devices: Iterable[DeviceLike],
    entities: Iterable[EntityLike],
    endpoints_for_device: Callable[[DeviceLike], list[dict[str, object]]]
    | None = None,
) -> tuple[list[dict[str, object]], set[str]]:
    """Return redacted ezAIoT device summaries and endpoint issue codes."""
    entity_counts = Counter(
        getattr(entity, "device_id", None) for entity in entities
    )
    issues: set[str] = set()
    summaries: list[dict[str, object]] = []
    matched = sorted(
        (
            device
            for device in devices
            if is_ezaiot_device(device.manufacturer, device.model)
        ),
        key=lambda device: str(device.id),
    )
    for device in matched:
        endpoints: list[dict[str, object]] = []
        if endpoints_for_device is not None:
            try:
                endpoints = endpoints_for_device(device)
            except ZhaEndpointsUnavailable as exc:
                issues.add(exc.code)
            except Exception:  # noqa: BLE001 - never fail the export
                issues.add("zha_endpoints_unavailable")
        ieee = extract_zha_ieee(getattr(device, "identifiers", None))
        summaries.append(
            {
                "ieee_hash": ieee_hash(ieee),
                "manufacturer": device.manufacturer or "",
                "model": device.model or "",
                "entity_count": entity_counts.get(device.id, 0),
                "endpoints": endpoints,
            }
        )
    return summaries, issues


def derive_issues(
    *,
    yaml_status: YamlStatus,
    directory: DirectoryStatus,
    source_status: QuirkSourceStatus,
    installed_version: str | None,
    restart_required: bool,
    extra_issues: Iterable[str] = (),
) -> list[str]:
    """Return sorted, safe issue codes derived from integration state."""
    issues: set[str] = set(extra_issues)
    if yaml_status is not YamlStatus.CONFIGURED:
        issues.add(f"yaml_{yaml_status.value}")
    if directory is not DirectoryStatus.READY:
        issues.add(f"managed_directory_{directory.value}")
    if source_status is QuirkSourceStatus.ERROR:
        issues.add("quirk_source_error")
    elif source_status is QuirkSourceStatus.NOT_CONFIGURED:
        issues.add("quirk_source_not_configured")
    if installed_version is None:
        issues.add("quirk_not_installed")
    if restart_required:
        issues.add("restart_required")
    return sorted(issues)


def _current_restart_required(hass: Any) -> bool:
    domain_data = hass.data.get(DOMAIN)
    if isinstance(domain_data, dict):
        service = domain_data.get(DATA_QUIRK_UPDATE_SERVICE)
        value = getattr(service, "restart_required", False)
        if isinstance(value, bool):
            return value
    return False


def _collect_registries(
    hass: Any,
) -> tuple[list[DeviceLike], list[EntityLike]]:
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    return list(device_registry.devices), list(entity_registry.entities.values())


def _utc_moment(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def diagnostics_filename(now: datetime | None = None) -> str:
    """Return a timestamped JSON filename in UTC."""
    return _utc_moment(now).strftime(_FILENAME_FORMAT)


async def async_build_diagnostics(
    hass: Any, now: datetime | None = None
) -> dict[str, object]:
    """Build the redacted JSON document used for support diagnostics."""
    config_dir = Path(hass.config.config_dir)
    managed_dir = managed_directory_path(config_dir)
    current_directory = await hass.async_add_executor_job(
        directory_status, config_dir
    )
    manifest: ManagedManifest | None = None
    if current_directory is DirectoryStatus.READY:
        manifest = await hass.async_add_executor_job(read_manifest, config_dir)
    installed_version = manifest.version if manifest is not None else None
    managed_files = (
        [item.name for item in manifest.files] if manifest is not None else []
    )
    current_yaml = await async_get_yaml_status(hass, managed_dir)
    source_status = current_quirk_source_status(hass)
    restart_required = _current_restart_required(hass)
    devices, entities = _collect_registries(hass)
    device_summaries, zha_issues = build_device_summaries(
        devices,
        entities,
        lambda device: _zha_endpoints_for_device(hass, str(device.id)),
    )
    issues = derive_issues(
        yaml_status=current_yaml,
        directory=current_directory,
        source_status=source_status,
        installed_version=installed_version,
        restart_required=restart_required,
        extra_issues=zha_issues,
    )
    generated = _utc_moment(now)
    return {
        "generated_at": generated.isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
        "integration_version": INTEGRATION_VERSION,
        "home_assistant_version": home_assistant_version(),
        "environment": environment_versions(),
        "quirks": {
            "directory_status": current_directory.value,
            "yaml_status": current_yaml.value,
            "installed_version": installed_version,
            "source_status": source_status.value,
            "restart_required": restart_required,
            "managed_quirk_files": managed_files,
        },
        "devices": device_summaries,
        "issues": issues,
    }


async def async_build_diagnostics_export(
    hass: Any, now: datetime | None = None
) -> dict[str, object]:
    """Return filename and redacted data for a panel download."""
    moment = _utc_moment(now)
    data = await async_build_diagnostics(hass, now=moment)
    return {"filename": diagnostics_filename(moment), "data": data}


async def async_get_config_entry_diagnostics(
    hass: Any, entry: Any
) -> dict[str, object]:
    """Return redacted diagnostics for Home Assistant's native diagnostics."""
    del entry
    return await async_build_diagnostics(hass)
