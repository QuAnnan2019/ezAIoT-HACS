"""Static contracts for the local-only ezAIoT panel module."""

import subprocess
from pathlib import Path

PANEL_MODULE = (
    Path(__file__).parents[1]
    / "custom_components"
    / "ezaiot"
    / "frontend"
    / "ezaiot-panel.js"
)


def test_panel_uses_only_local_websocket_commands() -> None:
    """The frontend must not fetch or reference external release sources."""
    source = PANEL_MODULE.read_text(encoding="utf-8")

    assert 'type: "ezaiot/status"' in source
    assert 'data-release-action="ezaiot/check_release"' in source
    assert 'data-release-action="ezaiot/install_release"' in source
    assert 'data-release-action="ezaiot/rollback_release"' in source
    assert 'type: "ezaiot/download_diagnostics"' in source
    assert "new Blob(" in source
    assert "URL.createObjectURL" in source
    assert "ezaiot-diagnostics.json" in source
    assert ".callWS(" in source
    assert "fetch(" not in source
    assert "github.com" not in source.lower()
    assert "raw.githubusercontent.com" not in source.lower()


def test_panel_renders_unsigned_test_release_controls() -> None:
    """The panel must expose safe controls and recoverable setup guidance."""
    source = PANEL_MODULE.read_text(encoding="utf-8")

    assert "data-dismiss-guidance" in source
    assert "data-resume-guidance" in source
    assert "Continue setup" in source
    assert "Step 1 of 3" in source
    assert "Step 2 of 3" in source
    assert "Step 3 of 3" in source
    assert "<h2>Guided Quirk setup</h2>" not in source
    assert "Check approved Release" in source
    assert "Install approved Quirk" in source
    assert "Unsigned test mode" in source
    assert "Install this approved Quirk Release?" in source
    assert "Restore the previous unsigned test Release?" in source
    assert "custom_quirks_path: /config/zha_quirks/ezaiot/" in source
    assert "Reconfigure or re-pair" in source
    assert "Technical support" in source
    assert "Download ZHA diagnostics" in source
    assert "Setup complete" in source
    assert "ezaiot/dismiss_completion" in source
    assert 'class="setup-actions"' in source
    assert 'class="setup-navigation"' in source
    assert 'navigation(0, "Next")' in source
    assert 'navigation(2, "Finish")' in source
    assert 'customElements.define("ezaiot-panel", EzaiotPanel)' in source


def test_resume_setup_restarts_at_the_first_incomplete_prerequisite() -> None:
    """Later must not make a missing managed directory unreachable."""
    script = f"""
      globalThis.HTMLElement = class {{}};
      globalThis.customElements = {{ define() {{}} }};
      const source = {PANEL_MODULE.read_text(encoding="utf-8")!r}
        + "\\nglobalThis.PanelUnderTest = EzaiotPanel;";
      eval(source);
      const panel = new globalThis.PanelUnderTest();
      panel._status = {{
        quirk_prerequisites: {{ directory: "missing", yaml: "mismatch" }},
      }};
      panel._setupDismissed = true;
      panel._resumeSetup();
      if (panel._setupStep !== 0) {{
        throw new Error(`expected directory step, got ${{panel._setupStep}}`);
      }}
      panel._nextSetupStep();
      if (panel._setupStep !== 1) {{
        throw new Error(`expected YAML step, got ${{panel._setupStep}}`);
      }}
      panel._previousSetupStep();
      if (panel._setupStep !== 0) {{
        throw new Error(`expected directory step after Previous, got ${{panel._setupStep}}`);
      }}
      panel._nextSetupStep();
      panel._nextSetupStep();
      panel._nextSetupStep();
      if (panel._setupStep !== null || !panel._setupDismissed) {{
        throw new Error("expected Finish to close the setup guide");
      }}
    """

    subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)


def test_setup_dismissal_survives_a_new_panel_instance() -> None:
    """Later must not reopen the setup modal after the panel reloads."""
    script = f"""
      globalThis.HTMLElement = class {{}};
      globalThis.customElements = {{ define() {{}} }};
      const values = new Map();
      globalThis.window = {{
        localStorage: {{
          getItem: (key) => values.get(key) ?? null,
          setItem: (key, value) => values.set(key, value),
          removeItem: (key) => values.delete(key),
        }},
      }};
      const source = {PANEL_MODULE.read_text(encoding="utf-8")!r}
        + "\\nglobalThis.PanelUnderTest = EzaiotPanel;";
      eval(source);
      (async () => {{
        const status = {{
          quirk_prerequisites: {{ directory: "missing", yaml: "mismatch" }},
        }};
        const hass = {{
          user: {{ id: "user-1" }},
          callWS: async () => status,
        }};
        const first = new globalThis.PanelUnderTest();
        first._hass = hass;
        await first._loadStatus();
        if (first._setupStep !== 0) {{
          throw new Error("initial setup was not shown");
        }}
        first._dismissSetup();

        const reloaded = new globalThis.PanelUnderTest();
        reloaded._hass = hass;
        await reloaded._loadStatus();
        if (reloaded._setupDismissed !== true || reloaded._setupStep !== undefined) {{
          throw new Error("dismissal was not restored during status load");
        }}
        reloaded._resumeSetup();
        if (reloaded._setupStep !== 0) {{
          throw new Error("resume did not start at directory");
        }}
        if (values.size !== 0) {{
          throw new Error("resume did not clear dismissal");
        }}
      }})().catch((error) => {{
        console.error(error);
        process.exitCode = 1;
      }});
    """

    subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)


def test_options_guidance_mentions_the_required_zha_path() -> None:
    """Both shipped Options translations explain the manual prerequisite."""
    english = Path("custom_components/ezaiot/strings.json").read_text(encoding="utf-8")
    chinese = Path(
        "custom_components/ezaiot/translations/zh-Hans.json"
    ).read_text(encoding="utf-8")

    assert "custom_quirks_path: /config/zha_quirks/ezaiot/" in english
    assert "custom_quirks_path: /config/zha_quirks/ezaiot/" in chinese
