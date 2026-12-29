/** Pure helpers for the ezAIoT sidebar panel (no DOM dependencies). */

import { EN_CATALOG } from "./translations/en.js";

export const STATUS_COMMAND = "ezaiot/status";
export const RECHECK_COMMAND = "ezaiot/recheck";
export const RESTART_COMMAND = "ezaiot/restart";
export const DIAGNOSTICS_COMMAND = "ezaiot/download_diagnostics";
export const YAML_SNIPPET =
  "zha:\n  custom_quirks_path: /config/zha_quirks/ezaiot/";
export const EXPECTED_QUIRK_PATH = "/config/zha_quirks/ezaiot/";
export const SUPPORT_EMAIL_FALLBACK = "support@ezaiot.com";
export const AMAZON_PLACEHOLDER_URL = "https://www.amazon.com/s?k=ezAIoT";
export const ZHA_DEVICE_URL_PREFIX = "/config/devices/device/";
export const POLL_INTERVAL_MS = 3000;

export const AMAZON_UTM = Object.freeze({
  utm_source: "ha_integration",
  utm_medium: "app",
  utm_campaign: "empty_devices",
});

const PANEL_STATES = new Set([
  "scenario_a",
  "step2",
  "step3",
  "step4",
  "error",
]);
const POLLABLE_STATES = new Set(["scenario_a", "step2", "step3", "error"]);
const STEP_KEYS = [
  "release_quirks",
  "configure_yaml",
  "restart",
  "reconfigure",
];
const STEP_STATES = new Set(["done", "todo", "error"]);
const YAML_STATES = new Set([
  "configured",
  "missing",
  "mismatch",
  "unreadable",
]);
const DIRECTORY_STATES = new Set([
  "ready",
  "missing",
  "invalid",
  "unavailable",
]);
const SOURCE_STATES = new Set(["not_configured", "ok", "error"]);
const DEVICE_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
const DIAGNOSTICS_FILENAME_RE =
  /^[A-Za-z0-9][A-Za-z0-9._-]{0,122}\.json$/;
const MAX_TIMESTAMP_LENGTH = 64;

export function escapeHtml(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (character) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[character],
  );
}

export function normalizeState(value) {
  return typeof value === "string" && PANEL_STATES.has(value) ? value : null;
}

export function isPollableState(state) {
  return POLLABLE_STATES.has(state);
}

export function errorMessage(code, copy = EN_CATALOG) {
  const messages = copy?.errors ?? EN_CATALOG.errors;
  if (typeof code === "string" && Object.hasOwn(messages, code)) {
    return messages[code];
  }
  return messages.unknown ?? EN_CATALOG.errors.unknown;
}

export function restartErrorMessage(code, copy = EN_CATALOG) {
  const messages = copy?.restartErrors ?? EN_CATALOG.restartErrors;
  if (
    typeof code === "string" &&
    Object.hasOwn(messages, code)
  ) {
    return messages[code];
  }
  return messages.unknown ?? EN_CATALOG.restartErrors.unknown;
}

export function diagnosticsErrorMessage(code, copy = EN_CATALOG) {
  const messages = copy?.diagnosticsErrors ?? EN_CATALOG.diagnosticsErrors;
  if (
    typeof code === "string" &&
    Object.hasOwn(messages, code)
  ) {
    return messages[code];
  }
  return messages.unknown ?? EN_CATALOG.diagnosticsErrors.unknown;
}

export function normalizeDiagnosticsFilename(value) {
  if (typeof value !== "string") {
    return null;
  }
  const trimmed = value.trim();
  if (
    !trimmed ||
    trimmed.includes("..") ||
    !DIAGNOSTICS_FILENAME_RE.test(trimmed)
  ) {
    return null;
  }
  return trimmed;
}

export function normalizeDiagnosticsResponse(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return null;
  }
  const filename = normalizeDiagnosticsFilename(payload.filename);
  const data = payload.data;
  if (
    !filename ||
    !data ||
    typeof data !== "object" ||
    Array.isArray(data)
  ) {
    return null;
  }
  return { filename, data };
}

export function normalizeDeviceId(value) {
  if (typeof value !== "string") {
    return null;
  }
  const trimmed = value.trim();
  return DEVICE_ID_RE.test(trimmed) ? trimmed : null;
}

export function buildZhaDeviceUrl(deviceId) {
  const normalized = normalizeDeviceId(deviceId);
  if (!normalized) {
    return null;
  }
  return ZHA_DEVICE_URL_PREFIX + encodeURIComponent(normalized);
}

function normalizeTimestamp(value) {
  if (typeof value !== "string") {
    return null;
  }
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > MAX_TIMESTAMP_LENGTH) {
    return null;
  }
  return trimmed;
}

export function normalizeSupportEmail(value) {
  if (typeof value !== "string") {
    return SUPPORT_EMAIL_FALLBACK;
  }
  const trimmed = value.trim();
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)
    ? trimmed
    : SUPPORT_EMAIL_FALLBACK;
}

export function buildSupportMailto(value) {
  return "mailto:" + normalizeSupportEmail(value);
}

export function buildAmazonUrl(rawUrl) {
  let url;
  try {
    const candidate =
      typeof rawUrl === "string" && rawUrl.trim()
        ? rawUrl.trim()
        : AMAZON_PLACEHOLDER_URL;
    url = new URL(candidate);
  } catch {
    url = new URL(AMAZON_PLACEHOLDER_URL);
  }
  if (url.protocol !== "https:") {
    url = new URL(AMAZON_PLACEHOLDER_URL);
  }
  for (const [key, value] of Object.entries(AMAZON_UTM)) {
    if (!url.searchParams.has(key)) {
      url.searchParams.set(key, value);
    }
  }
  return url.toString();
}

