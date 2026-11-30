"""Read-only checks for managed ZHA Quirk prerequisites."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from homeassistant.config import async_hass_config_yaml
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .release_deployer import UnsignedReleaseDeployer


class DirectoryStatus(StrEnum):
    """Filesystem states safe to expose to the panel."""

    READY = "ready"
    MISSING = "missing"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"


class YamlStatus(StrEnum):
    """Effective ZHA configuration states safe to expose to the panel."""

    CONFIGURED = "configured"
    MISSING = "missing"
    MISMATCH = "mismatch"
    UNREADABLE = "unreadable"


@dataclass(frozen=True, slots=True)
class QuirkPrerequisiteStatus:
    """Redacted status used to control Quirk installation."""

    directory: DirectoryStatus
    yaml: YamlStatus

    @property
    def installable(self) -> bool:
        """Whether installing a managed Quirk is currently safe."""
        return (
            self.directory is DirectoryStatus.READY
            and self.yaml is YamlStatus.CONFIGURED
        )


class ManagedQuirkPrerequisites:
    """Inspect, but never mutate, the managed Quirk prerequisites."""

    def __init__(self, hass: HomeAssistant, deployer: UnsignedReleaseDeployer) -> None:
        self._hass = hass
        self._deployer = deployer
        self._managed_path = Path(hass.config.config_dir) / "zha_quirks" / "ezaiot"

    def directory_status(self) -> DirectoryStatus:
        """Return the managed path's type without changing it."""
        try:
            if self._managed_path.is_symlink():
                return DirectoryStatus.INVALID
            if self._managed_path.is_dir():
                return DirectoryStatus.READY
            if self._managed_path.exists():
                return DirectoryStatus.INVALID
        except OSError:
            return DirectoryStatus.UNAVAILABLE
        return DirectoryStatus.MISSING

    async def async_yaml_status(self) -> YamlStatus:
        """Check the effective ZHA configuration without exposing its contents."""
        try:
            config = await async_hass_config_yaml(self._hass)
        except (HomeAssistantError, OSError, TypeError, ValueError):
            return YamlStatus.UNREADABLE
        zha = config.get("zha")
        if not isinstance(zha, dict):
            return YamlStatus.MISSING
        configured_path = zha.get("custom_quirks_path")
        if not isinstance(configured_path, str):
            return YamlStatus.MISSING
        try:
            actual = Path(configured_path).resolve(strict=False)
            expected = self._managed_path.resolve(strict=False)
        except OSError:
            return YamlStatus.UNREADABLE
        return YamlStatus.CONFIGURED if actual == expected else YamlStatus.MISMATCH

    async def async_status(self) -> QuirkPrerequisiteStatus:
        """Return the complete redacted prerequisite status."""
        return QuirkPrerequisiteStatus(
            directory=self.directory_status(),
            yaml=await self.async_yaml_status(),
        )
