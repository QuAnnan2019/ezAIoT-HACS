"""Quirk release checks, installation state and periodic tracking."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final

from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import (
    DATA_QUIRK_UPDATE_UNSUB,
    DOMAIN,
    QUIRK_UPDATE_CHECK_INTERVAL_HOURS,
)
from .managed_quirks import (
    QuirkDeploymentError,
    QuirkPackage,
    deploy_package,
    read_manifest,
    rollback_package,
)
from .quirk_release import (
    QuirkRelease,
    QuirkReleaseError,
    is_newer_version,
    parse_version,
)
from .quirk_source import (
    QuirkSourceResult,
    QuirkSourceStatus,
    async_get_quirk_source,
)
from .restart_manager import confirmed_new_process, current_process_token

_LOGGER = logging.getLogger(__name__)
_STORE_KEY: Final = "ezaiot.quirk_update_state"
_STORE_VERSION: Final = 1
CHECK_INTERVAL: Final = timedelta(hours=QUIRK_UPDATE_CHECK_INTERVAL_HOURS)
_MAX_RELEASE_SUMMARY_LENGTH: Final = 255

QuirkSourceLoader = Callable[[Any], Awaitable[QuirkSourceResult]]


@dataclass(frozen=True, slots=True)
class LatestRelease:
    """The most recently checked deployable Quirk Release."""

    version: str
    notes: str
    package: QuirkPackage


class QuirkUpdateError(ValueError):
    """A safe, machine-readable Quirk update failure."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class QuirkUpdateService:
    """Track the installed Quirk package and checked updates."""

    def __init__(
        self,
        hass: Any,
        source_loader: QuirkSourceLoader | None = None,
        store: Any | None = None,
        process_token: str | None = None,
    ) -> None:
        """Create the service with injectable source and storage."""
        self._hass = hass
        self._config_dir = Path(hass.config.config_dir)
        self._source_loader = source_loader or async_get_quirk_source
        self._store = store or Store(
            hass,
            _STORE_VERSION,
            _STORE_KEY,
            private=True,
            atomic_writes=True,
        )
        self._process_token = process_token or current_process_token()
        self._lock = asyncio.Lock()
        self._installed_version: str | None = None
        self._latest: LatestRelease | None = None
        self._source_status = QuirkSourceStatus.NOT_CONFIGURED
        self._restart_required = False
        self._in_progress = False
        self._last_error: str | None = None
        self._listeners: set[Callable[[], None]] = set()

    @property
    def installed_version(self) -> str | None:
        """Return the verified installed manifest version."""
        return self._installed_version

    @property
    def latest_release_version(self) -> str | None:
        """Return the raw version of the last successfully checked Release."""
        return self._latest.version if self._latest is not None else None

    @property
    def available_version(self) -> str | None:
        """Return the checked Release version only when it is newer."""
        if self._latest is None:
            return None
        if not self._is_newer(self._latest.version, self._installed_version):
            return None
        return self._latest.version

    @property
    def latest_version(self) -> str | None:
        """Return the version shown by the native Update entity."""
        return self.available_version or self._installed_version

    @property
    def release_summary(self) -> str | None:
        """Return bounded release notes for an available update."""
        if self.available_version is None or self._latest is None:
            return None
        notes = self._latest.notes.strip()
        if not notes:
            return None
        return notes[:_MAX_RELEASE_SUMMARY_LENGTH]

    @property
    def restart_required(self) -> bool:
        """Return whether a deployed update still needs a restart."""
        return self._restart_required

    @property
    def in_progress(self) -> bool:
        """Return whether a file-changing install is active."""
        return self._in_progress

    @property
    def source_status(self) -> QuirkSourceStatus:
        """Return the last Release check outcome."""
        return self._source_status

    @property
    def last_error(self) -> str | None:
        """Return a safe error code from the last failed operation."""
        return self._last_error

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Register a synchronous state-change listener."""
        self._listeners.add(listener)

        def _remove() -> None:
            self._listeners.discard(listener)

        return _remove

    async def async_initialize(self) -> None:
        """Load the manifest and settle restart state across a new process."""
        manifest = await self._hass.async_add_executor_job(
            read_manifest, self._config_dir
        )
        self._installed_version = (
            manifest.version if manifest is not None else None
        )
        try:
            stored = await self._store.async_load()
        except Exception:  # noqa: BLE001 - a bad store must not block setup
            _LOGGER.warning("Unable to load persisted Quirk update state")
            stored = None
        if not isinstance(stored, dict):
            stored = {}
        restart_required = stored.get("restart_required") is True
        self._restart_required = restart_required
        if not restart_required:
            return

        stored_token = stored.get("process_token")
        if confirmed_new_process(stored_token, self._process_token):
            # Only a valid token from another process proves the restart.
            try:
                await self._store.async_save(
                    {"restart_required": False, "pending_version": None}
                )
            except Exception:  # noqa: BLE001 - keep restart marker
                _LOGGER.warning("Unable to update persisted Quirk update state")
            else:
                self._restart_required = False
            return

        if stored_token == self._process_token:
            # A config-entry reload or resetup is still the same process.
            return

        # Missing or invalid evidence cannot prove a new process. Preserve the
        # marker and record this process so a later restart can be confirmed.
        pending_version = stored.get("pending_version")
        if not isinstance(pending_version, str):
            pending_version = None
        try:
            await self._store.async_save(
                {
                    "restart_required": True,
                    "pending_version": pending_version,
                    "process_token": self._process_token,
                }
            )
        except Exception:  # noqa: BLE001 - migration is best effort
            _LOGGER.warning("Unable to update persisted Quirk update state")

    async def async_check(self) -> None:
        """Check the configured Quirk source for the latest Release."""
        async with self._lock:
            try:
                result = await self._source_loader(self._hass)
            except Exception:  # noqa: BLE001 - source failures are state
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "source_error"
                self._notify()
                return
            if not isinstance(result, QuirkSourceResult):
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "invalid_source_result"
                self._notify()
                return
            if result.status is QuirkSourceStatus.NOT_CONFIGURED:
                self._source_status = QuirkSourceStatus.NOT_CONFIGURED
                self._latest = None
                self._last_error = None
                self._notify()
                return
            if result.status is not QuirkSourceStatus.OK:
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "source_error"
                self._notify()
                return

            release = result.release
            if release is not None and not isinstance(release, QuirkRelease):
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "invalid_source_result"
                self._notify()
                return
            package = (
                result.package
                if result.package is not None
                else (release.package if release is not None else None)
            )
            if not isinstance(package, QuirkPackage):
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "invalid_source_result"
                self._notify()
                return
            if release is not None and (
                release.version != package.version
                or release.package != package
            ):
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "invalid_source_result"
                self._notify()
                return
            version = package.version
            try:
                parse_version(version)
            except QuirkReleaseError:
                self._source_status = QuirkSourceStatus.ERROR
                self._last_error = "invalid_source_result"
                self._notify()
                return
            notes = (
                release.manifest.notes if release is not None else ""
            )
            self._latest = LatestRelease(
                version=version,
                notes=notes,
                package=package,
            )
            self._source_status = QuirkSourceStatus.OK
            self._last_error = None
            self._notify()

    async def async_install(self, version: str | None = None) -> str:
        """Install the checked newer Release and mark restart required."""
        async with self._lock:
            if self._in_progress:
                raise QuirkUpdateError("install_in_progress")
            latest = self._latest
            if latest is None or not self._is_newer(
                latest.version, self._installed_version
            ):
                raise QuirkUpdateError("no_update_available")
            if version is not None and version != latest.version:
                raise QuirkUpdateError("invalid_install_version")

            self._in_progress = True
            self._last_error = None
            self._notify()
            try:
                try:
                    deployed = await self._hass.async_add_executor_job(
                        deploy_package, self._config_dir, latest.package
                    )
                except (QuirkDeploymentError, OSError) as exc:
                    self._last_error = "install_failed"
                    raise QuirkUpdateError("quirk_install_failed") from exc

                try:
                    await self._store.async_save(
                        {
                            "restart_required": True,
                            "pending_version": deployed.version,
                            "process_token": self._process_token,
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - roll back safely
                    try:
                        await self._hass.async_add_executor_job(
                            rollback_package, self._config_dir
                        )
                    except Exception as rollback_exc:  # noqa: BLE001
                        manifest = await self._hass.async_add_executor_job(
                            read_manifest, self._config_dir
                        )
                        self._installed_version = (
                            manifest.version if manifest is not None else None
                        )
                        self._restart_required = (
                            manifest is not None
                            and manifest.version == latest.version
                        )
                        self._last_error = "state_unavailable"
                        raise QuirkUpdateError(
                            "quirk_update_state_unavailable"
                        ) from rollback_exc
                    self._last_error = "state_unavailable"
                    raise QuirkUpdateError(
                        "quirk_update_state_unavailable"
                    ) from exc

                self._installed_version = deployed.version
                self._restart_required = True
                self._source_status = QuirkSourceStatus.OK
                self._last_error = None
                return deployed.version
            finally:
                self._in_progress = False
                self._notify()

    @staticmethod
    def _is_newer(candidate: str, installed: str | None) -> bool:
        try:
            return is_newer_version(candidate, installed)
        except QuirkReleaseError:
            return False

    def _notify(self) -> None:
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:  # noqa: BLE001 - a listener must not break state
                _LOGGER.debug("Quirk update listener failed")


def async_start_update_tracking(
    hass: Any, entry: Any, service: QuirkUpdateService
) -> None:
    """Start the initial background check and periodic Release checks."""

    async def _periodic_check(_now: datetime) -> None:
        await service.async_check()

    unsub = async_track_time_interval(
        hass,
        _periodic_check,
        CHECK_INTERVAL,
        name="ezaiot quirk release check",
    )
    domain_data = hass.data.setdefault(DOMAIN, {})
    previous = domain_data.get(DATA_QUIRK_UPDATE_UNSUB)
    if callable(previous):
        previous()
    domain_data[DATA_QUIRK_UPDATE_UNSUB] = unsub

    check_coroutine = service.async_check()
    if hasattr(entry, "async_create_background_task"):
        entry.async_create_background_task(
            hass, check_coroutine, "ezaiot initial quirk release check"
        )
    else:
        hass.async_create_background_task(
            check_coroutine, "ezaiot initial quirk release check"
        )


def async_stop_update_tracking(hass: Any) -> None:
    """Cancel periodic Release checks for the integration."""
    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        return
    unsub = domain_data.pop(DATA_QUIRK_UPDATE_UNSUB, None)
    if callable(unsub):
        unsub()
