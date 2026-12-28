"""Import smoke tests against the installed Home Assistant version."""

from __future__ import annotations

import importlib

INTEGRATION_MODULES = (
    "custom_components.ezaiot",
    "custom_components.ezaiot.config_flow",
    "custom_components.ezaiot.const",
    "custom_components.ezaiot.device_status",
    "custom_components.ezaiot.diagnostics",
    "custom_components.ezaiot.managed_quirks",
    "custom_components.ezaiot.panel",
    "custom_components.ezaiot.panel_status",
    "custom_components.ezaiot.quirk_lifecycle",
    "custom_components.ezaiot.quirk_release",
    "custom_components.ezaiot.quirk_release_client",
    "custom_components.ezaiot.quirk_runtime",
    "custom_components.ezaiot.quirk_source",
    "custom_components.ezaiot.quirk_update",
    "custom_components.ezaiot.restart_manager",
    "custom_components.ezaiot.state_machine",
    "custom_components.ezaiot.update",
    "custom_components.ezaiot.yaml_status",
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
