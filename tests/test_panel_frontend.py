"""Static contract checks for the sidebar panel frontend."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "custom_components" / "ezaiot" / "frontend"
PANEL_JS = (FRONTEND / "ezaiot-panel.js").read_text(encoding="utf-8")
MODEL_JS = (FRONTEND / "panel-model.js").read_text(encoding="utf-8")


def test_panel_imports_model_and_registers_element() -> None:
    """The panel stays a single custom element backed by pure helpers."""
    assert 'customElements.define("ezaiot-panel", EzaiotPanel);' in PANEL_JS
    assert 'from "./panel-model.js"' in PANEL_JS
    assert "ezaiot/status" in MODEL_JS
    assert "ezaiot/recheck" in MODEL_JS
    assert "ezaiot/restart" in MODEL_JS


def test_yaml_snippet_matches_prd() -> None:
    """The copyable YAML points at the managed ezAIoT directory."""
    assert (
        '"zha:\\n  custom_quirks_path: /config/zha_quirks/ezaiot/"'
        in MODEL_JS
    )


def test_tutorial_dialog_is_accessible_and_contains_required_steps() -> None:
    """The YAML tutorial is a modal with all four PRD steps and hints."""
    for text in (
        'role="dialog"',
        'aria-modal="true"',
        'aria-labelledby="ezaiot-tutorial-title"',
        "How to edit configuration.yaml",
        "Open an editor",
        "/config/configuration.yaml",
        "Add the ZHA configuration",
        "Save, restart, and recheck",
        "Use 2 spaces for indentation.",
        "Do not use tabs.",
    ):
        assert text in PANEL_JS


def test_amazon_link_rules_and_fallbacks() -> None:
    """The scenario A link opens safely with the agreed UTM parameters."""
    assert 'target="_blank"' in PANEL_JS
    assert 'rel="noopener noreferrer"' in PANEL_JS
    assert 'utm_source: "ha_integration"' in MODEL_JS
    assert 'utm_medium: "app"' in MODEL_JS
    assert 'utm_campaign: "empty_devices"' in MODEL_JS
    assert "https://www.amazon.com/s?k=ezAIoT" in MODEL_JS


def test_single_guide_recheck_affordance() -> None:
    """Only the guide detail card renders the Recheck control."""
    assert PANEL_JS.count("this._recheckButtonHtml()") == 1
    assert "Email support" in PANEL_JS
    assert 'class="support-link"' in PANEL_JS


def test_error_codes_and_english_copy_present() -> None:
    """Every backend error code is mapped and the UI copy is English."""
    for code in (
        "managed_directory_missing",
        "managed_directory_invalid",
        "managed_directory_unavailable",
        "quirk_source_not_configured",
        "quirk_source_error",
        "quirk_not_installed",
    ):
        assert code in MODEL_JS
    for text in (
        "Copy YAML",
        "Recheck",
        "Pending configuration",
        "Ready",
        "Email support",
    ):
        assert text in PANEL_JS


def test_auto_polling_lifecycle_is_wired() -> None:
    """The panel polls only through the lifecycle and pollable states."""
    assert "POLL_INTERVAL_MS" in PANEL_JS
    assert "connectedCallback()" in PANEL_JS
    assert "disconnectedCallback()" in PANEL_JS
    assert "visibilitychange" in PANEL_JS
    assert "isPollableState" in PANEL_JS


def test_device_actions_are_gated_to_step4_ready_devices() -> None:
    """Reconfigure actions only appear for ready devices in step 4."""
    start = PANEL_JS.index("  _devicesHtml(status) {")
    end = PANEL_JS.index("  _deviceViewHtml(status) {", start)
    section = PANEL_JS[start:end]
    assert 'status.state === "step4"' in section
    assert 'device.status === "ready"' in section
    assert 'data-action="open-device"' in section
    assert "device_id" in section
    assert 'data-action="restart"' not in section


def test_m2_restart_and_device_page_contracts_present() -> None:
    """M2 copy, deep links, and admin gating stay wired in the panel."""
    for text in (
        "Restart Home Assistant",
        "Only Home Assistant Core will restart",
        "Go to devices",
        "Reconfigure →",
        "Reconfigure device",
        "This does not delete devices, entities, or automations.",
        'data-action="restart"',
        'data-action="go-to-devices"',
        'data-action="open-device"',
        'data-action="back-home"',
        'data-role="zha-link"',
        "location-changed",
        "is_admin === true",
    ):
        assert text in PANEL_JS
    assert '"/config/devices/device/"' in MODEL_JS
    assert "restart_unavailable" in MODEL_JS
    assert "restart_state_unavailable" in MODEL_JS
    assert "restart_failed" in MODEL_JS
    assert "scrollIntoView" in PANEL_JS
