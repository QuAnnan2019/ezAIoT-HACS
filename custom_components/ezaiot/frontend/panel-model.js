/** Pure helpers for the ezAIoT sidebar panel (no DOM dependencies). */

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

const ERROR_MESSAGES = Object.freeze({
  managed_directory_missing:
    "The managed Quirk folder is missing and could not be created.",
  managed_directory_invalid:
    "The managed Quirk path is occupied by a file or symbolic link. " +
    "Remove the conflict and recheck.",
  managed_directory_unavailable:
    "The managed Quirk folder cannot be accessed. Check permissions and " +
    "recheck.",
  quirk_source_not_configured:
    "The Quirk source is not configured yet, so Quirk files cannot be " +
    "released right now.",
  quirk_source_error:
    "Unable to retrieve or deploy the Quirk files. Recheck to try again.",
  quirk_not_installed:
    "No installed Quirk package was found. Recheck to try again.",
  unknown: "The Quirk setup is not ready yet. Recheck to try again.",
});

const RESTART_ERROR_MESSAGES = Object.freeze({
  restart_unavailable:
    "Restart is not available right now. Reload the page and try again.",
  restart_state_unavailable:
    "Could not save the restart request. Try again.",
  restart_failed:
    "Home Assistant could not restart. Check the configuration and try " +
    "again.",
  unauthorized: "Only administrators can restart Home Assistant.",
  unknown: "Unable to restart Home Assistant. Try again.",
});

const DIAGNOSTICS_ERROR_MESSAGES = Object.freeze({
  diagnostics_failed:
    "Home Assistant could not build the diagnostics report. Try again.",
  unauthorized:
    "Only administrators can download diagnostics.",
  diagnostics_invalid_response:
    "Home Assistant returned an unexpected diagnostics report.",
  diagnostics_download_failed:
    "The diagnostics report could not be downloaded. Try again.",
  unknown: "Unable to download diagnostics. Try again.",
});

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

export function errorMessage(code) {
  if (typeof code === "string" && Object.hasOwn(ERROR_MESSAGES, code)) {
    return ERROR_MESSAGES[code];
  }
  return ERROR_MESSAGES.unknown;
}

export function restartErrorMessage(code) {
  if (
    typeof code === "string" &&
    Object.hasOwn(RESTART_ERROR_MESSAGES, code)
  ) {
    return RESTART_ERROR_MESSAGES[code];
  }
  return RESTART_ERROR_MESSAGES.unknown;
}

export function diagnosticsErrorMessage(code) {
  if (
    typeof code === "string" &&
    Object.hasOwn(DIAGNOSTICS_ERROR_MESSAGES, code)
  ) {
    return DIAGNOSTICS_ERROR_MESSAGES[code];
  }
  return DIAGNOSTICS_ERROR_MESSAGES.unknown;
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

export function normalizePayload(payload) {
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
          : "ezAIoT device",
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

export function releaseErrorMessage(payload) {
  if (payload?.error) {
    return errorMessage(payload.error);
  }
  const directory = payload?.quirks?.directory;
  if (directory && directory !== "ready") {
    return errorMessage("managed_directory_" + directory);
  }
  const sourceStatus = payload?.quirks?.source_status;
  if (sourceStatus === "not_configured") {
    return errorMessage("quirk_source_not_configured");
  }
  if (sourceStatus === "error") {
    return errorMessage("quirk_source_error");
  }
  return errorMessage("quirk_not_installed");
}

export function formatEntityCount(value) {
  const count = Number.isInteger(value) && value >= 0 ? value : 0;
  return count + " " + (count === 1 ? "entity" : "entities");
}

export function formatDeviceMeta(device) {
  const parts = [device?.manufacturer, device?.model]
    .filter((part) => typeof part === "string" && part.trim())
    .map((part) => part.trim());
  const count = formatEntityCount(device?.entity_count);
  return parts.length ? parts.join(" ") + " · " + count : count;
}