export function normalizePayload(payload, copy = EN_CATALOG) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return null;
  }
  const state = normalizeState(payload.state);
  if (!state) {
    return null;
  }

  const rawSteps =
    payload.steps && typeof payload.steps === "object" &&
    !Array.isArray(payload.steps)
      ? payload.steps
      : {};
  const steps = {};
  for (const key of STEP_KEYS) {
    steps[key] = STEP_STATES.has(rawSteps[key]) ? rawSteps[key] : "todo";
  }

  const rawYaml =
    payload.yaml && typeof payload.yaml === "object" &&
    !Array.isArray(payload.yaml)
      ? payload.yaml
      : {};
  const yaml = {
    status: YAML_STATES.has(rawYaml.status) ? rawYaml.status : "unreadable",
    expected_path:
      typeof rawYaml.expected_path === "string" &&
      rawYaml.expected_path.trim()
        ? rawYaml.expected_path.trim()
        : EXPECTED_QUIRK_PATH,
  };

  const rawQuirks =
    payload.quirks && typeof payload.quirks === "object" &&
    !Array.isArray(payload.quirks)
      ? payload.quirks
      : {};
  const quirks = {
    directory: DIRECTORY_STATES.has(rawQuirks.directory)
      ? rawQuirks.directory
      : "unavailable",
    installed_version:
      typeof rawQuirks.installed_version === "string"
        ? rawQuirks.installed_version
        : null,
    source_status: SOURCE_STATES.has(rawQuirks.source_status)
      ? rawQuirks.source_status
      : "error",
  };

  const rawDevices = Array.isArray(payload.devices) ? payload.devices : [];
  const devices = rawDevices
    .filter(
      (device) =>
        device && typeof device === "object" && !Array.isArray(device),
    )
    .map((device) => ({
      device_id: normalizeDeviceId(device.device_id),
      name:
        typeof device.name === "string" && device.name.trim()
          ? device.name
          : copy?.deviceFallbackName ?? EN_CATALOG.deviceFallbackName,
      manufacturer:
        typeof device.manufacturer === "string" ? device.manufacturer : "",
      model: typeof device.model === "string" ? device.model : "",
      entity_count:
        Number.isInteger(device.entity_count) && device.entity_count >= 0
          ? device.entity_count
          : 0,
      status: device.status === "ready" ? "ready" : "pending",
    }));

  const rawRestart =
    payload.restart && typeof payload.restart === "object" &&
    !Array.isArray(payload.restart)
      ? payload.restart
      : {};
  const restart = {
    requested: rawRestart.requested === true,
    requested_at: normalizeTimestamp(rawRestart.requested_at),
    last_restart_at: normalizeTimestamp(rawRestart.last_restart_at),
  };

  const rawLinks =
    payload.links && typeof payload.links === "object" &&
    !Array.isArray(payload.links)
      ? payload.links
      : {};

  return {
    domain: typeof payload.domain === "string" ? payload.domain : "ezaiot",
    version: typeof payload.version === "string" ? payload.version : "",
    state,
    error:
      typeof payload.error === "string" && payload.error
        ? payload.error
        : null,
    steps,
    yaml,
    quirks,
    devices,
    restart,
    links: {
      support_email: normalizeSupportEmail(rawLinks.support_email),
      amazon_url:
        typeof rawLinks.amazon_url === "string" &&
        rawLinks.amazon_url.trim()
          ? rawLinks.amazon_url.trim()
          : null,
    },
  };
}

export function activeStepIndex(payload) {
  const steps = payload?.steps ?? {};
  switch (payload?.state) {
    case "error":
      return steps.release_quirks === "error" ? 0 : 1;
    case "step4":
      return 3;
    case "step3":
      return 2;
    case "step2":
      return 1;
    case "scenario_a": {
      const index = STEP_KEYS.findIndex((key) => steps[key] !== "done");
      return index === -1 ? 3 : index;
    }
    default:
      return 0;
  }
}

export function detailKind(payload) {
  switch (payload?.state) {
    case "error":
      return "error";
    case "step4":
      return "step4";
    case "step3":
      return "step3";
    case "scenario_a":
      return payload?.yaml?.status === "configured" ? "step3" : "step2";
    default:
      return "step2";
  }
}

export function releaseErrorMessage(payload, copy = EN_CATALOG) {
  if (payload?.error) {
    return errorMessage(payload.error, copy);
  }
  const directory = payload?.quirks?.directory;
  if (directory && directory !== "ready") {
    return errorMessage("managed_directory_" + directory, copy);
  }
  const sourceStatus = payload?.quirks?.source_status;
  if (sourceStatus === "not_configured") {
    return errorMessage("quirk_source_not_configured", copy);
  }
  if (sourceStatus === "error") {
    return errorMessage("quirk_source_error", copy);
  }
  return errorMessage("quirk_not_installed", copy);
}

export function formatEntityCount(value, copy = EN_CATALOG) {
  const count = Number.isInteger(value) && value >= 0 ? value : 0;
  const format =
    typeof copy?.entityCount === "function"
      ? copy.entityCount
      : EN_CATALOG.entityCount;
  return format(count);
}

export function formatDeviceMeta(device, copy = EN_CATALOG) {
  const parts = [device?.manufacturer, device?.model]
    .filter((part) => typeof part === "string" && part.trim())
    .map((part) => part.trim());
  const count = formatEntityCount(device?.entity_count, copy);
  return parts.length ? parts.join(" ") + " · " + count : count;
}
