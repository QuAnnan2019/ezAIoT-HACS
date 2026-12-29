"""Tests for persisted Home Assistant restart requests."""

from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.ezaiot import restart_manager
from custom_components.ezaiot.const import (
    DATA_RESTART_MANAGER,
    DATA_RESTART_STATE,
    DOMAIN,
)
from custom_components.ezaiot.restart_manager import (
    RestartManager,
    RestartRequestError,
    RestartState,
)

NOW = "2026-12-28T04:00:00+00:00"
OLD = "2026-12-20T01:02:03+00:00"
TOKEN_A = "a" * 64
TOKEN_B = "b" * 64


class FakeStore:
    def __init__(
        self,
        data: object = None,
        *,
        load_error: Exception | None = None,
        save_error: Exception | None = None,
    ) -> None:
        self.data = data
        self.load_error = load_error
        self.save_error = save_error
        self.saved: list[object] = []
        self.order: list[str] | None = None

    async def async_load(self) -> object:
        if self.order is not None:
            self.order.append("load")
        if self.load_error is not None:
            raise self.load_error
        return self.data

    async def async_save(self, data: object) -> None:
        if self.order is not None:
            self.order.append("save")
        if self.save_error is not None:
            raise self.save_error
        self.data = data
        self.saved.append(data)


class FakeServices:
    def __init__(
        self,
        *,
        error: Exception | None = None,
        order: list[str] | None = None,
    ) -> None:
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        self.error = error
        self.order = order

    async def async_call(self, *args: Any, **kwargs: Any) -> None:
        if self.order is not None:
            self.order.append("service")
        self.calls.append((args, kwargs))
        if self.error is not None:
            raise self.error
        await asyncio.sleep(0)


def _hass(services: FakeServices | None = None) -> SimpleNamespace:
    return SimpleNamespace(data={}, services=services or FakeServices())


def _manager(
    hass: SimpleNamespace,
    store: FakeStore | None = None,
    *,
    process_token: str = TOKEN_A,
) -> RestartManager:
    manager = RestartManager(
        hass,
        store=store or FakeStore(),
        process_token=process_token,
    )
    manager.register()
    return manager


def test_state_payload_contract() -> None:
    assert RestartState().to_payload() == {
        "requested": False,
        "requested_at": None,
        "last_restart_at": None,
    }
    assert RestartState(requested_at=NOW, last_restart_at=OLD).to_payload() == {
        "requested": True,
        "requested_at": NOW,
        "last_restart_at": OLD,
    }


def test_initialize_moves_pending_request_to_last_restart() -> None:
    """A request persisted by another process is treated as completed."""
    hass = _hass()
    store = FakeStore(
        {
            "requested_at": NOW,
            "last_restart_at": OLD,
            "process_token": TOKEN_A,
        }
    )
    manager = _manager(hass, store, process_token=TOKEN_B)

    state = asyncio.run(manager.async_initialize())

    assert state == RestartState(requested_at=None, last_restart_at=NOW)
    assert store.data == {"requested_at": None, "last_restart_at": NOW}
    assert hass.data[DOMAIN][DATA_RESTART_STATE] == state


def test_initialize_keeps_pending_request_in_same_process() -> None:
    """A config-entry resetup in the same process does not settle a request."""
    hass = _hass()
    store = FakeStore(
        {
            "requested_at": NOW,
            "last_restart_at": OLD,
            "process_token": TOKEN_A,
        }
    )

    for _ in range(2):
        state = asyncio.run(_manager(hass, store).async_initialize())
        assert state == RestartState(requested_at=NOW, last_restart_at=OLD)

    assert store.saved == []
    assert hass.data[DOMAIN][DATA_RESTART_STATE].requested is True


@pytest.mark.parametrize("stored_token", [None, "invalid"])
def test_initialize_keeps_request_without_process_evidence(
    stored_token: object,
) -> None:
    """Legacy or corrupt evidence retains the request and records this process."""
    hass = _hass()
    stored: dict[str, object] = {
        "requested_at": NOW,
        "last_restart_at": OLD,
    }
    if stored_token is not None:
        stored["process_token"] = stored_token
    store = FakeStore(stored)

    state = asyncio.run(
        _manager(hass, store, process_token=TOKEN_A).async_initialize()
    )

    assert state == RestartState(requested_at=NOW, last_restart_at=OLD)
    assert store.saved == [
        {
            "requested_at": NOW,
            "last_restart_at": OLD,
            "process_token": TOKEN_A,
        }
    ]

    restarted = asyncio.run(
        _manager(hass, store, process_token=TOKEN_B).async_initialize()
    )
    assert restarted == RestartState(requested_at=None, last_restart_at=NOW)


def test_initialize_clear_save_failure_keeps_request() -> None:
    """A failed clear write keeps the request pending in memory and storage."""
    store = FakeStore(
        {
            "requested_at": NOW,
            "last_restart_at": OLD,
            "process_token": TOKEN_A,
        },
        save_error=OSError("disk full"),
    )
    hass = _hass()

    state = asyncio.run(
        _manager(hass, store, process_token=TOKEN_B).async_initialize()
    )

    assert state == RestartState(requested_at=NOW, last_restart_at=OLD)
    assert hass.data[DOMAIN][DATA_RESTART_STATE] == state
    assert store.saved == []

    store.save_error = None
    retry = asyncio.run(
        _manager(hass, store, process_token=TOKEN_B).async_initialize()
    )
    assert retry == RestartState(requested_at=None, last_restart_at=NOW)


