import { type Locale, type Product } from "./i18n";

export type ThemeMode = "light" | "dark" | "system";

export interface SessionState {
    token: string;
    tenantId: string;
    product: Product;
    locale: Locale;
    theme: ThemeMode;
}

export type StoredPreferences = Pick<SessionState, "locale" | "theme" | "product">;

export interface ProductAuthResponse {
    token: string;
    tenantId: string;
    product: Product;
}

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
    return typeof value === "string" && value.trim().length > 0;
}

function isProduct(value: unknown): value is Product {
    return value === "corporate" || value === "education" || value === "factory";
}

function isLocale(value: unknown): value is Locale {
    return value === "en" || value === "ja";
}

function isTheme(value: unknown): value is ThemeMode {
    return value === "light" || value === "dark" || value === "system";
}

export function parseStoredSession(value: unknown): SessionState | null {
    if (!isRecord(value)) return null;
    if (!isNonEmptyString(value.token) || !isNonEmptyString(value.tenantId)) return null;
    if (!isProduct(value.product) || !isLocale(value.locale) || !isTheme(value.theme)) return null;
    return {
        token: value.token,
        tenantId: value.tenantId,
        product: value.product,
        locale: value.locale,
        theme: value.theme,
    };
}

export function parseStoredPreferences(value: unknown): StoredPreferences | null {
    if (!isRecord(value)) return null;
    if (!isProduct(value.product) || !isLocale(value.locale) || !isTheme(value.theme)) return null;
    return { product: value.product, locale: value.locale, theme: value.theme };
}

export function parseProductAuthResponse(value: unknown): ProductAuthResponse | null {
    if (!isRecord(value)) return null;
    if (!isNonEmptyString(value.token) || !isNonEmptyString(value.tenantId)) return null;
    if (!isProduct(value.product)) return null;
    return { token: value.token, tenantId: value.tenantId, product: value.product };
}
