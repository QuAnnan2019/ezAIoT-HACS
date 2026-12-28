import assert from "node:assert/strict";
import test from "node:test";

const definitions = new Map();

class FakeShadowRoot {
  constructor() {
    this.innerHTML = "";
    this.activeElement = null;
  }

  querySelector() {
    return null;
  }

  querySelectorAll() {
    return [];
  }

  appendChild() {}
}

class FakeHTMLElement {
  attachShadow() {
    this._shadowRoot = new FakeShadowRoot();
    return this._shadowRoot;
  }

  get shadowRoot() {
    return this._shadowRoot;
  }
}

globalThis.HTMLElement = FakeHTMLElement;
globalThis.customElements = {
  define(name, constructor) {
    definitions.set(name, constructor);
  },
};

let activeIntervals = 0;
globalThis.window = {
  setInterval() {
    activeIntervals += 1;
    return activeIntervals;
  },
  clearInterval() {
    activeIntervals -= 1;
  },
  setTimeout() {
    return 0;
  },
  clearTimeout() {},
};
globalThis.document = {
  addEventListener() {},
  removeEventListener() {},
  visibilityState: "visible",
  createElement() {
    return {};
  },
};

await import(
  "../../custom_components/ezaiot/frontend/ezaiot-panel.js"
);
const EzaiotPanel = definitions.get("ezaiot-panel");

function basePayload(overrides = {}) {
  return {
    domain: "ezaiot",
    version: "0.1.0",
    state: "step2",
    error: null,
    steps: {
      release_quirks: "done",
      configure_yaml: "todo",
      restart: "todo",
      reconfigure: "todo",
    },
    yaml: {
      status: "missing",
      expected_path: "/config/zha_quirks/ezaiot/",
    },
    quirks: {
      directory: "ready",
      installed_version: "1.2.0",
      source_status: "ok",
    },
    devices: [
      {
        device_id: "secret-device-id",
        name: "Living room valve",
        manufacturer: "Rti-Tek",
        model: "STHZB",
        entity_count: 35,
        status: "pending",
      },
    ],
    links: {
      support_email: "support@ezaiot.com",
      amazon_url: null,
    },
    ...overrides,
  };
}

function device(overrides = {}) {
  return {
    device_id: "secret-device-id",
    name: "Living room valve",
    manufacturer: "Rti-Tek",
    model: "STHZB",
    entity_count: 35,
    status: "pending",
    ...overrides,
  };
}

test("panel registers the expected custom element", () => {
  assert.equal(typeof EzaiotPanel, "function");
});

test("new panel shows loading until hass arrives", () => {
  const panel = new EzaiotPanel();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Loading integration status..."));
  assert.equal(html.includes("Unable to load ezAIoT status"), false);
});

test("step 2 renders YAML guidance, one recheck and pending devices", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () =>
      basePayload({
        devices: [
          device({
            name: '<img src=x onerror="alert(1)">',
          }),
        ],
      }),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Add the ZHA configuration to configuration.yaml"));
  assert.ok(
    html.includes("zha:\n  custom_quirks_path: /config/zha_quirks/ezaiot/"),
  );
  assert.ok(html.includes("How to edit configuration.yaml?"));
  assert.ok(html.includes("Checking automatically"));
  assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
  assert.ok(html.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"));
  assert.equal(html.includes("<img src=x"), false);
  assert.equal(html.includes("secret-device-id"), false);
  assert.ok(html.includes("Pending configuration"));
  assert.equal(html.includes('data-action="restart"'), false);
  assert.equal(html.includes('data-action="open-device"'), false);
});

test("scenario A shows the guided empty state and no device cards", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () =>
      basePayload({
        state: "scenario_a",
        steps: {
          release_quirks: "done",
          configure_yaml: "todo",
          restart: "todo",
          reconfigure: "todo",
        },
        devices: [],
      }),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Ready to pair an ezAIoT device"));
  assert.ok(html.includes("Already have a device?"));
  assert.ok(html.includes("No device yet?"));
  assert.ok(html.includes("View compatible products on Amazon"));
  assert.ok(html.includes('target="_blank"'));
  assert.ok(html.includes('rel="noopener noreferrer"'));
  assert.ok(html.includes('data-role="amazon-link"'));
  assert.equal(html.includes('class="device-card"'), false);
  assert.equal(html.includes("Pair device"), false);
  assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
});

