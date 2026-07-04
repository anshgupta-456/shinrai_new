import type { Locale } from "./i18n";

const LANGUAGE_NAMES: Record<Locale, Record<Locale, string>> = {
    en: {
        en: "English",
        ja: "Japanese",
    },
    ja: {
        en: "英語",
        ja: "日本語",
    },
};

export function languageName(uiLocale: Locale, option: Locale): string {
    return LANGUAGE_NAMES[uiLocale][option];
}
