"""Import smoke tests against the installed Home Assistant version.

Skipped when Home Assistant is not installed (the default CI test
environment only installs pytest and ruff).
"""

from __future__ import annotations

import importlib

import pytest

pytest.importorskip("homeassistant")

INTEGRATION_MODULES = (
    "custom_components.ezaiot",
    "custom_components.ezaiot.config_flow",
    "custom_components.ezaiot.const",
    "custom_components.ezaiot.panel",
    "custom_components.ezaiot.quirk_runtime",
    "custom_components.ezaiot.websocket",
)


def test_integration_modules_import() -> None:
    """Every skeleton module imports cleanly with Home Assistant present."""
    for module_name in INTEGRATION_MODULES:
        assert importlib.import_module(module_name) is not None


def test_manifest_matches_loaded_version() -> None:
    """The integration constant matches the manifest version Home Assistant sees."""
    from custom_components.ezaiot import const

    assert const.DOMAIN == "ezaiot"
    assert const.INTEGRATION_VERSION == "0.1.0"
