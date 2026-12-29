"""Static contract checks for the sidebar panel frontend."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "custom_components" / "ezaiot" / "frontend"
PANEL_JS = (FRONTEND / "ezaiot-panel.js").read_text(encoding="utf-8")
MODEL_JS = (FRONTEND / "panel-model.js").read_text(encoding="utf-8")
I18N_JS = (FRONTEND / "i18n.js").read_text(encoding="utf-8")
EN_JS = (FRONTEND / "translations" / "en.js").read_text(encoding="utf-8")


def test_panel_imports_model_and_registers_element() -> None:
    """The panel stays a single custom element backed by pure helpers."""
    assert 'customElements.define("ezaiot-panel", EzaiotPanel);' in PANEL_JS
    assert 'from "./panel-model.js"' in PANEL_JS
    assert 'from "./i18n.js"' in PANEL_JS
    assert 'from "./translations/en.js"' in I18N_JS
    assert "ezaiot/status" in MODEL_JS
    assert "ezaiot/recheck" in MODEL_JS
    assert "ezaiot/restart" in MODEL_JS
    assert "ezaiot/download_diagnostics" in MODEL_JS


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
    ):
        assert text in PANEL_JS
    for text in (
        "How to edit configuration.yaml",
        "Open an editor",
        "/config/configuration.yaml",
        "Add the ZHA configuration",
        "Save, restart, and recheck",
        "Use 2 spaces for indentation.",
        "Do not use tabs.",
    ):
        assert text in EN_JS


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
    assert "Email support" in EN_JS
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
        assert code in EN_JS
    for text in (
        "Copy YAML",
        "Recheck",
        "Pending configuration",
        "Ready",
        "Email support",
    ):
        assert text in EN_JS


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
    ):
        assert text in EN_JS
    for text in (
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
    assert "restart_unavailable" in EN_JS
    assert "restart_state_unavailable" in EN_JS
    assert "restart_failed" in EN_JS
    assert "scrollIntoView" in PANEL_JS


def test_m4a_support_center_and_diagnostics_contracts() -> None:
    """The support center keeps email actions and one admin export."""
    for text in (
        "Contact technical support",
        "Having trouble identifying your device?",
        "Write email",
        "Copy email",
        "Download diagnostics",
        "Preparing diagnostics...",
        "Diagnostics report downloaded.",
        "Only administrators can download diagnostics.",
    ):
        assert text in EN_JS
    for text in (
        'data-action="open-support"',
        'data-action="copy-email"',
        'data-action="download-diagnostics"',
        'data-role="support-title"',
        'data-role="email-copy-feedback"',
        "normalizeSupportEmail",
    ):
        assert text in PANEL_JS
    for code in (
        "diagnostics_failed",
        "diagnostics_invalid_response",
        "diagnostics_download_failed",
        "unauthorized",
    ):
        assert code in EN_JS
    assert "DIAGNOSTICS_COMMAND" in PANEL_JS
    assert "is_admin === true" in PANEL_JS

    support_start = PANEL_JS.index("  _supportViewHtml(status) {")
    support_end = PANEL_JS.index("  _tutorialHtml() {", support_start)
    support_section = PANEL_JS[support_start:support_end]
    assert support_section.count('data-action="download-diagnostics"') == 1
    assert "buildSupportMailto" in support_section
    assert 'data-action="recheck"' not in support_section
    assert "youtube" not in support_section.lower()
    assert "user manual" not in support_section.lower()
    assert "https://" not in support_section


def test_panel_copy_moved_to_english_catalog() -> None:
    """Panel and model keep no inline interface copy."""
    assert "const STRINGS" not in PANEL_JS
    assert "this._strings" in PANEL_JS
    assert "ERROR_MESSAGES" not in MODEL_JS
    assert "RESTART_ERROR_MESSAGES" not in MODEL_JS
    assert "DIAGNOSTICS_ERROR_MESSAGES" not in MODEL_JS
    translations = sorted(
        path.name
        for path in (FRONTEND / "translations").iterdir()
        if path.is_file()
    )
    assert translations == ["en.js"]


def test_i18n_framework_resolves_hass_language_with_fallback() -> None:
    """The panel resolves hass.language and falls back to English."""
    assert 'export const DEFAULT_LANGUAGE = "en";' in I18N_JS
    assert 'export const SUPPORTED_LANGUAGES = Object.freeze(["en"]);' in I18N_JS
    assert "export function resolveLanguageTag(hass)" in I18N_JS
    assert "export function normalizeLanguage(value)" in I18N_JS
    assert "export function createTranslator(" in I18N_JS
    assert "export { mergeCatalogs };" in I18N_JS
    assert "resolveLanguageTag" in PANEL_JS
    assert "normalizeLanguage" in PANEL_JS
    assert "createTranslator" in PANEL_JS
    assert "_syncLanguage(hass)" in PANEL_JS


def test_buttons_and_external_links_are_safe_by_markup() -> None:
    """Every button declares a type and external links use rel guards."""
    assert re.search(r'<button(?![^>]*\btype="button")', PANEL_JS) is None
    assert PANEL_JS.count('target="_blank"') == 1
    assert PANEL_JS.count('rel="noopener noreferrer"') == 1


def test_decorative_icons_and_live_regions_are_hidden_or_announced() -> None:
    """Decorative glyphs are hidden and status updates use ARIA regions."""
    for snippet in (
        '<span class="brand-mark" aria-hidden="true">',
        '<span class="step-number" aria-hidden="true">',
        '<span class="auto-dot" aria-hidden="true"></span>',
        '<span aria-hidden="true">✕</span>',
        'aria-live="polite"',
        'role="status"',
        'role="alert"',
        'aria-current="step"',
    ):
        assert snippet in PANEL_JS


def test_tutorial_modal_inerts_background_and_supports_keyboard() -> None:
    """The open tutorial hides background content and handles focus keys."""
    assert "this._headerHtml(status, true, modalOpen)" in PANEL_JS
    assert "<main${modalBackground}>" in PANEL_JS
    assert 'aria-hidden="true" inert' in PANEL_JS
    assert "_handleDialogKeydown(event, dialog)" in PANEL_JS
    assert '_returnFocusToTrigger = true;' in PANEL_JS
    assert "overflow-wrap: anywhere;" in PANEL_JS
