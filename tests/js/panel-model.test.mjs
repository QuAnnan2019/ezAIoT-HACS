import assert from "node:assert/strict";
import test from "node:test";

import {
  AMAZON_PLACEHOLDER_URL,
  AMAZON_UTM,
  DIAGNOSTICS_COMMAND,
  EXPECTED_QUIRK_PATH,
  POLL_INTERVAL_MS,
  RECHECK_COMMAND,
  RESTART_COMMAND,
  STATUS_COMMAND,
  SUPPORT_EMAIL_FALLBACK,
  YAML_SNIPPET,
  activeStepIndex,
  buildAmazonUrl,
  buildSupportMailto,
  buildZhaDeviceUrl,
  detailKind,
  diagnosticsErrorMessage,
  errorMessage,
  escapeHtml,
  formatDeviceMeta,
  formatEntityCount,
  isPollableState,
  normalizeDeviceId,
  normalizeDiagnosticsFilename,
  normalizeDiagnosticsResponse,
  normalizePayload,
  normalizeState,
  normalizeSupportEmail,
  releaseErrorMessage,
  restartErrorMessage,
} from "../../custom_components/ezaiot/frontend/panel-model.js";

function validPayload(overrides = {}) {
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
    yaml: { status: "missing", expected_path: EXPECTED_QUIRK_PATH },
    quirks: {
      directory: "ready",
      installed_version: "1.2.0",
      source_status: "ok",
    },
    devices: [
      {
        device_id: "dev-1",
        name: "Living room valve",
        manufacturer: "Rti-Tek",
        model: "STHZB",
        entity_count: 3,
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

test("constants match the backend contract", () => {
  assert.equal(STATUS_COMMAND, "ezaiot/status");
  assert.equal(RECHECK_COMMAND, "ezaiot/recheck");
  assert.equal(RESTART_COMMAND, "ezaiot/restart");
  assert.equal(DIAGNOSTICS_COMMAND, "ezaiot/download_diagnostics");
  assert.equal(
    YAML_SNIPPET,
    ["zha:", "  custom_quirks_path: /config/zha_quirks/ezaiot/"].join("\n"),
  );
  assert.equal(POLL_INTERVAL_MS, 3000);
  assert.equal(AMAZON_UTM.utm_source, "ha_integration");
  assert.equal(AMAZON_UTM.utm_medium, "app");
  assert.equal(AMAZON_UTM.utm_campaign, "empty_devices");
});

test("escapeHtml neutralizes markup characters", () => {
  assert.equal(
    escapeHtml('<img src=x onerror="alert(1)">&\''),
    "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;&amp;&#39;",
  );
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(42), "42");
});

test("normalizeState accepts only known states", () => {
  for (const state of ["scenario_a", "step2", "step3", "step4", "error"]) {
    assert.equal(normalizeState(state), state);
  }
  for (const state of ["bogus", "", null, undefined, 3]) {
    assert.equal(normalizeState(state), null);
  }
});

test("normalizePayload rejects invalid payloads", () => {
  assert.equal(normalizePayload(null), null);
  assert.equal(normalizePayload("step2"), null);
  assert.equal(normalizePayload([]), null);
  assert.equal(normalizePayload({ state: "unknown" }), null);
});

test("normalizePayload sanitizes fields and validates device ids", () => {
  const payload = validPayload({
    devices: [
      {
        device_id: "secret-device-id",
        name: "<b>Valve</b>",
        manufacturer: "Rti-Tek",
        model: "STHZB",
        entity_count: 3,
        status: "ready",
      },
      {
        device_id: "../../bad id",
        name: "Bad id",
        manufacturer: "Rti-Tek",
        model: "STHZB",
        entity_count: 1,
        status: "ready",
      },
      null,
      { name: "", entity_count: -1, status: "weird", manufacturer: 5 },
    ],
    links: { support_email: "invalid email", amazon_url: "  " },
    steps: { release_quirks: "done", configure_yaml: "weird" },
    yaml: { status: "weird", expected_path: "" },
    quirks: { directory: "weird", source_status: "weird" },
  });

  const normalized = normalizePayload(payload);
  assert.equal(normalized.state, "step2");
  assert.equal(normalized.devices.length, 3);
  assert.equal(normalized.devices[0].name, "<b>Valve</b>");
  assert.equal(normalized.devices[0].device_id, "secret-device-id");
  assert.equal(normalized.devices[0].status, "ready");
  assert.equal(normalized.devices[1].device_id, null);
  assert.deepEqual(normalized.devices[2], {
    device_id: null,
    name: "ezAIoT device",
    manufacturer: "",
    model: "",
    entity_count: 0,
    status: "pending",
  });
  assert.equal(normalized.steps.release_quirks, "done");
  assert.equal(normalized.steps.configure_yaml, "todo");
  assert.equal(normalized.yaml.status, "unreadable");
  assert.equal(normalized.yaml.expected_path, EXPECTED_QUIRK_PATH);
  assert.equal(normalized.quirks.directory, "unavailable");
  assert.equal(normalized.quirks.source_status, "error");
  assert.equal(normalized.links.support_email, SUPPORT_EMAIL_FALLBACK);
  assert.equal(normalized.links.amazon_url, null);
  assert.deepEqual(normalized.restart, {
    requested: false,
    requested_at: null,
    last_restart_at: null,
  });
});

test("normalizePayload sanitizes restart state", () => {
  const normalized = normalizePayload(
    validPayload({
      restart: {
        requested: true,
        requested_at: " 2026-12-28T04:00:00+00:00 ",
        last_restart_at: "x".repeat(65),
      },
    }),
  );
  assert.deepEqual(normalized.restart, {
    requested: true,
    requested_at: "2026-12-28T04:00:00+00:00",
    last_restart_at: null,
  });
  assert.deepEqual(normalizePayload(validPayload({ restart: "bad" })).restart, {
    requested: false,
    requested_at: null,
    last_restart_at: null,
  });
});

test("restartErrorMessage covers documented failure codes", () => {
  for (const code of [
    "restart_unavailable",
    "restart_state_unavailable",
    "restart_failed",
    "unauthorized",
  ]) {
    const message = restartErrorMessage(code);
    assert.equal(typeof message, "string");
    assert.ok(message.length > 10);
  }
  assert.equal(restartErrorMessage("toString"), restartErrorMessage("unknown"));
  assert.equal(restartErrorMessage(undefined), restartErrorMessage("unknown"));
});

test("diagnosticsErrorMessage covers documented failure codes", () => {
  for (const code of [
    "diagnostics_failed",
    "unauthorized",
    "diagnostics_invalid_response",
    "diagnostics_download_failed",
  ]) {
    const message = diagnosticsErrorMessage(code);
    assert.equal(typeof message, "string");
    assert.ok(message.length > 10);
  }
  assert.equal(
    diagnosticsErrorMessage("toString"),
    diagnosticsErrorMessage("unknown"),
  );
  assert.equal(
    diagnosticsErrorMessage(undefined),
    diagnosticsErrorMessage("unknown"),
  );
});

test("diagnostics filenames are strict and safe for download", () => {
  assert.equal(
    normalizeDiagnosticsFilename(" ezaiot-diagnostics-20261228-123456.json "),
    "ezaiot-diagnostics-20261228-123456.json",
  );
  assert.equal(
    normalizeDiagnosticsFilename(
      "a" + "b".repeat(122) + ".json",
    ).length,
    128,
  );
  for (const bad of [
    null,
    undefined,
    42,
    "",
    "   ",
    "../evil.json",
    "..evil.json",
    "evil..json",
    ".hidden.json",
    "a/b.json",
    "a\\b.json",
    "evil.json.txt",
    "evil.js",
    "has space.json",
    "a" + "b".repeat(123) + ".json",
    "-leading-dash.json",
  ]) {
    assert.equal(normalizeDiagnosticsFilename(bad), null);
  }
});

test("normalizeDiagnosticsResponse validates export envelopes", () => {
  const data = { integration_version: "0.1.0", devices: [] };
  assert.deepEqual(
    normalizeDiagnosticsResponse({
      filename: "ezaiot-diagnostics-20261228-123456.json",
      data,
    }),
    {
      filename: "ezaiot-diagnostics-20261228-123456.json",
      data,
    },
  );
  for (const bad of [
    null,
    undefined,
    "payload",
    [],
    {},
    { filename: "../evil.json", data: {} },
    { filename: "ok.json", data: null },
  ]) {
    assert.equal(normalizeDiagnosticsResponse(bad), null);
  }
  for (const badData of [null, [], "data", 3]) {
    assert.equal(
      normalizeDiagnosticsResponse({ filename: "ok.json", data: badData }),
      null,
    );
  }
  assert.deepEqual(
    normalizeDiagnosticsResponse({
      filename: "ok.json",
      data: { keep: true },
      extra: "ignored",
    }),
    { filename: "ok.json", data: { keep: true } },
  );
});

test("device ids and ZHA deep links are strictly validated", () => {
  assert.equal(normalizeDeviceId(" abc-123_X "), "abc-123_X");
  for (const bad of [
    null,
    undefined,
    123,
    "",
    "../abc",
    "abc/def",
    "abc def",
    "<script>",
    "x".repeat(65),
  ]) {
    assert.equal(normalizeDeviceId(bad), null);
  }
  assert.equal(
    buildZhaDeviceUrl("abc-123_X"),
    "/config/devices/device/abc-123_X",
  );
  for (const bad of ["../abc", "abc/def", "javascript:alert(1)", null]) {
    assert.equal(buildZhaDeviceUrl(bad), null);
  }
});

test("errorMessage covers all documented codes and rejects prototypes", () => {
  for (const code of [
    "managed_directory_missing",
    "managed_directory_invalid",
    "managed_directory_unavailable",
    "quirk_source_not_configured",
    "quirk_source_error",
    "quirk_not_installed",
  ]) {
    const message = errorMessage(code);
    assert.equal(typeof message, "string");
    assert.ok(message.length > 10);
  }
  assert.equal(errorMessage("toString"), errorMessage("unknown"));
  assert.equal(errorMessage("nope"), errorMessage("unknown"));
});

test("releaseErrorMessage derives the release failure from quirks", () => {
  assert.equal(
    releaseErrorMessage({ error: "quirk_source_error" }),
    errorMessage("quirk_source_error"),
  );
  assert.equal(
    releaseErrorMessage({ quirks: { directory: "invalid" } }),
    errorMessage("managed_directory_invalid"),
  );
  assert.equal(
    releaseErrorMessage({
      quirks: { directory: "ready", source_status: "not_configured" },
    }),
    errorMessage("quirk_source_not_configured"),
  );
  assert.equal(
    releaseErrorMessage({
      quirks: { directory: "ready", source_status: "error" },
    }),
    errorMessage("quirk_source_error"),
  );
  assert.equal(
    releaseErrorMessage({
      quirks: { directory: "ready", source_status: "ok" },
    }),
    errorMessage("quirk_not_installed"),
  );
});

test("activeStepIndex follows the panel state", () => {
  assert.equal(activeStepIndex(validPayload({ state: "step2" })), 1);
  assert.equal(activeStepIndex(validPayload({ state: "step3" })), 2);
  assert.equal(activeStepIndex(validPayload({ state: "step4" })), 3);
  assert.equal(activeStepIndex(validPayload({ state: "error" })), 1);
  assert.equal(
    activeStepIndex(
      validPayload({
        state: "error",
        steps: { release_quirks: "error" },
      }),
    ),
    0,
  );
  assert.equal(activeStepIndex(validPayload({ state: "scenario_a" })), 1);
  assert.equal(
    activeStepIndex(
      validPayload({
        state: "scenario_a",
        steps: {
          release_quirks: "error",
          configure_yaml: "todo",
          restart: "todo",
          reconfigure: "todo",
        },
      }),
    ),
    0,
  );
  assert.equal(
    activeStepIndex(
      validPayload({
        state: "scenario_a",
        steps: {
          release_quirks: "done",
          configure_yaml: "done",
          restart: "done",
          reconfigure: "done",
        },
      }),
    ),
    3,
  );
});

test("detailKind maps scenario A to YAML or restart guidance", () => {
  assert.equal(detailKind(validPayload({ state: "error" })), "error");
  assert.equal(detailKind(validPayload({ state: "step3" })), "step3");
  assert.equal(detailKind(validPayload({ state: "step4" })), "step4");
  assert.equal(detailKind(validPayload({ state: "scenario_a" })), "step2");
  assert.equal(
    detailKind(
      validPayload({
        state: "scenario_a",
        yaml: { status: "configured", expected_path: EXPECTED_QUIRK_PATH },
      }),
    ),
    "step3",
  );
});

test("polling only runs while a device-independent state may change", () => {
  assert.equal(isPollableState("scenario_a"), true);
  assert.equal(isPollableState("step2"), true);
  assert.equal(isPollableState("error"), true);
  assert.equal(isPollableState("step3"), true);
  assert.equal(isPollableState("step4"), false);
  assert.equal(isPollableState("unknown"), false);
});

test("buildAmazonUrl falls back safely and appends UTM parameters", () => {
  const fallback = new URL(buildAmazonUrl(null));
  assert.equal(fallback.origin + fallback.pathname, new URL(AMAZON_PLACEHOLDER_URL).origin + new URL(AMAZON_PLACEHOLDER_URL).pathname);
  assert.equal(fallback.searchParams.get("utm_source"), "ha_integration");
  assert.equal(fallback.searchParams.get("utm_medium"), "app");
  assert.equal(fallback.searchParams.get("utm_campaign"), "empty_devices");

  const custom = new URL(buildAmazonUrl("https://www.amazon.de/s?k=ezaiot"));
  assert.equal(custom.hostname, "www.amazon.de");
  assert.equal(custom.searchParams.get("utm_source"), "ha_integration");

  const preserved = new URL(
    buildAmazonUrl("https://www.amazon.com/?utm_source=custom&utm_medium=app"),
  );
  assert.equal(preserved.searchParams.get("utm_source"), "custom");
  assert.equal(preserved.searchParams.get("utm_campaign"), "empty_devices");

  for (const bad of [
    "http://www.amazon.com/",
    "javascript:alert(1)",
    "not a url",
  ]) {
    const safe = new URL(buildAmazonUrl(bad));
    assert.equal(safe.protocol, "https:");
    assert.equal(safe.hostname, "www.amazon.com");
  }
});

test("support email falls back and mailto is well formed", () => {
  assert.equal(normalizeSupportEmail(" help@example.com "), "help@example.com");
  assert.equal(normalizeSupportEmail("javascript:alert(1)"), SUPPORT_EMAIL_FALLBACK);
  assert.equal(normalizeSupportEmail(null), SUPPORT_EMAIL_FALLBACK);
  assert.equal(
    buildSupportMailto("support@ezaiot.com"),
    "mailto:support@ezaiot.com",
  );
});

test("device metadata formats counts without trusting bad values", () => {
  assert.equal(formatEntityCount(0), "0 entities");
  assert.equal(formatEntityCount(1), "1 entity");
  assert.equal(formatEntityCount(35), "35 entities");
  assert.equal(formatEntityCount("3"), "0 entities");
  assert.equal(
    formatDeviceMeta({
      manufacturer: "Rti-Tek",
      model: "STHZB",
      entity_count: 35,
    }),
    "Rti-Tek STHZB · 35 entities",
  );
  assert.equal(
    formatDeviceMeta({ manufacturer: "", model: "", entity_count: 1 }),
    "1 entity",
  );
});
