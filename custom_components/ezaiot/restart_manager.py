"""Persisted restart requests and their state across Home Assistant boots."""

from __future__ import annotations

import asyncio
import logging
import secrets
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from homeassistant.helpers.storage import Store

from .const import DATA_RESTART_MANAGER, DATA_RESTART_STATE, DOMAIN

_LOGGER = logging.getLogger(__name__)
_STORE_KEY: Final = "ezaiot.restart_state"
_STORE_VERSION: Final = 1
_MAX_TIMESTAMP_LENGTH: Final = 64
_PROCESS_TOKEN_BYTES: Final = 32
_PROCESS_TOKEN_LENGTH: Final = _PROCESS_TOKEN_BYTES * 2
_PROCESS_TOKEN_ATTRIBUTE: Final = "_ezaiot_process_token"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _clean_timestamp(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > _MAX_TIMESTAMP_LENGTH:
        return None
    return cleaned


def _valid_process_token(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == _PROCESS_TOKEN_LENGTH
        and all(character in "0123456789abcdef" for character in value)
    )


def current_process_token() -> str:
    """Return a random token shared by setups in this Python process."""
    token = getattr(sys, _PROCESS_TOKEN_ATTRIBUTE, None)
    if isinstance(token, str) and _valid_process_token(token):
        return token
    token = secrets.token_hex(_PROCESS_TOKEN_BYTES)
    setattr(sys, _PROCESS_TOKEN_ATTRIBUTE, token)
    return token


def confirmed_new_process(stored_token: object, current_token: str) -> bool:
    """Return whether valid persisted evidence came from another process."""
    return _valid_process_token(stored_token) and stored_token != current_token


@dataclass(frozen=True, slots=True)
class RestartState:
    """Restart request metadata that is safe to expose to the panel.

    requested_at is set while an accepted restart request is waiting for the
    process to restart. Setup in a confirmed next process moves it to
    last_restart_at, so a completed request never remains "requested" forever.
    """

    requested_at: str | None = None
    last_restart_at: str | None = None

    @property
    def requested(self) -> bool:
        return self.requested_at is not None

    def to_payload(self) -> dict[str, object]:
        return {
            "requested": self.requested,
            "requested_at": self.requested_at,
            "last_restart_at": self.last_restart_at,
        }


class RestartRequestError(ValueError):
    """Raised when a restart request cannot be accepted."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class RestartManager:
    """Persist and serialize operator-triggered Home Assistant restarts."""

    def __init__(
        self,
        hass: Any,
        store: Any | None = None,
        process_token: str | None = None,
    ) -> None:
        self._hass = hass
        self._store = store or Store(
            hass,
            _STORE_VERSION,
            _STORE_KEY,
            private=True,
            atomic_writes=True,
        )
        self._process_token = process_token or current_process_token()
        self._lock = asyncio.Lock()
        self._state = RestartState()

    @property
    def state(self) -> RestartState:
        return self._state

    async def async_initialize(self) -> RestartState:
        """Load persisted restart state and settle a completed request.

        A request is completed only when its persisted process token proves
        that setup is running in a different process. The same process may
        re-run setup during a config-entry reload or after a resetup.
        """
        try:
            stored = await self._store.async_load()
        except Exception:  # noqa: BLE001 - a bad store must not block setup
            _LOGGER.warning("Unable to load persisted restart state")
            stored = None
        if not isinstance(stored, dict):
            stored = {}

        requested = _clean_timestamp(stored.get("requested_at"))
        last = _clean_timestamp(stored.get("last_restart_at"))
        stored_token = stored.get("process_token")
        if requested is not None:
            if confirmed_new_process(stored_token, self._process_token):
                try:
                    await self._store.async_save(
                        {"requested_at": None, "last_restart_at": requested}
                    )
                except Exception:  # noqa: BLE001 - keep pending state
                    _LOGGER.warning("Unable to update persisted restart state")
                else:
                    last = requested
                    requested = None
            elif stored_token != self._process_token:
                # Missing or invalid evidence cannot prove a new process.
                # Keep the request pending and record this process on retry.
                try:
                    await self._store.async_save(
                        {
                            "requested_at": requested,
                            "last_restart_at": last,
                            "process_token": self._process_token,
                        }
                    )
                except Exception:  # noqa: BLE001 - migration is best effort
                    _LOGGER.warning("Unable to update persisted restart state")

        self._state = RestartState(
            requested_at=requested,
            last_restart_at=last,
        )
        self._publish()
        return self._state

    async def async_request_restart(self) -> RestartState:
        """Persist a restart request, then ask Home Assistant Core to restart.

        Repeated calls while a request is pending return the same state without
        invoking the restart service a second time.
        """
        async with self._lock:
            if self._state.requested_at is not None:
                return self._state

            previous = self._state
            requested_at = _utc_now()
            new_state = RestartState(
                requested_at=requested_at,
                last_restart_at=previous.last_restart_at,
            )
            try:
                await self._store.async_save(
                    {
                        "requested_at": new_state.requested_at,
                        "last_restart_at": new_state.last_restart_at,
                        "process_token": self._process_token,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - report a safe error code
                raise RestartRequestError("restart_state_unavailable") from exc

            self._state = new_state
            self._publish()
            try:
                await self._hass.services.async_call(
                    "homeassistant",
                    "restart",
                    {},
                    blocking=True,
                )
            except Exception as exc:  # noqa: BLE001 - map to a client code
                self._state = previous
                self._publish()
                try:
                    await self._store.async_save(
                        {
                            "requested_at": previous.requested_at,
                            "last_restart_at": previous.last_restart_at,
                        }
                    )
                except Exception:  # noqa: BLE001 - keep original failure
                    _LOGGER.warning("Unable to roll back restart state")
                raise RestartRequestError("restart_failed") from exc
            return self._state

    def _publish(self) -> None:
        domain_data = self._hass.data.get(DOMAIN)
        if isinstance(domain_data, dict):
            domain_data[DATA_RESTART_STATE] = self._state

    def register(self) -> None:
        """Expose this manager and its state in hass.data."""
        domain_data = self._hass.data.setdefault(DOMAIN, {})
        domain_data[DATA_RESTART_MANAGER] = self
        domain_data[DATA_RESTART_STATE] = self._state
