class EzaiotPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._loadStatus();
  }

  connectedCallback() {
    this.attachShadow({ mode: "open" });
    this._render();
  }

  async _loadStatus(force = false) {
    if (!this._hass || this._loading) return;
    if (!force && Date.now() - (this._lastRefresh || 0) < 30000) return;

    this._loading = true;
    this._lastRefresh = Date.now();
    this._render();
    try {
      this._status = await this._hass.callWS({ type: "ezaiot/status" });
      if (this._setupStep === undefined) {
        this._restoreSetupDismissal();
        if (!this._setupDismissed) {
          this._setupStep = this._firstIncompleteSetupStep();
        }
      }
      this._error = null;
    } catch (error) {
      this._error = "Unable to load local ezAIoT status.";
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _escape(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  async _runReleaseAction(type, confirmation) {
    if (!this._hass || this._releaseAction) return;
    if (confirmation && !window.confirm(confirmation)) return;

    this._releaseAction = type;
    this._render();
    try {
      await this._hass.callWS({ type });
      await this._loadStatus(true);
    } catch (error) {
      this._error = "Unable to complete the test Release action.";
    } finally {
      this._releaseAction = null;
      this._render();
    }
  }

  async _downloadDiagnostics() {
    if (!this._hass || this._diagnosticsAction) return;

    this._diagnosticsAction = true;
    this._render();
    try {
      const diagnostics = await this._hass.callWS({
        type: "ezaiot/download_diagnostics",
      });
      const blob = new Blob([JSON.stringify(diagnostics, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "ezaiot-diagnostics.json";
      link.click();
      URL.revokeObjectURL(url);
      this._error = null;
    } catch (error) {
      this._error = "Unable to download local ezAIoT diagnostics.";
    } finally {
      this._diagnosticsAction = false;
      this._render();
    }
  }

  async _createManagedDirectory() {
    if (!this._hass || this._directoryAction) return;

    this._directoryAction = true;
    this._render();
    try {
      await this._hass.callWS({ type: "ezaiot/create_managed_directory" });
      await this._loadStatus(true);
    } catch (error) {
      this._error = "Unable to create the managed Quirk directory.";
    } finally {
      this._directoryAction = false;
      this._render();
    }
  }

  async _copyYamlConfiguration() {
    const yaml = "zha:\n  custom_quirks_path: /config/zha_quirks/ezaiot/";
    try {
      await navigator.clipboard.writeText(yaml);
      this._error = null;
    } catch (error) {
      this._error = "Unable to copy the ZHA configuration.";
    }
    this._render();
  }

  async _dismissCompletion() {
    if (!this._hass) return;
    await this._hass.callWS({ type: "ezaiot/dismiss_completion" });
    await this._loadStatus(true);
  }

  _guidanceStep(guidance) {
    if (!guidance?.actionable) return null;

    const yaml = "zha:\n  custom_quirks_path: /config/zha_quirks/ezaiot/";
    if (guidance.code === "pair_device") {
      return {
        number: 1,
        label: "Step 1 of 3",
        title: "Configure the ZHA Quirk path",
        message: "Add this to configuration.yaml. ezAIoT never changes this file for you.",
        detail: "Restart Home Assistant after saving, then return here to continue.",
        yaml,
      };
    }
    if (guidance.code === "install_release") {
      return {
        number: 3,
        label: "Step 3 of 3",
        title: "Check and install the approved Quirk",
        message: "Use the approved Release controls after the ZHA path is configured and Home Assistant has restarted.",
        detail: "Installation requires administrator confirmation and one further Home Assistant restart. Reconfigure or re-pair when guidance asks you to.",
      };
    }
    if (guidance.code === "restart_home_assistant") {
      return {
        number: 2,
        label: "Step 2 of 3",
        title: "Restart Home Assistant",
        message: "Restart Home Assistant to load the installed managed Quirk.",
        detail: "After restart, return here to confirm that the supported device is active.",
      };
    }
    return null;
  }

  _dismissGuidance() {
    this._guidanceDismissed = true;
    this._render();
  }

  _resumeGuidance() {
    this._guidanceDismissed = false;
    this._render();
  }

  _firstIncompleteSetupStep() {
    const prerequisites = this._status?.quirk_prerequisites;
    if (prerequisites?.directory === "missing") return 0;
    if (prerequisites?.yaml !== "configured") return 1;
    return 2;
  }

  _setupDismissalStorageKey() {
    const userId = this._hass?.user?.id;
    return userId ? `ezaiot.setup-dismissed.v1.${userId}` : null;
  }

  _restoreSetupDismissal() {
    const key = this._setupDismissalStorageKey();
    if (!key) return;

    try {
      this._setupDismissed = window.localStorage.getItem(key) === "true";
    } catch (_) {
      // Browser privacy settings must not block the local panel.
    }
  }

  _storeSetupDismissal(dismissed) {
    const key = this._setupDismissalStorageKey();
    if (!key) return;

    try {
      if (dismissed) {
        window.localStorage.setItem(key, "true");
      } else {
        window.localStorage.removeItem(key);
      }
    } catch (_) {
      // Browser privacy settings must not block the local panel.
    }
  }

  _resumeSetup() {
    this._setupDismissed = false;
    this._storeSetupDismissal(false);
    this._setupStep = this._firstIncompleteSetupStep();
    this._render();
  }

  _dismissSetup() {
    this._setupDismissed = true;
    this._storeSetupDismissal(true);
    this._setupStep = null;
    this._render();
  }

  _previousSetupStep() {
    if (this._setupStep > 0) this._setupStep -= 1;
    this._render();
  }

  _nextSetupStep() {
    if (this._setupStep < 2) {
      this._setupStep += 1;
    } else {
      this._dismissSetup();
      return;
    }
    this._render();
  }

  _renderSetupDialog(prerequisites, guidanceStep, isAdmin) {
    const navigation = (step, nextLabel) => `
      <div class="setup-navigation">
        ${step > 0 ? '<button data-setup-previous="true">Previous</button>' : ""}
        <div class="setup-navigation__end">
          <button class="primary" data-setup-next="true">${nextLabel}</button>
          <button data-dismiss-setup="true">Later</button>
        </div>
      </div>`;

    if (this._setupStep === 0) {
      return `<div class="dialog-backdrop" role="dialog" aria-modal="true" aria-label="Create managed Quirk directory"><div class="dialog setup-dialog"><p class="setup-step">Step 1 of 3</p><h2>Create the managed Quirk directory</h2><p>ezAIoT needs an empty directory at <code>/config/zha_quirks/ezaiot/</code> before it can install a managed Quirk. Existing directories and files are never changed.</p><p class="muted" style="margin-top:12px">Creating it does not modify your ZHA configuration.</p><div class="setup-actions">${isAdmin ? `<button class="primary" data-create-directory="true" ${this._directoryAction ? "disabled" : ""}>Create directory</button>` : "<button disabled>Administrator required</button>"}</div>${navigation(0, "Next")}</div></div>`;
    }

    if (this._setupStep === 1) {
      return `<div class="dialog-backdrop" role="dialog" aria-modal="true" aria-label="Configure ZHA Quirk path"><div class="dialog setup-dialog"><p class="setup-step">Step 2 of 3</p><h2>Configure the ZHA Quirk path</h2><p>Add this to configuration.yaml, then save it. ezAIoT never changes this file for you.</p><pre>${this._escape("zha:\n  custom_quirks_path: /config/zha_quirks/ezaiot/")}</pre><p class="muted">Restart Home Assistant after saving. Use Recheck after you have updated the configuration.</p><div class="setup-actions"><button data-copy-yaml="true">Copy configuration</button><button data-recheck-prerequisites="true">Recheck</button></div>${navigation(1, "Next")}</div></div>`;
    }

    const title = guidanceStep?.title || "Check and install the approved Quirk";
    const message = guidanceStep?.message || "Check the approved Release, then install it after the directory and ZHA path are ready.";
    const detail = guidanceStep?.detail || "Home Assistant must be restarted after installation so ZHA can load the Quirk.";
    return `<div class="dialog-backdrop" role="dialog" aria-modal="true" aria-label="Install approved Quirk"><div class="dialog setup-dialog"><p class="setup-step">Step 3 of 3</p><h2>${this._escape(title)}</h2><p>${this._escape(message)}</p><p class="muted" style="margin-top:12px">${this._escape(detail)}</p>${navigation(2, "Finish")}</div></div>`;
  }

  _render() {
    if (!this.shadowRoot) return;

    const status = this._status;
    const release = status?.update_source;
    const prerequisites = status?.quirk_prerequisites;
    const guidance = status?.guidance;
    const support = status?.support;
    const onboarding = status?.onboarding;
    const guidanceStep = this._guidanceStep(guidance);
    const isAdmin = this._hass?.user?.is_admin === true;
    const showSetupDialog = Number.isInteger(this._setupStep);
    const showGuidance = Boolean(
      guidanceStep && !this._guidanceDismissed && !showSetupDialog
        && prerequisites?.installable === true,
    );
    const showContinueSetup = Boolean(
      prerequisites && !prerequisites.installable && !showSetupDialog,
    );
    const actionInProgress = Boolean(this._releaseAction);
    const hasBackup = Boolean(release?.backup_version);
    const canInstall = prerequisites?.installable === true
      && release?.state === "update_available";
    const releaseNotes = this._escape(release?.release_notes);
    const deviceContent = !status
      ? "<p class=\"muted\">Loading local compatibility status...</p>"
      : status.records.length === 0
        ? "<p class=\"muted\">No matching Rti-Tek eTRV-ZB01 devices were found in ZHA.</p>"
        : status.records.map((record) => `
          <li>
            <strong>${record.manufacturer} ${record.model}</strong>
            <span>Supported device ${record.ordinal} · ${record.entity_count} entities</span>
          </li>
        `).join("");

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; background: var(--primary-background-color); color: var(--primary-text-color); min-height: 100%; }
        main { max-width: 1120px; margin: 0 auto; padding: 32px 24px 56px; }
        header { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; margin-bottom: 28px; }
        h1 { font-size: 30px; font-weight: 500; margin: 0 0 8px; }
        h2 { font-size: 18px; margin: 0 0 16px; }
        p { margin: 0; line-height: 1.55; }
        .subtitle, .muted, li span { color: var(--secondary-text-color); }
        .refresh { border: 0; background: var(--secondary-background-color); color: var(--primary-text-color); border-radius: 50%; height: 40px; width: 40px; font-size: 21px; cursor: pointer; }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }
        section { border: 1px solid var(--divider-color); border-radius: 8px; padding: 22px; background: var(--card-background-color, var(--primary-background-color)); }
        .metric { font-size: 48px; font-weight: 500; line-height: 1; margin-bottom: 10px; }
        .state { color: var(--success-color, #1b873f); }
        .warning { color: var(--warning-color, #b26a00); }
        .test-mode { color: var(--error-color); font-weight: 600; margin-bottom: 8px; }
        .release-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px; }
        .release-actions button, .setup-actions button, .setup-navigation button { border: 1px solid var(--primary-color); border-radius: 4px; background: transparent; color: var(--primary-color); min-height: 36px; padding: 0 14px; cursor: pointer; }
        .release-actions button.primary, .setup-actions button.primary, .setup-navigation button.primary { background: var(--primary-color); color: var(--text-primary-color, white); }
        .release-actions button:disabled, .setup-actions button:disabled, .setup-navigation button:disabled { cursor: default; opacity: 0.5; }
        ul { list-style: none; margin: 0; padding: 0; }
        li { border-top: 1px solid var(--divider-color); display: flex; flex-direction: column; gap: 5px; padding: 14px 0; }
        li:first-child { border-top: 0; padding-top: 0; }
        .wide { grid-column: 1 / -1; }
        a { color: var(--primary-color); text-decoration: none; }
        .error { color: var(--error-color); margin-top: 12px; }
        .dialog-backdrop { align-items: center; background: color-mix(in srgb, #000 45%, transparent); display: flex; inset: 0; justify-content: center; padding: 20px; position: fixed; z-index: 10; }
        .dialog { background: var(--card-background-color, var(--primary-background-color)); border-radius: 8px; max-width: 520px; padding: 24px; width: 100%; }
        .setup-step { color: var(--secondary-text-color); font-size: 14px; margin-bottom: 8px; }
        .setup-dialog pre { background: var(--secondary-background-color); border: 1px solid var(--divider-color); margin: 18px 0; overflow-x: auto; padding: 12px; white-space: pre; }
        .setup-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 20px; }
        .setup-navigation { align-items: center; display: flex; justify-content: space-between; margin-top: 20px; }
        .setup-navigation__end { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
        @media (max-width: 420px) { .setup-navigation { align-items: stretch; flex-direction: column; gap: 8px; } .setup-navigation__end { justify-content: stretch; } }
      </style>
      <main>
        <header>
          <div>
            <h1>ezAIoT</h1>
            <p class="subtitle">Local device compatibility, guidance, and support.</p>
          </div>
          <div class="release-actions" style="margin-top:0">
            ${showContinueSetup ? "<button data-resume-setup=\"true\">Continue setup</button>" : ""}
            <button class="refresh" title="Refresh" aria-label="Refresh local status">↻</button>
          </div>
        </header>
        <div class="grid">
          <section>
            <h2>Supported devices</h2>
            <div class="metric">${status ? status.supported_count : "—"}</div>
            <p class="${status && status.supported_count > 0 ? "state" : "muted"}">${status && status.supported_count > 0 ? "Exact-match ZHA devices found" : "Rti-Tek eTRV-ZB01 exact matches only"}</p>
          </section>
          <section>
            <h2>Approved Quirk Release</h2>
            <p class="${release?.state === "update_available" ? "state" : "warning"}">${this._escape(release?.message || "Loading test Release status...")}</p>
            ${release?.test_mode ? "<p class=\"test-mode\">Unsigned test mode</p>" : ""}
            ${release?.available_version ? `<p class="muted">Installed: ${this._escape(release.installed_version || "none")} · Available: ${this._escape(release.available_version)}</p>` : ""}
            ${releaseNotes ? `<p class="muted" style="margin-top:12px">${releaseNotes}</p>` : ""}
            ${release?.restart_required ? "<p class=\"warning\" style=\"margin-top:12px\">Restart Home Assistant after deployment to load the Quirk.</p>" : ""}
            ${prerequisites && !prerequisites.installable ? "<p class=\"warning\" style=\"margin-top:12px\">Complete the directory and ZHA configuration checks before installing a Quirk.</p>" : ""}
            ${isAdmin ? `
              <div class="release-actions">
                <button data-release-action="ezaiot/check_release" ${actionInProgress ? "disabled" : ""}>Check approved Release</button>
                <button class="primary" data-release-action="ezaiot/install_release" ${!canInstall || actionInProgress ? "disabled" : ""}>Install approved Quirk</button>
                <button data-release-action="ezaiot/rollback_release" ${!hasBackup || actionInProgress ? "disabled" : ""}>Rollback</button>
              </div>` : ""}
          </section>
          <section class="wide">
            <h2>Compatibility</h2>
            <ul>${deviceContent}</ul>
          </section>
          <section class="wide">
            <h2>Diagnostics and help</h2>
            <p>Download the same redacted diagnostics used by Home Assistant before requesting support.</p>
            ${isAdmin ? `
              <div class="release-actions">
                <button data-diagnostics-action="download" ${this._diagnosticsAction ? "disabled" : ""}>Download ZHA diagnostics</button>
              </div>` : ""}
            <h2 style="margin-top:24px">Technical support</h2>
            <p><a href="mailto:${this._escape(support?.email || "support@ezaiot.com")}">${this._escape(support?.email || "support@ezaiot.com")}</a></p>
            ${support?.documentation_url ? `<p style="margin-top:12px"><a href="${this._escape(support.documentation_url)}" target="_blank" rel="noreferrer">Documentation</a></p>` : ""}
            <p class="muted" style="margin-top:12px">Tutorial and review links will appear here when configured.</p>
          </section>
        </div>
        ${showGuidance ? `<div class="dialog-backdrop" role="dialog" aria-modal="true" aria-label="Guided setup"><div class="dialog setup-dialog"><p class="setup-step">${guidanceStep.label}</p><h2>${this._escape(guidanceStep.title)}</h2><p>${this._escape(guidanceStep.message)}</p>${guidanceStep.yaml ? `<pre>${this._escape(guidanceStep.yaml)}</pre>` : ""}<p class="muted" style="margin-top:12px">${this._escape(guidanceStep.detail)}</p><div class="release-actions"><button data-dismiss-guidance="true">Later</button></div></div></div>` : ""}
        ${showSetupDialog ? this._renderSetupDialog(prerequisites, guidanceStep, isAdmin) : ""}
        ${onboarding?.show_completion && !showSetupDialog ? `<div class="dialog-backdrop" role="dialog" aria-modal="true" aria-label="Setup complete"><div class="dialog"><h2>Setup complete</h2><p>The managed Quirk is active for a supported ZHA device.</p><p class="muted" style="margin-top:12px">Use Download ZHA diagnostics or Technical support if you need help. The review page is not available yet.</p><div class="release-actions"><button class="primary" data-dismiss-completion="true">Continue</button><button disabled>Review page coming soon</button></div></div></div>` : ""}
        ${this._error ? `<p class="error">${this._error}</p>` : ""}
      </main>
    `;
    this.shadowRoot.querySelector(".refresh")?.addEventListener("click", () => this._loadStatus(true));
    this.shadowRoot.querySelector("[data-dismiss-guidance]")?.addEventListener(
      "click",
      () => this._dismissGuidance(),
    );
    this.shadowRoot.querySelector("[data-resume-guidance]")?.addEventListener(
      "click",
      () => this._resumeGuidance(),
    );
    this.shadowRoot.querySelector("[data-resume-setup]")?.addEventListener(
      "click",
      () => this._resumeSetup(),
    );
    this.shadowRoot.querySelectorAll("[data-release-action]").forEach((button) => {
      button.addEventListener("click", () => {
        const type = button.dataset.releaseAction;
        const confirmation = type === "ezaiot/check_release"
          ? "Check the fixed approved Release source? No files will be changed during this check."
          : type === "ezaiot/install_release"
          ? "Install this approved Quirk Release? Only managed files in /config/zha_quirks/ezaiot/ will be replaced and one backup retained. Home Assistant must be restarted afterwards."
          : type === "ezaiot/rollback_release"
            ? "Restore the previous unsigned test Release? Home Assistant must be restarted afterwards."
            : null;
        this._runReleaseAction(type, confirmation);
      });
    });
    this.shadowRoot.querySelector("[data-diagnostics-action]")?.addEventListener(
      "click",
      () => this._downloadDiagnostics(),
    );
    this.shadowRoot.querySelector("[data-dismiss-completion]")?.addEventListener(
      "click",
      () => this._dismissCompletion(),
    );
    this.shadowRoot.querySelector("[data-create-directory]")?.addEventListener(
      "click",
      () => this._createManagedDirectory(),
    );
    this.shadowRoot.querySelector("[data-dismiss-setup]")?.addEventListener(
      "click",
      () => this._dismissSetup(),
    );
    this.shadowRoot.querySelector("[data-setup-previous]")?.addEventListener(
      "click",
      () => this._previousSetupStep(),
    );
    this.shadowRoot.querySelector("[data-setup-next]")?.addEventListener(
      "click",
      () => this._nextSetupStep(),
    );
    this.shadowRoot.querySelector("[data-copy-yaml]")?.addEventListener(
      "click",
      () => this._copyYamlConfiguration(),
    );
    this.shadowRoot.querySelector("[data-recheck-prerequisites]")?.addEventListener(
      "click",
      () => this._loadStatus(true),
    );
  }
}

customElements.define("ezaiot-panel", EzaiotPanel);
