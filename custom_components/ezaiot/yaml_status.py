"""Read-only checks for the effective ZHA custom Quirk path."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any

from homeassistant.config import async_hass_config_yaml

_LOGGER = logging.getLogger(__name__)


class YamlStatus(StrEnum):
    """Safe-to-expose states of the effective ZHA configuration."""

    CONFIGURED = "configured"
    MISSING = "missing"
    MISMATCH = "mismatch"
    UNREADABLE = "unreadable"


def evaluate_yaml_config(config: object, expected_path: Path) -> YamlStatus:
    """Evaluate merged Home Assistant configuration without exposing its values."""
    if not isinstance(config, Mapping):
        return YamlStatus.UNREADABLE
    zha_config = config.get("zha")
    if not isinstance(zha_config, Mapping):
        return YamlStatus.MISSING
    if "custom_quirks_path" not in zha_config:
        return YamlStatus.MISSING
    configured_path = zha_config.get("custom_quirks_path")
    if configured_path is None or (
        isinstance(configured_path, str) and not configured_path.strip()
    ):
        return YamlStatus.MISSING
    if not isinstance(configured_path, str):
        return YamlStatus.MISMATCH
    try:
        actual = Path(configured_path).expanduser().resolve(strict=False)
        expected = Path(expected_path).expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return YamlStatus.UNREADABLE
    return (
        YamlStatus.CONFIGURED if actual == expected else YamlStatus.MISMATCH
    )


async def async_get_yaml_status(
    hass: Any, expected_path: Path
) -> YamlStatus:
    """Read effective YAML through Home Assistant and evaluate it."""
    try:
        config = await async_hass_config_yaml(hass)
    except Exception:  # noqa: BLE001 - parser errors are exposed as unreadable
        _LOGGER.debug("Unable to read effective Home Assistant YAML configuration")
        return YamlStatus.UNREADABLE
    return evaluate_yaml_config(config, expected_path)
