"""Tests for sidebar panel registration and reload behavior."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import custom_components.ezaiot.panel as panel


def test_panel_registration_is_idempotent_and_recovers_after_removal(
    monkeypatch,
) -> None:
    """Repeated setup keeps one static path; reload re-registers the panel."""
    register_panel = AsyncMock()
    remove_panel = Mock()
    monkeypatch.setattr(
        panel.panel_custom, "async_register_panel", register_panel
    )
    monkeypatch.setattr(panel.frontend, "async_remove_panel", remove_panel)
    http = SimpleNamespace(async_register_static_paths=AsyncMock())
    hass = SimpleNamespace(data={}, http=http)

    async def scenario() -> None:
        await panel.async_register_panel(hass)
        await panel.async_register_panel(hass)
        panel.async_remove_panel(hass)
        panel.async_remove_panel(hass)
        await panel.async_register_panel(hass)

    asyncio.run(scenario())

    assert http.async_register_static_paths.await_count == 1
    assert register_panel.await_count == 2
    assert remove_panel.call_count == 1
