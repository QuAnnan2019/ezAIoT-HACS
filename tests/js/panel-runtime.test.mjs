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
    restart: {
      requested: false,
      requested_at: null,
      last_restart_at: null,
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

function step3Payload(overrides = {}) {
  return basePayload({
    state: "step3",
    steps: {
      release_quirks: "done",
      configure_yaml: "done",
      restart: "todo",
      reconfigure: "todo",
    },
    yaml: {
      status: "configured",
      expected_path: "/config/zha_quirks/ezaiot/",
    },
    ...overrides,
  });
}

function step4Payload(overrides = {}) {
  return basePayload({
    state: "step4",
    steps: {
      release_quirks: "done",
      configure_yaml: "done",
      restart: "done",
      reconfigure: "todo",
    },
    yaml: {
      status: "configured",
      expected_path: "/config/zha_quirks/ezaiot/",
    },
    devices: [
      device({ device_id: "abc-123", status: "ready" }),
    ],
    ...overrides,
  });
}

function adminHass(callWS) {
  return {
    connected: true,
    user: { is_admin: true },
    callWS,
  };
}

test("step 3 shows an administrator restart action", async () => {
  const panel = new EzaiotPanel();
  panel._hass = adminHass(async () => step3Payload());

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes('data-action="restart"'));
  assert.ok(html.includes("Restart Home Assistant"));
  assert.ok(html.includes("Only Home Assistant Core will restart"));
  assert.equal(html.includes("future update"), false);
  assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
});

test("step 3 hides restart control from non-administrators", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    user: { is_admin: false },
    callWS: async () => step3Payload(),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.equal(html.includes('data-action="restart"'), false);
  assert.ok(html.includes("Only administrators can restart Home Assistant"));
  assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
});

test("restart shows waiting state and recovers after reconnect", async () => {
  const calls = [];
  const restartResponse = {
    restart: {
      requested: true,
      requested_at: "2026-12-28T04:00:00+00:00",
      last_restart_at: null,
    },
  };
  const panel = new EzaiotPanel();
  panel._hass = adminHass(async ({ type }) => {
    calls.push(type);
    if (type === "ezaiot/restart") {
      return restartResponse;
    }
    return step3Payload();
  });

  await panel._loadStatus();
  await panel._restartHomeAssistant();

  assert.deepEqual(calls, ["ezaiot/status", "ezaiot/restart"]);
  assert.equal(panel._restarting, true);
  assert.ok(panel.shadowRoot.innerHTML.includes("Restarting Home Assistant..."));

  panel.hass = { connected: false, user: { is_admin: true } };
  const waitingHtml = panel.shadowRoot.innerHTML;
  assert.ok(waitingHtml.includes("Restarting Home Assistant"));
  assert.ok(waitingHtml.includes("Waiting for Home Assistant to come back"));
  assert.equal(waitingHtml.includes('data-action="retry"'), false);

  panel.hass = adminHass(async ({ type }) => {
    calls.push(type);
    return step4Payload({
      restart: {
        requested: false,
        requested_at: null,
        last_restart_at: "2026-12-28T04:00:00+00:00",
      },
    });
  });
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(panel._restarting, false);
  const html = panel.shadowRoot.innerHTML;
  assert.ok(html.includes("Go to devices"));
  assert.ok(html.includes("Reconfigure →"));
  assert.equal(calls.at(-1), "ezaiot/status");
});

test("restart failure is shown and allows another attempt", async () => {
  const panel = new EzaiotPanel();
  panel._hass = adminHass(async ({ type }) => {
    if (type === "ezaiot/restart") {
      const error = new Error("restart failed");
      error.code = "restart_failed";
      throw error;
    }
    return step3Payload();
  });

  await panel._loadStatus();
  await panel._restartHomeAssistant();

  assert.equal(panel._restarting, false);
  assert.equal(panel._restartCalling, false);
  const html = panel.shadowRoot.innerHTML;
  assert.ok(html.includes("Home Assistant could not restart"));
  assert.ok(html.includes('data-action="restart"'));
  assert.equal(html.includes("Restarting Home Assistant..."), false);
});

test("recheck clears a previous restart error", async () => {
  const panel = new EzaiotPanel();
  panel._hass = adminHass(async ({ type }) => {
    if (type === "ezaiot/restart") {
      const error = new Error("restart failed");
      error.code = "restart_failed";
      throw error;
    }
    return step3Payload();
  });

  await panel._loadStatus();
  await panel._restartHomeAssistant();
  assert.ok(
    panel.shadowRoot.innerHTML.includes("Home Assistant could not restart"),
  );

  await panel._recheck();

  assert.equal(panel._restartError, null);
  assert.equal(
    panel.shadowRoot.innerHTML.includes("Home Assistant could not restart"),
    false,
  );
});