test("error state maps the backend error and keeps devices read-only", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () =>
      basePayload({
        state: "error",
        error: "quirk_source_not_configured",
        steps: {
          release_quirks: "error",
          configure_yaml: "todo",
          restart: "todo",
          reconfigure: "todo",
        },
        quirks: {
          directory: "ready",
          installed_version: null,
          source_status: "not_configured",
        },
      }),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Quirk files are not ready"));
  assert.ok(html.includes("The Quirk source is not configured yet"));
  assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
  assert.ok(html.includes("Pending configuration"));
  assert.equal(html.includes('data-action="restart"'), false);
  assert.equal(html.includes('data-action="open-device"'), false);
});

test("step 3 and step 4 placeholders expose no fake actions", async () => {
  for (const state of ["step3", "step4"]) {
    const panel = new EzaiotPanel();
    panel._hass = {
      connected: true,
      callWS: async () => basePayload({ state }),
    };
    await panel._loadStatus();
    const html = panel.shadowRoot.innerHTML;
    assert.ok(html.includes("future update"));
    assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
    assert.equal(html.includes('data-action="restart"'), false);
    assert.equal(html.includes('data-action="open-device"'), false);
    assert.equal(html.includes('data-action="reconfigure"'), false);
  }
});

test("recheck calls ezaiot/recheck after the initial status load", async () => {
  const calls = [];
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async ({ type }) => {
      calls.push(type);
      return basePayload();
    },
  };

  await panel._loadStatus();
  await panel._recheck();

  assert.deepEqual(calls, ["ezaiot/status", "ezaiot/recheck"]);
  assert.equal(panel._rechecking, false);
});

test("status load failure renders an error screen with retry", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () => {
      throw new Error("boom");
    },
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Unable to load ezAIoT status"));
  assert.ok(html.includes('data-action="retry"'));
  assert.equal(html.includes("Add the ZHA configuration"), false);
});

test("a disconnected hass renders the connection-lost screen", () => {
  const panel = new EzaiotPanel();
  panel.hass = { connected: false };
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Connection to Home Assistant lost"));
  assert.ok(html.includes('data-action="retry"'));
});

test("invalid status payloads render an error instead of stale guidance", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () => ({ state: "mystery" }),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Unable to load ezAIoT status"));
  assert.ok(html.includes("unexpected status response"));
});

test("tutorial dialog renders four steps and closes back to the guide", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () => basePayload(),
  };
  await panel._loadStatus();
  panel._tutorialOpen = true;
  panel._render();

  const dialogHtml = panel.shadowRoot.innerHTML;
  assert.ok(dialogHtml.includes('role="dialog"'));
  assert.ok(dialogHtml.includes('aria-modal="true"'));
  assert.ok(dialogHtml.includes('aria-labelledby="ezaiot-tutorial-title"'));
  assert.ok(dialogHtml.includes("How to edit configuration.yaml"));
  assert.ok(dialogHtml.includes("Open an editor"));
  assert.ok(dialogHtml.includes("/config/configuration.yaml"));
  assert.ok(dialogHtml.includes("Add the ZHA configuration"));
  assert.ok(dialogHtml.includes("Save, restart, and recheck"));
  assert.ok(dialogHtml.includes("Do not use tabs."));
  assert.ok(dialogHtml.includes("Use 2 spaces for indentation."));
  assert.ok(dialogHtml.includes("data-copy-feedback"));

  panel._closeTutorial();
  const afterClose = panel.shadowRoot.innerHTML;
  assert.equal(afterClose.includes('role="dialog"'), false);
  assert.ok(afterClose.includes("Add the ZHA configuration to configuration.yaml"));
});

test("polling timer starts once on connect and stops on disconnect", () => {
  const panel = new EzaiotPanel();
  const before = activeIntervals;
  panel.connectedCallback();
  panel.connectedCallback();
  assert.equal(activeIntervals, before + 1);
  panel.disconnectedCallback();
  panel.disconnectedCallback();
  assert.equal(activeIntervals, before);
});
