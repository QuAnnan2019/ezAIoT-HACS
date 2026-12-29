import assert from "node:assert/strict";
import test from "node:test";

import { EN_CATALOG } from "../../custom_components/ezaiot/frontend/translations/en.js";
import {
  DEFAULT_LANGUAGE,
  SUPPORTED_LANGUAGES,
  createTranslator,
  mergeCatalogs,
  normalizeLanguage,
  resolveLanguage,
  resolveLanguageTag,
} from "../../custom_components/ezaiot/frontend/i18n.js";
import {
  diagnosticsErrorMessage,
  errorMessage,
  formatDeviceMeta,
  formatEntityCount,
  normalizePayload,
  releaseErrorMessage,
  restartErrorMessage,
} from "../../custom_components/ezaiot/frontend/panel-model.js";

test("only complete English ships in this release", () => {
  assert.equal(DEFAULT_LANGUAGE, "en");
  assert.deepEqual(SUPPORTED_LANGUAGES, ["en"]);
  assert.equal(createTranslator("en"), EN_CATALOG);
  assert.equal(EN_CATALOG.appTitle, "ezAIoT");
});

test("language tags normalize to a supported base or English", () => {
  assert.equal(normalizeLanguage("en"), "en");
  assert.equal(normalizeLanguage("en-GB"), "en");
  assert.equal(normalizeLanguage("EN_us"), "en");
  assert.equal(normalizeLanguage("  en-us  "), "en");
  for (const unsupported of [
    "fr",
    "fr-FR",
    "zh-Hans",
    "de_DE",
    "",
    "   ",
    null,
    undefined,
    42,
    "constructor",
    "toString",
  ]) {
    assert.equal(normalizeLanguage(unsupported), "en");
  }
});

test("language tags come from hass.language and locale fallbacks", () => {
  assert.equal(resolveLanguageTag({ language: "en-GB" }), "en-gb");
  assert.equal(
    resolveLanguageTag({
      language: "",
      locale: { language: "en_US" },
    }),
    "en-us",
  );
  assert.equal(
    resolveLanguageTag({ locale: "  EN_gb " }),
    "en-gb",
  );
  assert.equal(resolveLanguageTag(null), "");
  assert.equal(resolveLanguage({ language: "en-GB" }), "en");
  assert.equal(resolveLanguage({ language: "zh-Hans" }), "en");
  assert.equal(resolveLanguage({}), "en");
});

test("dynamic English copy keeps interpolation and pluralization", () => {
  const translator = createTranslator("en-GB");
  assert.equal(translator.version("0.1.0"), "Version 0.1.0");
  assert.equal(translator.currentStep(2), "Step 2 of 4");
  assert.equal(
    translator.banners.step2(1).subtitle,
    "1 ezAIoT device detected. Add the ZHA configuration to " +
      "configuration.yaml.",
  );
  assert.ok(translator.banners.step2(2).subtitle.startsWith("2 ezAIoT devices"));
  assert.equal(translator.devices.pairedCount(1), "1 paired device");
  assert.equal(translator.devices.pairedCount(3), "3 paired devices");
  assert.equal(
    translator.yamlCard.yamlMismatch("/config/zha_quirks/ezaiot/"),
    "The configured path does not point to /config/zha_quirks/ezaiot/. " +
      "Update it in configuration.yaml and recheck.",
  );
  assert.equal(translator.entityCount(0), "0 entities");
  assert.equal(translator.entityCount(1), "1 entity");
  assert.equal(translator.entityCount(35), "35 entities");
});

test("missing keys fall back to English in a partial catalog", () => {
  const merged = mergeCatalogs(EN_CATALOG, {
    appTitle: "Localized title",
    appSubtitleIgnored: "ignored extra",
    devices: {
      heading: "Localized devices",
      ready: undefined,
    },
    errors: {
      quirk_not_installed: "Localized release error",
    },
  });
  assert.equal(merged.appTitle, "Localized title");
  assert.equal(merged.devices.heading, "Localized devices");
  assert.equal(merged.devices.ready, EN_CATALOG.devices.ready);
  assert.equal(merged.devices.pending, EN_CATALOG.devices.pending);
  assert.equal(merged.step3.restart, EN_CATALOG.step3.restart);
  assert.equal(merged.errors.quirk_not_installed, "Localized release error");
  assert.equal(merged.errors.unknown, EN_CATALOG.errors.unknown);
  assert.equal(mergeCatalogs(EN_CATALOG, null), EN_CATALOG);
});

test("panel model helpers accept an injected translator", () => {
  const copy = {
    ...EN_CATALOG,
    deviceFallbackName: "Localized device",
    entityCount: (count) => count + " unit(s)",
    errors: {
      ...EN_CATALOG.errors,
      quirk_not_installed: "Localized release error",
    },
    restartErrors: {
      ...EN_CATALOG.restartErrors,
      restart_failed: "Localized restart error",
    },
    diagnosticsErrors: {
      ...EN_CATALOG.diagnosticsErrors,
      diagnostics_failed: "Localized diagnostics error",
    },
  };

  assert.equal(
    errorMessage("quirk_not_installed", copy),
    "Localized release error",
  );
  assert.equal(errorMessage("nope", copy), EN_CATALOG.errors.unknown);
  assert.equal(
    releaseErrorMessage({ error: "quirk_not_installed" }, copy),
    "Localized release error",
  );
  assert.equal(
    restartErrorMessage("restart_failed", copy),
    "Localized restart error",
  );
  assert.equal(
    diagnosticsErrorMessage("diagnostics_failed", copy),
    "Localized diagnostics error",
  );
  assert.equal(formatEntityCount(1, copy), "1 unit(s)");
  assert.equal(
    formatDeviceMeta(
      { manufacturer: "Rti-Tek", model: "STHZB", entity_count: 3 },
      copy,
    ),
    "Rti-Tek STHZB · 3 unit(s)",
  );
  const normalized = normalizePayload(
    {
      state: "step2",
      devices: [{ name: "", entity_count: 1 }],
    },
    copy,
  );
  assert.equal(normalized.devices[0].name, "Localized device");
});
