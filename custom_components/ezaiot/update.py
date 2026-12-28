"""Native Update entity for independent ezAIoT Quirk releases."""

from __future__ import annotations

from typing import Any

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DATA_QUIRK_UPDATE_SERVICE, DOMAIN
from .quirk_update import QuirkUpdateError, QuirkUpdateService


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the single Quirk update entity for this config entry."""
    service: QuirkUpdateService = hass.data[DOMAIN][DATA_QUIRK_UPDATE_SERVICE]
    async_add_entities([EzaiotQuirksUpdateEntity(entry, service)])


class EzaiotQuirksUpdateEntity(UpdateEntity):
    """Expose the checked Quirk package through Home Assistant's updates UI."""

    _attr_name = "ezAIoT Quirks"
    _attr_title = "ezAIoT Quirks"
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS
    )
    _attr_auto_update = False

    def __init__(
        self, entry: ConfigEntry, service: QuirkUpdateService
    ) -> None:
        """Initialize a stable identity for the config entry's release."""
        self._entry_id = entry.entry_id
        self._service = service
        self._attr_unique_id = f"{entry.entry_id}_quirk_release"
        self._remove_listener: Any | None = None

    async def async_added_to_hass(self) -> None:
        """Listen for installation and check state changes."""
        self._remove_listener = self._service.add_listener(
            self._handle_service_update
        )

    async def async_will_remove_from_hass(self) -> None:
        """Stop listening when the entity is removed."""
        if self._remove_listener is not None:
            self._remove_listener()
            self._remove_listener = None

    @callback
    def _handle_service_update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return whether installed or checked version information exists."""
        return (
            self._service.installed_version is not None
            or self._service.latest_version is not None
        )

    @property
    def installed_version(self) -> str | None:
        """Return the verified deployed Quirk version."""
        return self._service.installed_version

    @property
    def latest_version(self) -> str | None:
        """Return the checked newer version, or the installed version."""
        return self._service.latest_version

    @property
    def release_summary(self) -> str | None:
        """Return bounded notes for an available update."""
        return self._service.release_summary

    @property
    def in_progress(self) -> bool:
        """Return whether a file-changing install is running."""
        return self._service.in_progress

    @property
    def restart_required(self) -> bool:
        """Return whether a deployed update still needs a restart."""
        return self._service.restart_required

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose whether a deployed update still needs a restart."""
        return {"restart_required": self._service.restart_required}

    async def async_install(
        self,
        version: str | None,
        backup: bool,
        **kwargs: Any,
    ) -> None:
        """Install the checked Quirk Release without restarting HA."""
        try:
            await self._service.async_install(version)
        except QuirkUpdateError as err:
            raise HomeAssistantError(
                "Unable to install the ezAIoT Quirk release"
            ) from err