def test_initialize_evidence_seed_failure_keeps_request() -> None:
    """Failing to record the current token cannot clear a pending request."""
    store = FakeStore(
        {"requested_at": NOW, "last_restart_at": OLD},
        save_error=OSError("disk full"),
    )
    hass = _hass()

    state = asyncio.run(
        _manager(hass, store, process_token=TOKEN_A).async_initialize()
    )

    assert state == RestartState(requested_at=NOW, last_restart_at=OLD)
    assert store.saved == []


def test_current_process_token_is_stable_and_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One process keeps the token across module-level setup calls."""
    tokens = iter([TOKEN_A, TOKEN_B])
    monkeypatch.delattr(sys, "_ezaiot_process_token", raising=False)
    monkeypatch.setattr(
        restart_manager.secrets,
        "token_hex",
        lambda _bytes: next(tokens),
    )

    assert restart_manager.current_process_token() == TOKEN_A
    assert restart_manager.current_process_token() == TOKEN_A


def test_initialize_handles_empty_and_corrupt_store() -> None:
    assert asyncio.run(_manager(_hass(), FakeStore(None)).async_initialize()) == (
        RestartState()
    )
    bad_store = FakeStore(load_error=OSError("boom"))
    assert asyncio.run(_manager(_hass(), bad_store).async_initialize()) == (
        RestartState()
    )
    corrupt = FakeStore(
        {"requested_at": 123, "last_restart_at": "x" * 100}
    )
    assert asyncio.run(_manager(_hass(), corrupt).async_initialize()) == (
        RestartState()
    )


def test_request_persists_before_calling_restart_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    store = FakeStore({"last_restart_at": OLD})
    store.order = order
    services = FakeServices(order=order)
    hass = _hass(services)
    manager = _manager(hass, store)
    monkeypatch.setattr(restart_manager, "_utc_now", lambda: NOW)
    asyncio.run(manager.async_initialize())

    state = asyncio.run(manager.async_request_restart())

    assert state == RestartState(requested_at=NOW, last_restart_at=OLD)
    assert order == ["load", "save", "service"]
    assert store.data == {
        "requested_at": NOW,
        "last_restart_at": OLD,
        "process_token": TOKEN_A,
    }
    assert services.calls == [
        (("homeassistant", "restart", {}), {"blocking": True})
    ]
    assert hass.data[DOMAIN][DATA_RESTART_STATE] == state
    assert hass.data[DOMAIN][DATA_RESTART_MANAGER] is manager


def test_request_stays_pending_until_next_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resetup keeps a request pending; a different token settles it."""
    store = FakeStore({"last_restart_at": OLD})
    hass = _hass()
    manager = _manager(hass, store)
    monkeypatch.setattr(restart_manager, "_utc_now", lambda: NOW)
    asyncio.run(manager.async_initialize())
    asyncio.run(manager.async_request_restart())

    resetup = asyncio.run(_manager(_hass(), store).async_initialize())
    assert resetup == RestartState(requested_at=NOW, last_restart_at=OLD)

    restarted = asyncio.run(
        _manager(_hass(), store, process_token=TOKEN_B).async_initialize()
    )
    assert restarted == RestartState(requested_at=None, last_restart_at=NOW)


def test_duplicate_request_does_not_call_service_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services = FakeServices()
    hass = _hass(services)
    manager = _manager(hass)
    monkeypatch.setattr(restart_manager, "_utc_now", lambda: NOW)

    async def scenario() -> None:
        first, second = await asyncio.gather(
            manager.async_request_restart(),
            manager.async_request_restart(),
        )
        assert first == second

    asyncio.run(scenario())
    assert len(services.calls) == 1


def test_service_failure_rolls_back_state_and_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = FakeStore({"last_restart_at": OLD})
    services = FakeServices(error=RuntimeError("invalid config"))
    hass = _hass(services)
    manager = _manager(hass, store)
    monkeypatch.setattr(restart_manager, "_utc_now", lambda: NOW)
    previous = asyncio.run(manager.async_initialize())

    with pytest.raises(RestartRequestError) as err:
        asyncio.run(manager.async_request_restart())

    assert err.value.code == "restart_failed"
    assert manager.state == previous
    assert hass.data[DOMAIN][DATA_RESTART_STATE] == previous
    assert store.data == {"requested_at": None, "last_restart_at": OLD}


def test_store_failure_prevents_service_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = FakeStore(save_error=OSError("disk full"))
    services = FakeServices()
    hass = _hass(services)
    manager = _manager(hass, store)
    monkeypatch.setattr(restart_manager, "_utc_now", lambda: NOW)

    with pytest.raises(RestartRequestError) as err:
        asyncio.run(manager.async_request_restart())

    assert err.value.code == "restart_state_unavailable"
    assert services.calls == []
    assert manager.state == RestartState()
    assert hass.data[DOMAIN][DATA_RESTART_STATE] == RestartState()
