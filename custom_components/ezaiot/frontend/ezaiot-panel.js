const STATUS_COMMAND = "ezaiot/status";

const STYLES = `
  :host {
    display: block;
    min-height: 100%;
    background: var(--primary-background-color);
    color: var(--primary-text-color);
  }
  main {
    margin: 0 auto;
    max-width: 960px;
    padding: 32px 24px 48px;
  }
  h1 {
    font-size: 28px;
    font-weight: 500;
    margin: 0 0 6px;
  }
  h2 {
    font-size: 18px;
    font-weight: 500;
    margin: 0 0 12px;
  }
  p {
    line-height: 1.55;
    margin: 0 0 12px;
  }
  .subtitle,
  .muted {
    color: var(--secondary-text-color);
  }
  section {
    background: var(--card-background-color, var(--primary-background-color));
    border: 1px solid var(--divider-color);
    border-radius: 8px;
    padding: 20px;
  }
  .error {
    color: var(--error-color);
  }
  button {
    background: var(--primary-color);
    border: 0;
    border-radius: 4px;
    color: var(--text-primary-color, #fff);
    cursor: pointer;
    font: inherit;
    min-height: 36px;
    padding: 0 16px;
  }
  button:disabled {
    cursor: default;
    opacity: 0.5;
  }
`;

class EzaiotPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._status = null;
    this._error = null;
    this._loading = false;
    this._render();
  }

  set hass(hass) {
    const isFirst = this._hass === null;
    this._hass = hass;
    if (isFirst) {
      this._loadStatus();
    }
  }

  async _loadStatus() {
    if (!this._hass || this._loading) {
      return;
    }
    this._loading = true;
    this._error = null;
    this._render();
    try {
      this._status = await this._hass.callWS({ type: STATUS_COMMAND });
    } catch (error) {
      this._status = null;
      this._error = "Unable to load ezAIoT status.";
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _statusText() {
    if (this._loading && !this._status) {
      return "Loading integration status...";
    }
    if (!this._status) {
      return "Status is not available yet.";
    }
    return (
      `Integration ${this._status.domain} ${this._status.version} is connected. ` +
      "The setup guide will appear here in a future update."
    );
  }

  _render() {
    this.shadowRoot.innerHTML = `
      <style>${STYLES}</style>
      <main>
        <h1>ezAIoT</h1>
        <p class="subtitle">Home Assistant integration</p>
        <section>
          <h2>Setup guide</h2>
          <p class="muted" data-role="status" aria-live="polite"></p>
          <p class="error" data-role="error" hidden></p>
          <button type="button" data-role="refresh" ${this._loading ? "disabled" : ""}>
            Refresh
          </button>
        </section>
      </main>
    `;
    this.shadowRoot.querySelector('[data-role="status"]').textContent =
      this._statusText();
    const errorElement = this.shadowRoot.querySelector('[data-role="error"]');
    if (this._error) {
      errorElement.textContent = this._error;
      errorElement.hidden = false;
    }
    this.shadowRoot
      .querySelector('[data-role="refresh"]')
      .addEventListener("click", () => {
        this._loadStatus();
      });
  }
}

customElements.define("ezaiot-panel", EzaiotPanel);
