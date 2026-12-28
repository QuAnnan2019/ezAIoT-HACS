import {
  DIAGNOSTICS_COMMAND,
  POLL_INTERVAL_MS,
  RECHECK_COMMAND,
  RESTART_COMMAND,
  STATUS_COMMAND,
  YAML_SNIPPET,
  activeStepIndex,
  buildAmazonUrl,
  buildSupportMailto,
  buildZhaDeviceUrl,
  detailKind,
  diagnosticsErrorMessage,
  errorMessage,
  escapeHtml,
  formatEntityCount,
  formatDeviceMeta,
  isPollableState,
  normalizeDiagnosticsResponse,
  normalizePayload,
  normalizeSupportEmail,
  releaseErrorMessage,
  restartErrorMessage,
} from "./panel-model.js";

const STRINGS = Object.freeze({
  appTitle: "ezAIoT",
  subtitle: "Home Assistant integration",
  version: (version) => "Version " + version,
  emailSupport: "Email support",
  retry: "Retry",
  recheck: "Recheck",
  rechecking: "Checking...",
  loading: "Loading integration status...",
  loadErrorTitle: "Unable to load ezAIoT status",
  loadErrorBody: "Check the connection to Home Assistant and try again.",
  invalidResponse:
    "Received an unexpected status response from Home Assistant.",
  connectionLostTitle: "Connection to Home Assistant lost",
  connectionLostBody:
    "Waiting for the connection to return. Retry when you are back online.",
  stepsHeading: "Setup steps",
  stepLabels: {
    release_quirks: "Release Quirk files",
    configure_yaml: "Add ZHA configuration",
    restart: "Restart Home Assistant",
    reconfigure: "Reconfigure devices",
  },
  stepStateLabels: {
    done: "Done",
    todo: "To do",
    error: "Needs attention",
  },
  currentStep: (number) => "Step " + number + " of 4",
  banners: {
    scenarioA: {
      title: "Ready to pair an ezAIoT device",
      subtitle:
        "No ezAIoT devices found yet. Finish the ZHA configuration and " +
        "restart Home Assistant, then add a device in ZHA.",
    },
    scenarioARestart: {
      title: "Ready to pair an ezAIoT device",
      subtitle:
        "Restart Home Assistant to load the ZHA configuration, then add a " +
        "device in ZHA.",
    },
    step2: (count) => ({
      title: "Configure ZHA for your ezAIoT devices",
      subtitle:
        count +
        " ezAIoT " +
        (count === 1 ? "device" : "devices") +
        " detected. Add the ZHA configuration to configuration.yaml.",
    }),
    error: {
      title: "Quirk files are not ready",
      subtitle: "Resolve the issue below, then recheck.",
    },
    step3: {
      title: "Restart Home Assistant to apply the Quirk configuration",
      subtitle:
        "Your ZHA configuration is saved. Restart Home Assistant to load " +
        "the Quirk files.",
    },
    step4: {
      title: "Restart complete. You can reconfigure your devices now.",
      subtitle:
        "Click Reconfigure in the compatible device list below.",
    },
  },
  yamlCard: {
    title: "Add the ZHA configuration to configuration.yaml",
    description:
      "Add this ZHA block to your configuration.yaml. ezAIoT never changes " +
      "this file for you.",
    copyYaml: "Copy YAML",
    copied: "Copied to clipboard.",
    copyFailed:
      "Could not copy automatically. Select the YAML above and copy it " +
      "manually.",
    howTo: "How to edit configuration.yaml?",
    autoDetect: "Checking automatically · Jumps to step 3 after saving",
    yamlMissing: "No ZHA custom Quirk path found yet.",
    yamlMismatch: (path) =>
      "The configured path does not point to " +
      path +
      ". Update it in configuration.yaml and recheck.",
    yamlUnreadable:
      "configuration.yaml could not be read. Fix the YAML syntax, save, " +
      "and recheck.",
    yamlConfigured:
      "ZHA configuration detected. The guide continues automatically " +
      "after checking.",
    releaseProblem: "Quirk files have not been released yet:",
  },
  errorCard: {
    title: "Quirk files are not ready",
    hint: "After fixing the problem, click Recheck to run the checks again.",
  },
  step3: {
    title: "Restart Home Assistant to apply the Quirk configuration",
    body:
      "Restart Home Assistant after saving configuration.yaml. After the " +
      "restart, the guide checks whether the Quirk is loaded for your " +
      "devices.",
    onlyCoreNote:
      "Only Home Assistant Core will restart. The host will not reboot.",
    restart: "Restart Home Assistant",
    restarting: "Restarting Home Assistant...",
    adminOnly:
      "Only administrators can restart Home Assistant. Ask an " +
      "administrator to continue.",
    requested:
      "A restart has been requested. Waiting for Home Assistant to come " +
      "back.",
    statusInProgress: "Restarting Home Assistant...",
  },
  step4: {
    title: "Restart complete. You can reconfigure your devices now.",
    body:
      "Click Reconfigure in the compatible device list below to open a " +
      "device. Then continue on the ZHA device page.",
    goToDevices: "Go to devices",
  },
  restartWaiting: {
    title: "Restarting Home Assistant",
    body:
      "Waiting for Home Assistant to come back. Keep this page open; the " +
      "guide will continue automatically once the connection returns.",
  },
  devices: {
    heading: "Compatible devices",
    emptySubtitle: "No ezAIoT devices paired yet",
    emptyTitle: "No paired ezAIoT devices yet",
    pairedCount: (count) =>
      count + " paired " + (count === 1 ? "device" : "devices"),
    pending: "Pending configuration",
    ready: "Ready",
    noDevices: "No compatible devices found.",
    hasDeviceTitle: "Already have a device?",
    hasDeviceBody:
      "Complete the ZHA configuration above and restart Home Assistant, " +
      "then add the device in ZHA.",
    noDeviceTitle: "No device yet?",
    noDeviceBody: "View ezAIoT-compatible products on Amazon.",
    amazonLink: "View compatible products on Amazon ↗",
    reconfigure: "Reconfigure →",
  },
  devicePage: {
    back: "← Back",
    eyebrow: "Device",
    detailsHeading: "Device details",
    manufacturer: "Manufacturer",
    model: "Model",
    entities: "Entities",
    status: "Status",
    reconfigure: "Reconfigure device",
    instructions:
      "This opens the ZHA device page. Choose Reconfigure device there " +
      "to refresh the device.",
    deepLinkNote: "Opens the Home Assistant ZHA device page.",
    note: "This does not delete devices, entities, or automations.",
    invalidLink:
      "This device cannot be opened in ZHA right now. Go back and " +
      "recheck the status.",
    missingTitle: "Device not found",
    missingBody:
      "This device is no longer in the compatible device list. Go back " +
      "and recheck the status.",
    statusReady: "Ready",
    statusPending: "Pending configuration",
  },
  support: {
    back: "← Back",
    eyebrow: "Support",
    title: "Contact technical support",
    intro:
      "Having trouble identifying your device? Please contact technical " +
      "support before returning it.",
    emailLabel: "Email",
    writeEmail: "Write email",
    copyEmail: "Copy email",
    emailCopied: "Email address copied to clipboard.",
    emailCopyFailed:
      "Could not copy the email address. Select it and copy it manually.",
    responseTime:
      "Support replies within 1-2 business days (placeholder).",
    diagnosticsTitle: "Diagnostics",
    diagnosticsBody:
      "Download a redacted diagnostics report and attach it to your " +
      "email to help support investigate.",
    downloadDiagnostics: "Download diagnostics",
    preparingDiagnostics: "Preparing diagnostics...",
    diagnosticsDownloaded: "Diagnostics report downloaded.",
    diagnosticsAdminOnly:
      "Only administrators can download diagnostics. Ask an " +
      "administrator to export the report.",
  },
  tutorial: {
    title: "How to edit configuration.yaml",
    close: "Close",
    step1Title: "Open an editor",
    step1Body:
      "Use File editor, Studio Code Server, Samba, or SSH — whichever you " +
      "already have.",
    step2Title: "Open the configuration file",
    step2Body: "Open this file:",
    configPath: "/config/configuration.yaml",
    step3Title: "Add the ZHA configuration",
    step3Body: "Paste the YAML block below into the file.",
    mergeTitle: "Already have a zha: section?",
    mergeHints: [
      "Add only the custom_quirks_path line under the existing zha: section.",
      "Do not write a second zha: key.",
      "Use 2 spaces for indentation. Do not use tabs.",
    ],
    step4Title: "Save, restart, and recheck",
    step4Body:
      "Save configuration.yaml, restart Home Assistant, then return here " +
      "and click Recheck.",
  },
});