test("step 4 exposes reconfigure only for ready devices", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () =>
      step4Payload({
        devices: [
          device({
            device_id: "def-456",
            name: "Pending valve",
            status: "pending",
          }),
          device({
            device_id: "abc-123",
            name: "Ready valve",
            status: "ready",
          }),
        ],
      }),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes('data-action="go-to-devices"'));
  assert.ok(html.includes("Go to devices"));
  assert.ok(html.includes("Reconfigure →"));
  assert.equal((html.match(/data-action="open-device"/g) ?? []).length, 1);
  assert.ok(html.includes("Pending valve"));
  assert.ok(html.includes("Ready valve"));
  assert.equal(html.includes("secret-device-id"), false);
  assert.equal(html.match(/data-action="recheck"/g)?.length, 1);
});

test("ready device opens the in-panel device page and returns", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () => step4Payload(),
  };

  await panel._loadStatus();
  panel._openDevice(0);
  const detailHtml = panel.shadowRoot.innerHTML;

  assert.ok(detailHtml.includes('data-action="back-home"'));
  assert.ok(detailHtml.includes("Reconfigure device"));
  assert.ok(detailHtml.includes('href="/config/devices/device/abc-123"'));
  assert.ok(
    detailHtml.includes(
      "This does not delete devices, entities, or automations.",
    ),
  );
  assert.ok(detailHtml.includes("Living room valve"));
  assert.ok(detailHtml.includes("Rti-Tek"));
  assert.ok(detailHtml.includes("35 entities"));
  assert.equal(detailHtml.includes("data-action=restart"), false);

  panel._goHome();
  const homeHtml = panel.shadowRoot.innerHTML;
  assert.ok(homeHtml.includes("Go to devices"));
  assert.ok(homeHtml.includes('data-action="open-device"'));
});

test("device page shows a safe fallback when the device is missing", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () =>
      step4Payload({
        devices: [
          device({ device_id: "abc-123", status: "ready" }),
        ],
      }),
  };

  await panel._loadStatus();
  panel._openDevice(0);
  panel._status = {
    ...panel._status,
    devices: [],
  };
  panel._render();
  const html = panel.shadowRoot.innerHTML;

  assert.ok(html.includes("Device not found"));
  assert.ok(html.includes('data-action="back-home"'));
  assert.equal(html.includes("zha-link"), false);
});

test("malformed device id does not produce a reconfigure action", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () =>
      step4Payload({
        devices: [
          device({
            device_id: "../../evil",
            name: "Evil valve",
            status: "ready",
          }),
        ],
      }),
  };

  await panel._loadStatus();
  const html = panel.shadowRoot.innerHTML;

  assert.equal(html.includes('data-action="open-device"'), false);
  assert.equal(html.includes("/config/devices/device/"), false);
  assert.ok(html.includes("Evil valve"));
});

test("go to devices scrolls to the compatible devices section", async () => {
  const panel = new EzaiotPanel();
  panel._hass = {
    connected: true,
    callWS: async () => step4Payload(),
  };
  await panel._loadStatus();

  const scrollIntoView = [];
  const focus = [];
  const section = {
    scrollIntoView: (options) => scrollIntoView.push(options),
    focus: (options) => focus.push(options),
  };
  const originalQuerySelector = panel.shadowRoot.querySelector.bind(
    panel.shadowRoot,
  );
  panel.shadowRoot.querySelector = (selector) =>
    selector === '[data-role="devices-section"]'
      ? section
      : originalQuerySelector(selector);

  panel._scrollToDevices();

  assert.deepEqual(scrollIntoView, [{ behavior: "smooth", block: "start" }]);
  assert.deepEqual(focus, [{ preventScroll: true }]);
});

test("ZHA deep link uses Home Assistant SPA navigation", () => {
  const panel = new EzaiotPanel();
  const pushed = [];
  const events = [];
  const previousHistory = globalThis.history;
  const previousDispatch = globalThis.window.dispatchEvent;
  globalThis.history = {
    pushState: (...args) => pushed.push(args),
  };
  globalThis.window.dispatchEvent = (event) => events.push(event);

  try {
    let prevented = false;
    panel._navigateToZha(
      {
        getAttribute: () => "/config/devices/device/abc-123",
      },
      {
        button: 0,
        preventDefault: () => {
          prevented = true;
        },
      },
    );

    assert.equal(prevented, true);
    assert.deepEqual(pushed, [
      [null, "", "/config/devices/device/abc-123"],
    ]);
    assert.equal(events.length, 1);
    assert.equal(events[0].type, "location-changed");
    assert.deepEqual(events[0].detail, { replace: false });
  } finally {
    globalThis.history = previousHistory;
    globalThis.window.dispatchEvent = previousDispatch;
  }
});

test("step 3 polling advances to step 4 when the Quirk loads", async () => {
  let response = step3Payload();
  const panel = new EzaiotPanel();
  Object.defineProperty(panel, "isConnected", {
    value: true,
    configurable: true,
  });
  panel._hass = {
    connected: true,
    user: { is_admin: true },
    callWS: async () => response,
  };

  await panel._loadStatus();
  assert.ok(panel.shadowRoot.innerHTML.includes('data-action="restart"'));

  response = step4Payload();
  await panel._poll();

  const html = panel.shadowRoot.innerHTML;
  assert.ok(html.includes("Go to devices"));
  assert.ok(html.includes("Reconfigure →"));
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
