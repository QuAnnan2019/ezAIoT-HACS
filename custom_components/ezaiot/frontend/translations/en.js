/** English (en) UI copy for the ezAIoT sidebar panel. */

export const EN_CATALOG = Object.freeze({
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
  stepLabels: Object.freeze({
    release_quirks: "Release Quirk files",
    configure_yaml: "Add ZHA configuration",
    restart: "Restart Home Assistant",
    reconfigure: "Reconfigure devices",
  }),
  stepStateLabels: Object.freeze({
    done: "Done",
    todo: "To do",
    error: "Needs attention",
  }),
  currentStep: (number) => "Step " + number + " of 4",
  banners: Object.freeze({
    scenarioA: Object.freeze({
      title: "Ready to pair an ezAIoT device",
      subtitle:
        "No ezAIoT devices found yet. Finish the ZHA configuration and " +
        "restart Home Assistant, then add a device in ZHA.",
    }),
    scenarioARestart: Object.freeze({
      title: "Ready to pair an ezAIoT device",
      subtitle:
        "Restart Home Assistant to load the ZHA configuration, then add a " +
        "device in ZHA.",
    }),
    step2: (count) => ({
      title: "Configure ZHA for your ezAIoT devices",
      subtitle:
        count +
        " ezAIoT " +
        (count === 1 ? "device" : "devices") +
        " detected. Add the ZHA configuration to configuration.yaml.",
    }),
    error: Object.freeze({
      title: "Quirk files are not ready",
      subtitle: "Resolve the issue below, then recheck.",
    }),
    step3: Object.freeze({
      title: "Restart Home Assistant to apply the Quirk configuration",
      subtitle:
        "Your ZHA configuration is saved. Restart Home Assistant to load " +
        "the Quirk files.",
    }),
    step4: Object.freeze({
      title: "Restart complete. You can reconfigure your devices now.",
      subtitle:
        "Click Reconfigure in the compatible device list below.",
    }),
  }),
  yamlCard: Object.freeze({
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
  }),
  errorCard: Object.freeze({
    title: "Quirk files are not ready",
    hint: "After fixing the problem, click Recheck to run the checks again.",
  }),
  step3: Object.freeze({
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
  }),
  step4: Object.freeze({
    title: "Restart complete. You can reconfigure your devices now.",
    body:
      "Click Reconfigure in the compatible device list below to open a " +
      "device. Then continue on the ZHA device page.",
    goToDevices: "Go to devices",
  }),
  restartWaiting: Object.freeze({
    title: "Restarting Home Assistant",
    body:
      "Waiting for Home Assistant to come back. Keep this page open; the " +
      "guide will continue automatically once the connection returns.",
  }),
  devices: Object.freeze({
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
  }),
  devicePage: Object.freeze({
    back: "← Back",
    eyebrow: "Device",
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
  }),
  support: Object.freeze({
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
      "email to help our support team investigate.",
    downloadDiagnostics: "Download diagnostics",
    preparingDiagnostics: "Preparing diagnostics...",
    diagnosticsDownloaded: "Diagnostics report downloaded.",
    diagnosticsAdminOnly:
      "Only administrators can download diagnostics. Ask an " +
      "administrator to export the report.",
  }),
  tutorial: Object.freeze({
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
    mergeHints: Object.freeze([
      "Add only the custom_quirks_path line under the existing zha: section.",
      "Do not write a second zha: key.",
      "Use 2 spaces for indentation. Do not use tabs.",
    ]),
    step4Title: "Save, restart, and recheck",
    step4Body:
      "Save configuration.yaml, restart Home Assistant, then return here " +
      "and click Recheck.",
  }),
  errors: Object.freeze({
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
  }),
  restartErrors: Object.freeze({
    restart_unavailable:
      "Restart is not available right now. Reload the page and try again.",
    restart_state_unavailable:
      "Could not save the restart request. Try again.",
    restart_failed:
      "Home Assistant could not restart. Check the configuration and try " +
      "again.",
    unauthorized: "Only administrators can restart Home Assistant.",
    unknown: "Unable to restart Home Assistant. Try again.",
  }),
  diagnosticsErrors: Object.freeze({
    diagnostics_failed:
      "Home Assistant could not build the diagnostics report. Try again.",
    unauthorized: "Only administrators can download diagnostics.",
    diagnostics_invalid_response:
      "Home Assistant returned an unexpected diagnostics report.",
    diagnostics_download_failed:
      "The diagnostics report could not be downloaded. Try again.",
    unknown: "Unable to download diagnostics. Try again.",
  }),
  entityCount: (count) =>
    count + " " + (count === 1 ? "entity" : "entities"),
  deviceFallbackName: "ezAIoT device",
});

export default EN_CATALOG;