const STYLES = `
  :host {
    display: block;
    min-height: 100%;
    background: var(--primary-background-color, #f4f6fa);
    color: var(--primary-text-color, #182026);
  }
  *,
  *::before,
  *::after {
    box-sizing: border-box;
  }
  h1,
  h2,
  h3,
  p {
    margin: 0;
  }
  button {
    font: inherit;
  }
  .page {
    margin: 0 auto;
    max-width: 1120px;
    padding: 24px 24px 56px;
  }
  .app-header {
    align-items: center;
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
    justify-content: space-between;
    margin-bottom: 20px;
  }
  .brand {
    align-items: center;
    display: flex;
    gap: 12px;
    min-width: 0;
  }
  .brand-mark {
    background: var(--primary-color, #03a9f4);
    border-radius: 12px;
    color: var(--text-primary-color, #fff);
    display: grid;
    flex: none;
    font-size: 20px;
    font-weight: 700;
    height: 42px;
    place-items: center;
    width: 42px;
  }
  h1 {
    font-size: 24px;
    font-weight: 600;
    line-height: 1.2;
  }
  .subtitle {
    color: var(--secondary-text-color);
    font-size: 13px;
    margin-top: 2px;
  }
  .support-link {
    background: transparent;
    border: 1px solid var(--divider-color);
    border-radius: 999px;
    color: var(--primary-color, #03a9f4);
    cursor: pointer;
    font-weight: 500;
    padding: 8px 14px;
    text-decoration: none;
    white-space: nowrap;
  }
  .support-link:hover {
    background: var(--secondary-background-color);
  }
  .support-link:focus-visible,
  button:focus-visible,
  a:focus-visible {
    outline: 2px solid var(--primary-color, #03a9f4);
    outline-offset: 2px;
  }
  .banner {
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color);
    border-radius: 12px;
    margin-bottom: 18px;
    padding: 18px 20px;
  }
  .banner h2 {
    font-size: 18px;
    font-weight: 600;
    margin-bottom: 4px;
  }
  .banner p {
    color: var(--secondary-text-color);
    font-size: 14px;
    line-height: 1.5;
  }
  .banner[data-state="error"] {
    border-color: var(--error-color, #c62828);
  }
  .guide-grid {
    align-items: start;
    display: grid;
    gap: 18px;
    grid-template-columns: minmax(230px, 290px) minmax(0, 1fr);
    margin-bottom: 22px;
  }
  .steps-card,
  .detail-card,
  .devices {
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color);
    border-radius: 12px;
    padding: 20px;
  }
  .detail-card {
    border-color: var(--primary-color, #03a9f4);
    box-shadow: 0 2px 10px rgba(3, 169, 244, 0.08);
    min-width: 0;
  }
  .detail-card:focus-visible {
    outline: 2px solid var(--primary-color, #03a9f4);
    outline-offset: 2px;
  }
  .devices {
    scroll-margin-top: 16px;
  }
  .devices:focus-visible {
    outline: 2px solid var(--primary-color, #03a9f4);
    outline-offset: 2px;
  }
  .section-title,
  .devices h2 {
    font-size: 16px;
    font-weight: 600;
    margin-bottom: 12px;
  }
  .steps-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .step {
    align-items: flex-start;
    border: 1px solid transparent;
    border-radius: 10px;
    display: flex;
    gap: 10px;
    padding: 10px;
  }
  .step--active {
    background: var(--secondary-background-color);
    border-color: var(--primary-color, #03a9f4);
  }
  .step-number {
    align-items: center;
    background: var(--secondary-background-color);
    border-radius: 50%;
    display: grid;
    flex: none;
    font-size: 12px;
    font-weight: 600;
    height: 24px;
    margin-top: 1px;
    place-items: center;
    width: 24px;
  }
  .step--active .step-number {
    background: var(--primary-color, #03a9f4);
    color: var(--text-primary-color, #fff);
  }
  .step--done .step-number {
    background: var(--success-color, #2e7d32);
    color: #fff;
  }
  .step--error .step-number {
    background: var(--error-color, #c62828);
    color: #fff;
  }
  .step-copy {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .step-label {
    font-size: 14px;
    font-weight: 500;
    line-height: 1.35;
  }
  .step--active .step-label {
    font-weight: 600;
  }
  .step-state {
    color: var(--secondary-text-color);
    font-size: 12px;
  }
  .step--done .step-state {
    color: var(--success-color, #2e7d32);
  }
  .step--error .step-state {
    color: var(--error-color, #c62828);
    font-weight: 600;
  }
  .detail-head {
    align-items: flex-start;
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    justify-content: space-between;
    margin-bottom: 10px;
  }
  .step-pill {
    background: var(--secondary-background-color);
    border-radius: 999px;
    color: var(--primary-color, #03a9f4);
    display: inline-block;
    font-size: 12px;
    font-weight: 600;
    margin-bottom: 6px;
    padding: 3px 10px;
  }
  .detail-title {
    font-size: 18px;
    font-weight: 600;
    line-height: 1.35;
  }
  .detail-body {
    color: var(--primary-text-color);
    font-size: 14px;
    line-height: 1.55;
    margin-bottom: 12px;
  }
  .muted {
    color: var(--secondary-text-color);
    font-size: 13px;
    line-height: 1.5;
  }
  .btn {
    background: transparent;
    border: 1px solid var(--primary-color, #03a9f4);
    border-radius: 8px;
    color: var(--primary-color, #03a9f4);
    cursor: pointer;
    font-size: 14px;
    font-weight: 500;
    min-height: 40px;
    padding: 0 16px;
  }
  .btn:hover:not(:disabled) {
    background: var(--secondary-background-color);
  }
  .btn--primary {
    background: var(--primary-color, #03a9f4);
    border-color: var(--primary-color, #03a9f4);
    color: var(--text-primary-color, #fff);
  }
  .btn--primary:hover:not(:disabled) {
    background: var(--primary-color, #03a9f4);
    filter: brightness(0.95);
  }
  .btn--ghost {
    border-color: var(--divider-color);
    color: var(--primary-text-color);
  }
  .btn:disabled {
    cursor: default;
    opacity: 0.55;
  }
  a.btn {
    align-items: center;
    display: inline-flex;
    justify-content: center;
    text-decoration: none;
  }
  .detail-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 14px;
  }
  .snippet-block {
    margin-top: 4px;
  }
  .snippet {
    background: var(--secondary-background-color);
    border: 1px solid var(--divider-color);
    border-radius: 8px;
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo,
      monospace;
    font-size: 13px;
    line-height: 1.5;
    margin: 12px 0 0;
    overflow-x: auto;
    padding: 12px 14px;
    white-space: pre;
  }
  .snippet-actions {
    align-items: center;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 12px;
  }
  .copy-feedback {
    color: var(--success-color, #2e7d32);
    font-size: 13px;
  }
  .copy-feedback[data-state="error"] {
    color: var(--error-color, #c62828);
  }
  .auto-detect {
    align-items: center;
    background: var(--secondary-background-color);
    border: 1px solid var(--divider-color);
    border-radius: 8px;
    color: var(--primary-text-color);
    display: flex;
    font-size: 13px;
    gap: 8px;
    margin-top: 14px;
    padding: 8px 10px;
  }
  .auto-dot {
    animation: pulse 1.6s ease-in-out infinite;
    background: var(--primary-color, #03a9f4);
    border-radius: 50%;
    flex: none;
    height: 8px;
    width: 8px;
  }
  @keyframes pulse {
    0%,
    100% {
      opacity: 1;
    }
    50% {
      opacity: 0.35;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .auto-dot {
      animation: none;
    }
  }
  .notice {
    border: 1px solid var(--divider-color);
    border-radius: 8px;
    font-size: 13px;
    line-height: 1.5;
    margin-top: 12px;
    padding: 10px 12px;
  }
  .notice--info {
    background: var(--secondary-background-color);
  }
  .notice--warning {
    border-color: var(--warning-color, #b26a00);
    color: var(--warning-color, #b26a00);
  }
  .notice--success {
    border-color: var(--success-color, #2e7d32);
    color: var(--success-color, #2e7d32);
  }
  .notice--error {
    border-color: var(--error-color, #c62828);
    color: var(--error-color, #c62828);
  }
  .section-head {
    align-items: baseline;
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
    margin-bottom: 12px;
  }
  .section-head h2 {
    margin-bottom: 0;
  }
  .empty-devices {
    border: 1px solid var(--divider-color);
    border-radius: 10px;
    padding: 18px;
  }
  .empty-title {
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 14px;
    text-align: center;
  }
  .empty-grid {
    display: grid;
    gap: 12px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .empty-card {
    border: 1px solid var(--divider-color);
    border-radius: 10px;
    padding: 14px 16px;
  }
  .empty-card h3 {
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 6px;
  }
  .empty-card p {
    color: var(--secondary-text-color);
    font-size: 13px;
    line-height: 1.5;
  }
  .external-link {
    color: var(--primary-color, #03a9f4);
    display: inline-block;
    font-size: 13px;
    font-weight: 500;
    margin-top: 10px;
    text-decoration: none;
  }
  .external-link:hover {
    text-decoration: underline;
  }
  .device-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .device-card {
    align-items: center;
    border: 1px solid var(--divider-color);
    border-radius: 10px;
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
    padding: 14px 16px;
  }
  button.device-card {
    background: var(--card-background-color, #fff);
    color: var(--primary-text-color);
    cursor: pointer;
    font: inherit;
    text-align: left;
    width: 100%;
  }
  button.device-card:hover {
    border-color: var(--primary-color, #03a9f4);
  }
  .device-card--ready {
    background: var(--secondary-background-color);
    border-color: var(--primary-color, #03a9f4);
    color: var(--primary-text-color);
  }
  .reconfigure-row {
    background: var(--primary-color, #03a9f4);
    border-radius: 8px;
    color: var(--text-primary-color, #fff);
    font-size: 13.5px;
    font-weight: 600;
    padding: 8px 12px;
    text-align: center;
    width: 100%;
  }
  .device-main {
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
  }
  .device-name {
    font-size: 14px;
    font-weight: 600;
    word-break: break-word;
  }
  .device-meta {
    color: var(--secondary-text-color);
    font-size: 12.5px;
    word-break: break-word;
  }
  .badge {
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    padding: 4px 10px;
    white-space: nowrap;
  }
  .badge--pending {
    background: var(--secondary-background-color);
    color: var(--secondary-text-color);
  }
  .badge--ready {
    background: var(--success-color, #2e7d32);
    color: #fff;
  }
  .back-row {
    margin-bottom: 12px;
  }
  .device-page {
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color);
    border-radius: 12px;
    padding: 22px;
  }
  .device-page-head {
    align-items: flex-start;
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
    margin-bottom: 12px;
  }
  .device-page-title {
    font-size: 22px;
    font-weight: 600;
    line-height: 1.3;
    margin-top: 4px;
    word-break: break-word;
  }
  .device-page-title:focus-visible {
    outline: 2px solid var(--primary-color, #03a9f4);
    outline-offset: 2px;
  }
  .device-info-grid {
    display: grid;
    gap: 12px;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    margin: 16px 0;
  }
  .info-item {
    border: 1px solid var(--divider-color);
    border-radius: 10px;
    padding: 12px;
  }
  .info-label {
    color: var(--secondary-text-color);
    font-size: 12px;
    letter-spacing: 0.03em;
    text-transform: uppercase;
  }
  .info-value {
    font-size: 14px;
    font-weight: 500;
    margin-top: 4px;
    word-break: break-word;
  }
  .device-page-actions {
    align-items: center;
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    margin-top: 16px;
  }
  .support-contact {
    margin-top: 18px;
  }
  .support-email {
    color: var(--primary-color, #03a9f4);
    display: inline-block;
    font-size: 24px;
    font-weight: 600;
    margin-top: 4px;
    text-decoration: none;
    word-break: break-all;
  }
  .support-email:hover {
    text-decoration: underline;
  }
  .support-actions {
    align-items: center;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 14px;
  }
  .support-response {
    margin-top: 12px;
  }
  .support-section {
    border-top: 1px solid var(--divider-color);
    margin-top: 22px;
    padding-top: 20px;
  }
  .support-section-title {
    font-size: 18px;
    font-weight: 600;
    margin-bottom: 8px;
  }
  .state-screen {
    margin: 48px auto;
    max-width: 560px;
  }
  .state-card {
    background: var(--card-background-color, #fff);
    border: 1px solid var(--divider-color);
    border-radius: 12px;
    padding: 28px;
    text-align: center;
  }
  .state-card h1 {
    font-size: 22px;
    margin-bottom: 8px;
  }
  .state-card h2 {
    font-size: 18px;
    margin-bottom: 8px;
  }
  .state-card p {
    color: var(--secondary-text-color);
    font-size: 14px;
    line-height: 1.5;
    margin-bottom: 16px;
  }
  .modal-backdrop {
    align-items: center;
    background: rgba(0, 0, 0, 0.45);
    display: flex;
    inset: 0;
    justify-content: center;
    padding: 20px;
    position: fixed;
    z-index: 20;
  }
  .modal {
    background: var(--card-background-color, #fff);
    border-radius: 12px;
    box-shadow: 0 12px 40px rgba(0, 0, 0, 0.25);
    color: var(--primary-text-color);
    max-height: 86vh;
    overflow-y: auto;
    padding: 24px;
    width: min(660px, 100%);
  }
  .modal:focus-visible {
    outline: 2px solid var(--primary-color, #03a9f4);
    outline-offset: 2px;
  }
  .modal-head {
    align-items: flex-start;
    display: flex;
    gap: 12px;
    justify-content: space-between;
    margin-bottom: 14px;
  }
  .modal-head h2 {
    font-size: 20px;
    font-weight: 600;
    line-height: 1.3;
  }
  .icon-btn {
    background: transparent;
    border: 1px solid var(--divider-color);
    border-radius: 50%;
    color: var(--primary-text-color);
    cursor: pointer;
    flex: none;
    font-size: 16px;
    height: 36px;
    width: 36px;
  }
  .icon-btn:hover {
    background: var(--secondary-background-color);
  }
  .tutorial-steps {
    display: flex;
    flex-direction: column;
    gap: 14px;
    margin: 0;
    padding-left: 20px;
  }
  .tutorial-steps h3 {
    font-size: 15px;
    font-weight: 600;
    margin-bottom: 4px;
  }
  .tutorial-steps p {
    color: var(--primary-text-color);
    font-size: 13.5px;
    line-height: 1.55;
  }
  .tutorial-steps code {
    background: var(--secondary-background-color);
    border-radius: 4px;
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo,
      monospace;
    font-size: 13px;
    padding: 2px 5px;
  }
  .hint-box {
    border: 1px solid var(--warning-color, #b26a00);
    border-radius: 8px;
    font-size: 13px;
    margin-top: 12px;
    padding: 10px 12px;
  }
  .hint-box strong {
    display: block;
    margin-bottom: 6px;
  }
  .hint-box ul {
    display: flex;
    flex-direction: column;
    gap: 4px;
    line-height: 1.5;
    margin: 0;
    padding-left: 18px;
  }
  .modal-actions {
    display: flex;
    gap: 10px;
    justify-content: flex-end;
    margin-top: 18px;
  }
  @media (max-width: 760px) {
    .page {
      padding: 16px 14px 40px;
    }
    .guide-grid {
      grid-template-columns: 1fr;
    }
    .empty-grid {
      grid-template-columns: 1fr;
    }
    .detail-head {
      flex-direction: column;
    }
    .modal {
      padding: 18px;
    }
  }
`;

class EzaiotPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._status = null;
    this._statusJson = null;
    this._loading = false;
    this._rechecking = false;
    this._polling = false;
    this._loadError = null;
    this._connectionLost = false;
    this._tutorialOpen = false;
    this._returnFocusToTrigger = false;
    this._view = "home";
    this._selectedDeviceId = null;
    this._pendingFocus = null;
    this._restarting = false;
    this._restartCalling = false;
    this._restartError = null;
    this._diagnosticsBusy = false;
    this._diagnosticsError = null;
    this._diagnosticsFeedback = null;
    this._emailCopyFeedback = null;
    this._pollTimer = null;
    this._copyFeedbackTimer = null;
    this._emailCopyTimer = null;
    this._onVisibilityChange = () => {
      if (
        typeof document !== "undefined" &&
        document.visibilityState !== "hidden"
      ) {
        this._poll();
      }
    };
    this._render();
  }

  connectedCallback() {
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", this._onVisibilityChange);
    }
    if (this._pollTimer === null) {
      this._pollTimer = window.setInterval(
        () => this._poll(),
        POLL_INTERVAL_MS,
      );
    }
    if (
      this._hass &&
      !this._status &&
      !this._loading &&
      !this._loadError &&
      this._hass.connected !== false
    ) {
      this._loadStatus();
    }
  }

  disconnectedCallback() {
    if (typeof document !== "undefined") {
      document.removeEventListener(
        "visibilitychange",
        this._onVisibilityChange,
      );
    }
    if (this._pollTimer !== null) {
      window.clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
    this._clearCopyFeedbackTimer();
    this._clearEmailCopyTimer();
  }

  set hass(hass) {
    const first = this._hass === null;
    const wasDisconnected = this._connectionLost;
    this._hass = hass;
    const connected = !hass || hass.connected !== false;
    if (first) {
      if (connected) {
        this._loadStatus();
      } else {
        this._connectionLost = true;
        this._tutorialOpen = false;
        this._render();
      }
      return;
    }
    if (!connected) {
      if (!this._connectionLost) {
        this._connectionLost = true;
        this._tutorialOpen = false;
        this._render();
      }
      return;
    }
    if (wasDisconnected) {
      this._connectionLost = false;
      this._loadStatus();
    }
  }

  async _loadStatus() {
    if (!this._hass || this._loading || this._rechecking) {
      return;
    }
    if (this._hass.connected === false) {
      this._connectionLost = true;
      this._tutorialOpen = false;
      this._render();
      return;
    }
    this._loading = true;
    this._loadError = null;
    this._render();
    try {
      const payload = await this._hass.callWS({ type: STATUS_COMMAND });
      this._applyPayload(payload);
      this._connectionLost = false;
      this._restarting = false;
      this._restartCalling = false;
      this._restartError = null;
    } catch (error) {
      this._status = null;
      this._statusJson = null;
      this._loadError = STRINGS.loadErrorBody;
      this._connectionLost = this._hass?.connected === false;
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _applyPayload(payload) {
    const normalized = normalizePayload(payload);
    if (!normalized) {
      this._status = null;
      this._statusJson = null;
      this._loadError = STRINGS.invalidResponse;
      return false;
    }
    this._status = normalized;
    this._statusJson = JSON.stringify(normalized);
    this._loadError = null;
    return true;
  }

  async _recheck() {
    if (
      !this._hass ||
      this._rechecking ||
      this._loading ||
      this._restarting ||
      this._restartCalling
    ) {
      return;
    }
    if (this._hass.connected === false) {
      this._connectionLost = true;
      this._render();
      return;
    }
    this._rechecking = true;
    this._setRecheckBusy(true);
    const previousJson = this._statusJson;
    const hadRestartError = Boolean(this._restartError);
    this._restartError = null;
    try {
      const payload = await this._hass.callWS({ type: RECHECK_COMMAND });
      this._applyPayload(payload);
      if (this._statusJson !== previousJson || hadRestartError) {
        this._render();
      }
    } catch (error) {
      this._status = null;
      this._statusJson = null;
      this._loadError = STRINGS.loadErrorBody;
      this._connectionLost = this._hass?.connected === false;
      this._restartError = null;
      this._render();
    } finally {
      this._rechecking = false;
      this._setRecheckBusy(false);
    }
  }

  async _poll() {
    if (
      !this.isConnected ||
      !this._hass ||
      this._hass.connected === false ||
      this._loading ||
      this._rechecking ||
      this._polling ||
      this._restartCalling ||
      this._tutorialOpen
    ) {
      return;
    }
    if (
      typeof document !== "undefined" &&
      document.visibilityState === "hidden"
    ) {
      return;
    }
    if (!this._status || !isPollableState(this._status.state)) {
      return;
    }
    this._polling = true;
    try {
      const payload = await this._hass.callWS({ type: STATUS_COMMAND });
      const normalized = normalizePayload(payload);
      if (!normalized) {
        return;
      }
      const nextJson = JSON.stringify(normalized);
      if (this._restarting) {
        const stillWaiting =
          normalized.state === "step3" &&
          normalized.restart.requested === true;
        this._status = normalized;
        this._statusJson = nextJson;
        this._loadError = null;
        if (stillWaiting) {
          return;
        }
        this._restarting = false;
        this._restartError = null;
        this._render();
        return;
      }
      if (nextJson !== this._statusJson) {
        this._status = normalized;
        this._statusJson = nextJson;
        this._loadError = null;
        this._render();
      }
    } catch (error) {
      this._status = null;
      this._statusJson = null;
      this._loadError = STRINGS.loadErrorBody;
      this._connectionLost = this._hass?.connected === false;
      this._render();
    } finally {
      this._polling = false;
    }
  }

  _retry() {
    if (
      this._hass &&
      this._hass.connected !== false &&
      !this._restartCalling
    ) {
      this._connectionLost = false;
      this._loadStatus();
    }
  }

  _closeTutorial() {
    if (!this._tutorialOpen) {
      return;
    }
    this._tutorialOpen = false;
    this._returnFocusToTrigger = true;
    this._render();
  }

  _selectedDevice() {
    const devices = this._status?.devices ?? [];
    if (!this._selectedDeviceId) {
      return null;
    }
    return (
      devices.find(
        (device) => device.device_id === this._selectedDeviceId,
      ) ?? null
    );
  }

  _openDevice(index) {
    const device = this._status?.devices?.[index];
    if (!device || device.status !== "ready" || !device.device_id) {
      return;
    }
    this._selectedDeviceId = device.device_id;
    this._view = "device";
    this._pendingFocus = "device-title";
    this._render();
  }

  _openSupport() {
    if (!this._status) {
      return;
    }
    this._view = "support";
    this._selectedDeviceId = null;
    this._pendingFocus = "support-title";
    this._diagnosticsError = null;
    this._diagnosticsFeedback = null;
    this._emailCopyFeedback = null;
    this._clearEmailCopyTimer();
    this._render();
  }

  _goHome() {
    const fromSupport = this._view === "support";
    this._view = "home";
    this._selectedDeviceId = null;
    this._pendingFocus = fromSupport ? "support-entry" : "devices";
    this._render();
  }

  _scrollToDevices() {
    const section = this.shadowRoot.querySelector(
      '[data-role="devices-section"]',
    );
    if (!section) {
      return;
    }
    if (typeof section.scrollIntoView === "function") {
      section.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    if (typeof section.focus === "function") {
      section.focus({ preventScroll: true });
    }
  }

  _navigateToZha(link, event) {
    if (
      event &&
      (event.defaultPrevented ||
        (typeof event.button === "number" && event.button !== 0) ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey)
    ) {
      return;
    }
    if (event && typeof event.preventDefault === "function") {
      event.preventDefault();
    }
    const href = link.getAttribute("href");
    if (!href) {
      return;
    }
    if (
      typeof history !== "undefined" &&
      typeof history.pushState === "function"
    ) {
      history.pushState(null, "", href);
    }
    if (
      typeof window !== "undefined" &&
      typeof window.dispatchEvent === "function" &&
      typeof CustomEvent === "function"
    ) {
      window.dispatchEvent(
        new CustomEvent("location-changed", { detail: { replace: false } }),
      );
    } else if (typeof window !== "undefined" && window.location) {
      window.location.assign(href);
    }
  }

  async _restartHomeAssistant() {
    if (
      !this._hass ||
      this._restarting ||
      this._restartCalling ||
      this._hass.user?.is_admin !== true
    ) {
      return;
    }
    if (this._hass.connected === false) {
      this._connectionLost = true;
      this._render();
      return;
    }
    this._restartCalling = true;
    this._restartError = null;
    this._render();
    try {
      const result = await this._hass.callWS({ type: RESTART_COMMAND });
      this._restartCalling = false;
      this._restarting = true;
      if (this._status) {
        const restart =
          result?.restart &&
          typeof result.restart === "object" &&
          !Array.isArray(result.restart)
            ? result.restart
            : null;
        this._status = {
          ...this._status,
          restart: {
            requested: restart?.requested !== false,
            requested_at:
              typeof restart?.requested_at === "string"
                ? restart.requested_at
                : this._status.restart.requested_at,
            last_restart_at:
              typeof restart?.last_restart_at === "string"
                ? restart.last_restart_at
                : this._status.restart.last_restart_at,
          },
        };
        this._statusJson = JSON.stringify(this._status);
      }
      this._render();
    } catch (error) {
      this._restartCalling = false;
      if (this._hass?.connected === false) {
        this._restarting = true;
      } else {
        this._restartError = restartErrorMessage(error?.code);
      }
      this._render();
    }
  }

  _renderStateScreen(title, body, showRetry = true) {
    this.shadowRoot.innerHTML = `<style>${STYLES}</style>
      <div class="page">
        <div class="state-screen">
          <div class="state-card">
            <h1>${escapeHtml(STRINGS.appTitle)}</h1>
            <h2>${escapeHtml(title)}</h2>
            <p>${escapeHtml(body)}</p>
            ${
              showRetry
                ? `<button type="button" class="btn btn--primary" data-action="retry">
              ${escapeHtml(STRINGS.retry)}
            </button>`
                : ""
            }
          </div>
        </div>
      </div>`;
    this._bindEvents();
  }

  _render() {
    this._clearCopyFeedbackTimer();
    if (!this.shadowRoot) {
      return;
    }
    const disconnected =
      this._connectionLost || (this._hass && this._hass.connected === false);
    if (disconnected) {
      this._tutorialOpen = false;
      if (this._restarting || this._status?.restart?.requested === true) {
        this._renderStateScreen(
          STRINGS.restartWaiting.title,
          STRINGS.restartWaiting.body,
          false,
        );
      } else {
        this._renderStateScreen(
          STRINGS.connectionLostTitle,
          STRINGS.connectionLostBody,
        );
      }
      return;
    }
    if (!this._status) {
      if (this._loadError) {
        this._tutorialOpen = false;
        this._renderStateScreen(
          STRINGS.loadErrorTitle,
          this._loadError || STRINGS.loadErrorBody,
        );
        return;
      }
      this.shadowRoot.innerHTML = `<style>${STYLES}</style>
        <div class="page">
          <div class="state-screen">
            <div class="state-card">
              <h1>${escapeHtml(STRINGS.appTitle)}</h1>
              <p>${escapeHtml(STRINGS.loading)}</p>
            </div>
          </div>
        </div>`;
      return;
    }

    const status = this._status;
    if (this._view === "device") {
      this.shadowRoot.innerHTML = this._deviceViewHtml(status);
    } else if (this._view === "support") {
      this.shadowRoot.innerHTML = this._supportViewHtml(status);
    } else {
      const activeIndex = activeStepIndex(status);
      const detail = detailKind(status);
      const banner = this._bannerFor(status);
      this.shadowRoot.innerHTML = `<style>${STYLES}</style>
        <div class="page">
          ${this._headerHtml(status)}
          <main>
            <section class="banner" data-state="${escapeHtml(status.state)}" aria-live="polite">
              <h2>${escapeHtml(banner.title)}</h2>
              <p>${escapeHtml(banner.subtitle)}</p>
            </section>
            <div class="guide-grid">
              <aside class="steps-card" aria-label="${escapeHtml(STRINGS.stepsHeading)}">
                <h2 class="section-title">${escapeHtml(STRINGS.stepsHeading)}</h2>
                <ol class="steps-list">${this._stepsHtml(status, activeIndex)}</ol>
              </aside>
              <section class="detail-card" data-detail="${escapeHtml(detail)}" aria-live="polite">
                ${this._detailHtml(status, detail, activeIndex)}
              </section>
            </div>
            <section class="devices" data-role="devices-section" tabindex="-1" aria-label="${escapeHtml(STRINGS.devices.heading)}">
              ${this._devicesHtml(status)}
            </section>
          </main>
          ${this._tutorialOpen ? this._tutorialHtml() : ""}
        </div>`;
    }

    const amazonLink = this.shadowRoot.querySelector(
      '[data-role="amazon-link"]',
    );
    if (amazonLink) {
      amazonLink.href = buildAmazonUrl(status.links.amazon_url);
    }
    this._bindEvents();
    this._afterRenderFocus();
  }

  _subtitle(status) {
    return status.version
      ? STRINGS.subtitle + " · " + STRINGS.version(status.version)
      : STRINGS.subtitle;
  }

  _bannerFor(status) {
    if (status.state === "scenario_a") {
      return status.yaml.status === "configured"
        ? STRINGS.banners.scenarioARestart
        : STRINGS.banners.scenarioA;
    }
    if (status.state === "step2") {
      return STRINGS.banners.step2(status.devices.length);
    }
    if (status.state === "step3") {
      return STRINGS.banners.step3;
    }
    if (status.state === "step4") {
      return STRINGS.banners.step4;
    }
    return STRINGS.banners.error;
  }

  _stepsHtml(status, activeIndex) {
    const order = [
      "release_quirks",
      "configure_yaml",
      "restart",
      "reconfigure",
    ];
    return order
      .map((key, index) => {
        const stepState = status.steps[key] || "todo";
        const classes = ["step", "step--" + stepState];
        if (index === activeIndex) {
          classes.push("step--active");
        }
        const current = index === activeIndex ? ' aria-current="step"' : "";
        const number = stepState === "done" ? "✓" : String(index + 1);
        return `<li class="${classes.join(" ")}"${current}>
          <span class="step-number" aria-hidden="true">${number}</span>
          <span class="step-copy">
            <span class="step-label">${escapeHtml(STRINGS.stepLabels[key])}</span>
            <span class="step-state">${escapeHtml(STRINGS.stepStateLabels[stepState])}</span>
          </span>
        </li>`;
      })
      .join("");
  }

  _recheckButtonHtml() {
    const busy =
      this._rechecking ||
      this._loading ||
      this._restarting ||
      this._restartCalling ||
      this._status?.restart?.requested === true;
    const label = this._rechecking ? STRINGS.rechecking : STRINGS.recheck;
    return `<button type="button" class="btn btn--ghost recheck-btn" data-action="recheck"${busy ? " disabled" : ""}>
      <span data-recheck-label>${escapeHtml(label)}</span>
    </button>`;
  }

  _detailHtml(status, detail, activeIndex) {
    const header = (title) => `<div class="detail-head">
      <div>
        <span class="step-pill">${escapeHtml(STRINGS.currentStep(activeIndex + 1))}</span>
        <h2 class="detail-title">${escapeHtml(title)}</h2>
      </div>
      ${this._recheckButtonHtml()}
    </div>`;

    if (detail === "error") {
      return (
        header(STRINGS.errorCard.title) +
        `<p class="detail-body">${escapeHtml(errorMessage(status.error))}</p>
        <p class="muted">${escapeHtml(STRINGS.errorCard.hint)}</p>`
      );
    }
    if (detail === "step3") {
      const isAdmin = this._hass?.user?.is_admin === true;
      const restartBusy =
        this._restarting ||
        this._restartCalling ||
        status.restart?.requested === true;
      const progress = restartBusy
        ? `<p class="notice notice--info" role="status">${escapeHtml(
            this._restarting || this._restartCalling
              ? STRINGS.step3.restarting
              : STRINGS.step3.requested,
          )}</p>`
        : "";
      const error = this._restartError
        ? `<p class="notice notice--error" role="alert">${escapeHtml(
            this._restartError,
          )}</p>`
        : "";
      const action = isAdmin
        ? `<div class="detail-actions">
            <button type="button" class="btn btn--primary" data-action="restart"${
              restartBusy ? " disabled" : ""
            }>
              ${escapeHtml(
                restartBusy ? STRINGS.step3.restarting : STRINGS.step3.restart,
              )}
            </button>
          </div>`
        : `<p class="notice notice--info">${escapeHtml(
            STRINGS.step3.adminOnly,
          )}</p>`;
      return (
        header(STRINGS.step3.title) +
        `<p class="detail-body">${escapeHtml(STRINGS.step3.body)}</p>
        <p class="muted">${escapeHtml(STRINGS.step3.onlyCoreNote)}</p>
        ${progress}
        ${error}
        ${action}`
      );
    }
    if (detail === "step4") {
      return (
        header(STRINGS.step4.title) +
        `<p class="detail-body">${escapeHtml(STRINGS.step4.body)}</p>
        <div class="detail-actions">
          <button type="button" class="btn btn--primary" data-action="go-to-devices">
            ${escapeHtml(STRINGS.step4.goToDevices)}
          </button>
        </div>`
      );
    }

    const releaseProblem =
      status.steps.release_quirks === "error"
        ? `<p class="notice notice--warning">
            ${escapeHtml(STRINGS.yamlCard.releaseProblem)}
            ${escapeHtml(releaseErrorMessage(status))}
          </p>`
        : "";
    return (
      header(STRINGS.yamlCard.title) +
      `<p class="detail-body">${escapeHtml(STRINGS.yamlCard.description)}</p>
      <div class="snippet-block" data-copy-container="card">
        <pre class="snippet" tabindex="0">${escapeHtml(YAML_SNIPPET)}</pre>
        <div class="snippet-actions">
          <button type="button" class="btn btn--primary" data-action="copy-yaml">
            ${escapeHtml(STRINGS.yamlCard.copyYaml)}
          </button>
          <button type="button" class="btn" data-action="open-tutorial">
            ${escapeHtml(STRINGS.yamlCard.howTo)}
          </button>
          <span class="copy-feedback" data-copy-feedback role="status" aria-live="polite"></span>
        </div>
      </div>
      <p class="auto-detect" role="status">
        <span class="auto-dot" aria-hidden="true"></span>
        <span>${escapeHtml(STRINGS.yamlCard.autoDetect)}</span>
      </p>
      ${this._yamlNoticeHtml(status.yaml)}
      ${releaseProblem}`
    );
  }

  _yamlNoticeHtml(yaml) {
    if (yaml.status === "configured") {
      return `<p class="notice notice--success">${escapeHtml(STRINGS.yamlCard.yamlConfigured)}</p>`;
    }
    if (yaml.status === "mismatch") {
      return `<p class="notice notice--warning">${escapeHtml(STRINGS.yamlCard.yamlMismatch(yaml.expected_path))}</p>`;
    }
    if (yaml.status === "unreadable") {
      return `<p class="notice notice--warning">${escapeHtml(STRINGS.yamlCard.yamlUnreadable)}</p>`;
    }
    return `<p class="notice notice--info">${escapeHtml(STRINGS.yamlCard.yamlMissing)}</p>`;
  }

  _devicesHtml(status) {
    const subtitle =
      status.state === "scenario_a"
        ? STRINGS.devices.emptySubtitle
        : STRINGS.devices.pairedCount(status.devices.length);
    const heading = `<div class="section-head">
      <h2>${escapeHtml(STRINGS.devices.heading)}</h2>
      <span class="muted">${escapeHtml(subtitle)}</span>
    </div>`;

    if (status.state === "scenario_a") {
      return (
        heading +
        `<div class="empty-devices">
          <p class="empty-title">${escapeHtml(STRINGS.devices.emptyTitle)}</p>
          <div class="empty-grid">
            <div class="empty-card">
              <h3>${escapeHtml(STRINGS.devices.hasDeviceTitle)}</h3>
              <p>${escapeHtml(STRINGS.devices.hasDeviceBody)}</p>
            </div>
            <div class="empty-card">
              <h3>${escapeHtml(STRINGS.devices.noDeviceTitle)}</h3>
              <p>${escapeHtml(STRINGS.devices.noDeviceBody)}</p>
              <a class="external-link" data-role="amazon-link" target="_blank" rel="noopener noreferrer">
                ${escapeHtml(STRINGS.devices.amazonLink)}
              </a>
            </div>
          </div>
        </div>`
      );
    }

    if (status.devices.length === 0) {
      return (
        heading +
        `<p class="muted">${escapeHtml(STRINGS.devices.noDevices)}</p>`
      );
    }

    const cards = status.devices
      .map((device, index) => {
        const ready = device.status === "ready";
        const actionable =
          status.state === "step4" && ready && Boolean(device.device_id);
        const badgeClass = ready ? "badge--ready" : "badge--pending";
        const badgeLabel = ready
          ? STRINGS.devices.ready
          : STRINGS.devices.pending;
        const content = `
          <span class="device-main">
            <strong class="device-name">${escapeHtml(device.name)}</strong>
            <span class="device-meta">${escapeHtml(formatDeviceMeta(device))}</span>
          </span>
          <span class="badge ${badgeClass}">${escapeHtml(badgeLabel)}</span>
          ${
            actionable
              ? `<span class="reconfigure-row">${escapeHtml(
                  STRINGS.devices.reconfigure,
                )}</span>`
              : ""
          }`;
        if (actionable) {
          return `<button type="button" class="device-card device-card--ready" data-action="open-device" data-device-index="${index}">
            ${content}
          </button>`;
        }
        return `<div class="device-card">${content}</div>`;
      })
      .join("");
    return heading + `<div class="device-list">${cards}</div>`;
  }

  _deviceViewHtml(status) {
    const device = this._selectedDevice();
    const header = this._headerHtml(status);

    let content;
    if (!device) {
      content = `<section class="device-page" aria-live="polite">
        <h2 class="device-page-title" data-role="device-title" tabindex="-1">
          ${escapeHtml(STRINGS.devicePage.missingTitle)}
        </h2>
        <p class="detail-body">${escapeHtml(STRINGS.devicePage.missingBody)}</p>
      </section>`;
    } else {
      const zhaUrl = buildZhaDeviceUrl(device.device_id);
      const ready = device.status === "ready";
      const statusLabel = ready
        ? STRINGS.devicePage.statusReady
        : STRINGS.devicePage.statusPending;
      const badgeClass = ready ? "badge--ready" : "badge--pending";
      const action = zhaUrl
        ? `<div class="device-page-actions">
            <a class="btn btn--primary" data-role="zha-link" href="${escapeHtml(zhaUrl)}">
              ${escapeHtml(STRINGS.devicePage.reconfigure)}
            </a>
            <span class="muted">${escapeHtml(STRINGS.devicePage.deepLinkNote)}</span>
          </div>`
        : `<p class="notice notice--warning">${escapeHtml(
            STRINGS.devicePage.invalidLink,
          )}</p>`;
      content = `<section class="device-page" aria-labelledby="ezaiot-device-title">
        <div class="device-page-head">
          <div>
            <span class="step-pill">${escapeHtml(STRINGS.devicePage.eyebrow)}</span>
            <h2 class="device-page-title" id="ezaiot-device-title" data-role="device-title" tabindex="-1">
              ${escapeHtml(device.name)}
            </h2>
          </div>
          <span class="badge ${badgeClass}">${escapeHtml(statusLabel)}</span>
        </div>
        <div class="device-info-grid">
          <div class="info-item">
            <div class="info-label">${escapeHtml(STRINGS.devicePage.manufacturer)}</div>
            <div class="info-value">${escapeHtml(device.manufacturer || "—")}</div>
          </div>
          <div class="info-item">
            <div class="info-label">${escapeHtml(STRINGS.devicePage.model)}</div>
            <div class="info-value">${escapeHtml(device.model || "—")}</div>
          </div>
          <div class="info-item">
            <div class="info-label">${escapeHtml(STRINGS.devicePage.entities)}</div>
            <div class="info-value">${escapeHtml(formatEntityCount(device.entity_count))}</div>
          </div>
          <div class="info-item">
            <div class="info-label">${escapeHtml(STRINGS.devicePage.status)}</div>
            <div class="info-value">${escapeHtml(statusLabel)}</div>
          </div>
        </div>
        <p class="detail-body">${escapeHtml(STRINGS.devicePage.instructions)}</p>
        <p class="muted">${escapeHtml(STRINGS.devicePage.note)}</p>
        ${action}
      </section>`;
    }

    return `<style>${STYLES}</style>
      <div class="page">
        ${header}
        <main>
          <div class="back-row">
            <button type="button" class="btn btn--ghost" data-action="back-home">
              ${escapeHtml(STRINGS.devicePage.back)}
            </button>
          </div>
          ${content}
        </main>
      </div>`;
  }

  _headerHtml(status, showSupport = true) {
    const support = showSupport
      ? `<button type="button" class="support-link" data-role="support-link" data-action="open-support">
          ${escapeHtml(STRINGS.emailSupport)}
        </button>`
      : "";
    return `<header class="app-header">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">e</span>
        <div>
          <h1>${escapeHtml(STRINGS.appTitle)}</h1>
          <p class="subtitle">${escapeHtml(this._subtitle(status))}</p>
        </div>
      </div>
      ${support}
    </header>`;
  }

  _supportViewHtml(status) {
    return `<style>${STYLES}</style>
      <div class="page">
        ${this._headerHtml(status, false)}
        <main>
          <div class="back-row">
            <button type="button" class="btn btn--ghost" data-action="back-home">
              ${escapeHtml(STRINGS.support.back)}
            </button>
          </div>
          ${this._supportContentHtml(status)}
        </main>
      </div>`;
  }

  _supportContentHtml(status) {
    const email = normalizeSupportEmail(status.links.support_email);
    const mailto = buildSupportMailto(email);
    const isAdmin = this._hass?.user?.is_admin === true;
    const copyFeedback = this._emailCopyFeedback;
    const copyState = copyFeedback
      ? ` data-state="${copyFeedback.ok ? "ok" : "error"}"`
      : "";
    const copyText = copyFeedback ? escapeHtml(copyFeedback.text) : "";
    const busy = this._diagnosticsBusy;
    const feedback = this._diagnosticsFeedback
      ? `<p class="notice notice--success" role="status" data-role="diagnostics-feedback">${escapeHtml(this._diagnosticsFeedback)}</p>`
      : "";
    const error = this._diagnosticsError
      ? `<p class="notice notice--error" role="alert" data-role="diagnostics-error">${escapeHtml(this._diagnosticsError)}</p>`
      : "";
    const diagnosticsActions = isAdmin
      ? `<div class="detail-actions">
          <button type="button" class="btn btn--primary" data-action="download-diagnostics"${busy ? " disabled" : ""}>
            ${escapeHtml(
              busy
                ? STRINGS.support.preparingDiagnostics
                : STRINGS.support.downloadDiagnostics,
            )}
          </button>
        </div>
        ${feedback}
        ${error}`
      : `<p class="notice notice--info" data-role="diagnostics-admin-only">${escapeHtml(
          STRINGS.support.diagnosticsAdminOnly,
        )}</p>`;
    return `<section class="device-page support-page" data-role="support-page" aria-labelledby="ezaiot-support-title">
      <span class="step-pill">${escapeHtml(STRINGS.support.eyebrow)}</span>
      <h2 class="device-page-title" id="ezaiot-support-title" data-role="support-title" tabindex="-1">
        ${escapeHtml(STRINGS.support.title)}
      </h2>
      <p class="detail-body support-intro">${escapeHtml(STRINGS.support.intro)}</p>
      <div class="support-contact">
        <div class="info-label">${escapeHtml(STRINGS.support.emailLabel)}</div>
        <a class="support-email" data-role="support-email" href="${escapeHtml(mailto)}">${escapeHtml(email)}</a>
        <div class="support-actions">
          <a class="btn btn--primary" data-role="write-email" href="${escapeHtml(mailto)}">${escapeHtml(STRINGS.support.writeEmail)}</a>
          <button type="button" class="btn" data-action="copy-email">${escapeHtml(STRINGS.support.copyEmail)}</button>
          <span class="copy-feedback" data-role="email-copy-feedback" role="status" aria-live="polite"${copyState}>${copyText}</span>
        </div>
        <p class="muted support-response">${escapeHtml(STRINGS.support.responseTime)}</p>
      </div>
      <div class="support-section">
        <h3 class="support-section-title">${escapeHtml(STRINGS.support.diagnosticsTitle)}</h3>
        <p class="detail-body">${escapeHtml(STRINGS.support.diagnosticsBody)}</p>
        ${diagnosticsActions}
      </div>
    </section>`;
  }

  _tutorialHtml() {
    const hints = STRINGS.tutorial.mergeHints
      .map((hint) => `<li>${escapeHtml(hint)}</li>`)
      .join("");
    return `<div class="modal-backdrop" data-role="tutorial-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="ezaiot-tutorial-title" data-role="tutorial-dialog" tabindex="-1">
        <div class="modal-head">
          <h2 id="ezaiot-tutorial-title">${escapeHtml(STRINGS.tutorial.title)}</h2>
          <button type="button" class="icon-btn" data-action="close-tutorial" aria-label="${escapeHtml(STRINGS.tutorial.close)}">✕</button>
        </div>
        <ol class="tutorial-steps">
          <li>
            <h3>${escapeHtml(STRINGS.tutorial.step1Title)}</h3>
            <p>${escapeHtml(STRINGS.tutorial.step1Body)}</p>
          </li>
          <li>
            <h3>${escapeHtml(STRINGS.tutorial.step2Title)}</h3>
            <p>${escapeHtml(STRINGS.tutorial.step2Body)} <code>${escapeHtml(STRINGS.tutorial.configPath)}</code></p>
          </li>
          <li>
            <h3>${escapeHtml(STRINGS.tutorial.step3Title)}</h3>
            <p>${escapeHtml(STRINGS.tutorial.step3Body)}</p>
            <div class="snippet-block" data-copy-container="dialog">
              <pre class="snippet" tabindex="0">${escapeHtml(YAML_SNIPPET)}</pre>
              <div class="snippet-actions">
                <button type="button" class="btn btn--primary" data-action="copy-yaml">
                  ${escapeHtml(STRINGS.yamlCard.copyYaml)}
                </button>
                <span class="copy-feedback" data-copy-feedback role="status" aria-live="polite"></span>
              </div>
            </div>
            <div class="hint-box">
              <strong>${escapeHtml(STRINGS.tutorial.mergeTitle)}</strong>
              <ul>${hints}</ul>
            </div>
          </li>
          <li>
            <h3>${escapeHtml(STRINGS.tutorial.step4Title)}</h3>
            <p>${escapeHtml(STRINGS.tutorial.step4Body)}</p>
          </li>
        </ol>
        <div class="modal-actions">
          <button type="button" class="btn" data-action="close-tutorial">
            ${escapeHtml(STRINGS.tutorial.close)}
          </button>
        </div>
      </div>
    </div>`;
  }

  _bindEvents() {
    const root = this.shadowRoot;
    root.querySelectorAll('[data-action="retry"]').forEach((button) => {
      button.addEventListener("click", () => this._retry());
    });
    root.querySelectorAll('[data-action="recheck"]').forEach((button) => {
      button.addEventListener("click", () => this._recheck());
    });
    root.querySelectorAll('[data-action="copy-yaml"]').forEach((button) => {
      button.addEventListener("click", () => this._copyYaml(button));
    });
    root.querySelectorAll('[data-action="restart"]').forEach((button) => {
      button.addEventListener("click", () => this._restartHomeAssistant());
    });
    const goToDevices = root.querySelector('[data-action="go-to-devices"]');
    if (goToDevices) {
      goToDevices.addEventListener("click", () => this._scrollToDevices());
    }
    root.querySelectorAll('[data-action="open-device"]').forEach((card) => {
      card.addEventListener("click", () => {
        const rawIndex = card.getAttribute("data-device-index");
        const index = Number(rawIndex);
        if (
          rawIndex !== null &&
          rawIndex !== "" &&
          Number.isInteger(index) &&
          index >= 0
        ) {
          this._openDevice(index);
        }
      });
    });
    root.querySelectorAll('[data-action="back-home"]').forEach((button) => {
      button.addEventListener("click", () => this._goHome());
    });
    root.querySelectorAll('[data-action="open-support"]').forEach((button) => {
      button.addEventListener("click", () => this._openSupport());
    });
    root.querySelectorAll('[data-action="copy-email"]').forEach((button) => {
      button.addEventListener("click", () => this._copyEmail());
    });
    root
      .querySelectorAll('[data-action="download-diagnostics"]')
      .forEach((button) => {
        button.addEventListener("click", () => this._downloadDiagnostics());
      });
    const zhaLink = root.querySelector('[data-role="zha-link"]');
    if (zhaLink) {
      zhaLink.addEventListener("click", (event) =>
        this._navigateToZha(zhaLink, event),
      );
    }
    const openTutorial = root.querySelector('[data-action="open-tutorial"]');
    if (openTutorial) {
      openTutorial.addEventListener("click", () => {
        this._tutorialOpen = true;
        this._returnFocusToTrigger = false;
        this._render();
      });
    }
    root.querySelectorAll('[data-action="close-tutorial"]').forEach((button) => {
      button.addEventListener("click", () => this._closeTutorial());
    });
    const backdrop = root.querySelector('[data-role="tutorial-backdrop"]');
    if (backdrop) {
      backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) {
          this._closeTutorial();
        }
      });
    }
    const dialog = root.querySelector('[data-role="tutorial-dialog"]');
    if (dialog) {
      dialog.addEventListener("keydown", (event) =>
        this._handleDialogKeydown(event, dialog),
      );
    }
  }

  _afterRenderFocus() {
    const root = this.shadowRoot;
    if (!root) {
      return;
    }
    const dialog = root.querySelector('[data-role="tutorial-dialog"]');
    if (dialog) {
      const closeButton = dialog.querySelector(
        '[data-action="close-tutorial"]',
      );
      (closeButton || dialog).focus();
      return;
    }
    if (this._pendingFocus === "device-title") {
      this._pendingFocus = null;
      const title = root.querySelector('[data-role="device-title"]');
      if (title && typeof title.focus === "function") {
        title.focus();
      }
      return;
    }
    if (this._pendingFocus === "devices") {
      this._pendingFocus = null;
      const section = root.querySelector('[data-role="devices-section"]');
      if (section && typeof section.focus === "function") {
        section.focus({ preventScroll: true });
      }
      return;
    }
    if (this._pendingFocus === "support-title") {
      this._pendingFocus = null;
      const title = root.querySelector('[data-role="support-title"]');
      if (title && typeof title.focus === "function") {
        title.focus();
      }
      return;
    }
    if (this._pendingFocus === "support-entry") {
      this._pendingFocus = null;
      const entry = root.querySelector('[data-action="open-support"]');
      if (entry && typeof entry.focus === "function") {
        entry.focus();
      }
      return;
    }
    if (this._returnFocusToTrigger) {
      this._returnFocusToTrigger = false;
      const trigger = root.querySelector('[data-action="open-tutorial"]');
      if (trigger) {
        trigger.focus();
      }
    }
  }

  _handleDialogKeydown(event, dialog) {
    if (event.key === "Escape") {
      event.preventDefault();
      this._closeTutorial();
      return;
    }
    if (event.key !== "Tab") {
      return;
    }
    const focusable = Array.from(
      dialog.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), ' +
          "select:not([disabled]), textarea:not([disabled]), " +
          '[tabindex]:not([tabindex="-1"])',
      ),
    ).filter((element) => element.getClientRects().length > 0);
    if (focusable.length === 0) {
      event.preventDefault();
      dialog.focus();
      return;
    }
    const active = this.shadowRoot.activeElement;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && (active === first || active === dialog)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  async _copyYaml(button) {
    const container =
      button.closest("[data-copy-container]") || this.shadowRoot;
    const feedback = container.querySelector("[data-copy-feedback]");
    let copied = false;
    try {
      if (
        typeof navigator !== "undefined" &&
        navigator.clipboard &&
        typeof navigator.clipboard.writeText === "function"
      ) {
        await navigator.clipboard.writeText(YAML_SNIPPET);
        copied = true;
      }
    } catch (error) {
      copied = false;
    }
    if (!copied) {
      copied = this._fallbackCopy();
    }
    if (feedback) {
      feedback.textContent = copied
        ? STRINGS.yamlCard.copied
        : STRINGS.yamlCard.copyFailed;
      feedback.dataset.state = copied ? "ok" : "error";
    }
    this._clearCopyFeedbackTimer();
    this._copyFeedbackTimer = window.setTimeout(() => {
      this._copyFeedbackTimer = null;
      if (feedback && feedback.isConnected) {
        feedback.textContent = "";
        delete feedback.dataset.state;
      }
    }, 3000);
  }

  async _copyEmail() {
    const email = normalizeSupportEmail(this._status?.links?.support_email);
    let copied = false;
    try {
      if (
        typeof navigator !== "undefined" &&
        navigator.clipboard &&
        typeof navigator.clipboard.writeText === "function"
      ) {
        await navigator.clipboard.writeText(email);
        copied = true;
      }
    } catch (error) {
      copied = false;
    }
    if (!copied) {
      copied = this._fallbackCopy(email);
    }
    this._emailCopyFeedback = {
      ok: copied,
      text: copied
        ? STRINGS.support.emailCopied
        : STRINGS.support.emailCopyFailed,
    };
    if (this._view === "support" && this._status) {
      this._render();
    }
    this._clearEmailCopyTimer();
    this._emailCopyTimer = window.setTimeout(() => {
      this._emailCopyTimer = null;
      this._emailCopyFeedback = null;
      if (this._view === "support" && this._status) {
        this._render();
      }
    }, 3000);
  }

  async _downloadDiagnostics() {
    if (
      !this._hass ||
      this._hass.user?.is_admin !== true ||
      this._diagnosticsBusy
    ) {
      return;
    }
    if (this._hass.connected === false) {
      this._connectionLost = true;
      this._render();
      return;
    }
    this._diagnosticsBusy = true;
    this._diagnosticsError = null;
    this._diagnosticsFeedback = null;
    if (this._view === "support" && this._status) {
      this._render();
    }
    try {
      const payload = await this._hass.callWS({
        type: DIAGNOSTICS_COMMAND,
      });
      const exportData = normalizeDiagnosticsResponse(payload);
      if (!exportData) {
        const invalid = new Error("Invalid diagnostics response");
        invalid.code = "diagnostics_invalid_response";
        throw invalid;
      }
      if (!this._triggerJsonDownload(exportData.filename, exportData.data)) {
        const failed = new Error("Diagnostics download failed");
        failed.code = "diagnostics_download_failed";
        throw failed;
      }
      this._diagnosticsFeedback = STRINGS.support.diagnosticsDownloaded;
    } catch (error) {
      if (this._hass?.connected === false) {
        this._connectionLost = true;
      } else {
        this._diagnosticsError = diagnosticsErrorMessage(error?.code);
      }
    } finally {
      this._diagnosticsBusy = false;
      if (this._view === "support" && this._status) {
        this._render();
      }
    }
  }

  _triggerJsonDownload(filename, data) {
    let url = null;
    try {
      const json = JSON.stringify(data, null, 2);
      const urlApi = globalThis.URL;
      if (
        typeof json !== "string" ||
        typeof Blob !== "function" ||
        !urlApi ||
        typeof urlApi.createObjectURL !== "function" ||
        typeof document === "undefined"
      ) {
        return false;
      }
      const blob = new Blob([json], { type: "application/json" });
      url = urlApi.createObjectURL(blob);
      const anchor = document.createElement("a");
      if (!anchor || typeof anchor.click !== "function") {
        return false;
      }
      anchor.href = url;
      anchor.download = filename;
      anchor.rel = "noopener";
      if (anchor.style) {
        anchor.style.display = "none";
      }
      document.body?.appendChild?.(anchor);
      anchor.click();
      anchor.remove?.();
      return true;
    } catch (error) {
      return false;
    } finally {
      if (url !== null && typeof globalThis.URL?.revokeObjectURL === "function") {
        try {
          globalThis.URL.revokeObjectURL(url);
        } catch (error) {
          // Ignore cleanup failures after a download was triggered.
        }
      }
    }
  }

  _fallbackCopy(text = YAML_SNIPPET) {
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.top = "-1000px";
      area.style.opacity = "0";
      this.shadowRoot.appendChild(area);
      area.select();
      const copied =
        typeof document.execCommand === "function" &&
        document.execCommand("copy");
      area.remove();
      return Boolean(copied);
    } catch (error) {
      return false;
    }
  }

  _clearCopyFeedbackTimer() {
    if (this._copyFeedbackTimer !== null) {
      window.clearTimeout(this._copyFeedbackTimer);
      this._copyFeedbackTimer = null;
    }
  }

  _clearEmailCopyTimer() {
    if (this._emailCopyTimer !== null) {
      window.clearTimeout(this._emailCopyTimer);
      this._emailCopyTimer = null;
    }
  }

  _setRecheckBusy(busy) {
    const root = this.shadowRoot;
    if (!root) {
      return;
    }
    root.querySelectorAll('[data-action="recheck"]').forEach((button) => {
      button.disabled = Boolean(busy || this._loading);
      const label = button.querySelector("[data-recheck-label]");
      if (label) {
        label.textContent = busy ? STRINGS.rechecking : STRINGS.recheck;
      }
    });
  }
}

customElements.define("ezaiot-panel", EzaiotPanel);
