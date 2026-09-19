import type { Locale, Product } from "./i18n";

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

/** Single-SKU FE pin from `NEXT_PUBLIC_SHINRAI_PRODUCT`. Unset/empty/garbage = workstation. */
export function parseSkuPin(raw: unknown): Product | null {
    if (typeof raw !== "string") return null;
    const value = raw.trim().toLowerCase();
    return isProduct(value) ? value : null;
}

/**
 * Pin only applies when the operator also sets `NEXT_PUBLIC_SHINRAI_SKU_LOCKED=1`.
 * A copied `NEXT_PUBLIC_SHINRAI_PRODUCT=education` on the workstation must not
 * hide Corporate/Factory login or the post-login switcher.
 */
export function skuPinLocked(raw: unknown): boolean {
    if (typeof raw !== "string") return false;
    const value = raw.trim().toLowerCase();
    return value === "1" || value === "true" || value === "yes";
}

export function effectiveSkuPin(productRaw: unknown, lockedRaw: unknown): Product | null {
    if (!skuPinLocked(lockedRaw)) return null;
    return parseSkuPin(productRaw);
}

export function skuSwitcherVisible(pin: Product | null): boolean {
    return pin === null;
}

export function loginProductsForPin<T extends Product>(
    pin: Product | null,
    all: readonly T[],
): readonly T[] {
    if (pin === null) return all;
    return all.filter((product) => product === pin);
}

export function sessionCompatibleWithPin(
    session: SessionState | null,
    pin: Product | null,
): SessionState | null {
    if (session === null) return null;
    if (pin === null || session.product === pin) return session;
    return null;
}

export function prefsProductForPin(stored: Product, pin: Product | null): Product {
    return pin ?? stored;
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
