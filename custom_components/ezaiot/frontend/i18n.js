/** Language resolution and fallback for the ezAIoT sidebar panel. */

import { EN_CATALOG } from "./translations/en.js";

export const DEFAULT_LANGUAGE = "en";
export const SUPPORTED_LANGUAGES = Object.freeze(["en"]);

const CATALOGS = Object.freeze({
  en: EN_CATALOG,
});

function isPlainObject(value) {
  return (
    value !== null &&
    typeof value === "object" &&
    !Array.isArray(value)
  );
}

function mergeCatalogs(fallback, override) {
  if (!isPlainObject(override)) {
    return fallback;
  }
  const merged = { ...fallback };
  for (const [key, value] of Object.entries(override)) {
    if (value === undefined) {
      continue;
    }
    const fallbackValue = fallback?.[key];
    if (isPlainObject(value) && isPlainObject(fallbackValue)) {
      merged[key] = mergeCatalogs(fallbackValue, value);
    } else {
      merged[key] = value;
    }
  }
  return merged;
}

export { mergeCatalogs };

/** Return a lowercase language tag from hass, or an empty string. */
export function resolveLanguageTag(hass) {
  const raw =
    (typeof hass?.language === "string" && hass.language) ||
    (typeof hass?.locale === "string" && hass.locale) ||
    (typeof hass?.locale?.language === "string" && hass.locale.language) ||
    "";
  return raw.trim().toLowerCase().replace(/_/g, "-");
}

/** Normalize a language tag to a supported base language, defaulting to en. */
export function normalizeLanguage(value) {
  const tag = typeof value === "string" ? value : "";
  const base = tag.trim().toLowerCase().replace(/_/g, "-").split("-")[0];
  return Object.hasOwn(CATALOGS, base) ? base : DEFAULT_LANGUAGE;
}

/** Resolve hass.language (with locale fallback) to a supported language. */
export function resolveLanguage(hass) {
  return normalizeLanguage(resolveLanguageTag(hass));
}

/** Build a translator with English fallback for any missing keys. */
export function createTranslator(language = DEFAULT_LANGUAGE) {
  const normalized = normalizeLanguage(language);
  const catalog = CATALOGS[normalized] || EN_CATALOG;
  return catalog === EN_CATALOG
    ? EN_CATALOG
    : mergeCatalogs(EN_CATALOG, catalog);
}
