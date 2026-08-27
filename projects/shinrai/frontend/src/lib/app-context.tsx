"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { resetAuthBlock, setUnauthorizedHandler } from "./coreClient";
import { catalogs, type Locale, type Messages, type Product } from "./i18n";
import { effectiveSkuPin, prefsProductForPin, sessionCompatibleWithPin } from "./productState";
import { isJwtExpired } from "./sessionAuth";
import {
    applyTextScale,
    clampTextScaleLevel,
    DEFAULT_TEXT_SCALE_LEVEL,
    type TextScaleLevel,
} from "./text-scale";

export type ThemeMode = "light" | "dark" | "system";

interface SessionState {
    token: string;
    tenantId: string;
    product: Product;
    locale: Locale;
    theme: ThemeMode;
}

const SESSION_STORAGE_KEY = "shinrai.session";
const PREFS_STORAGE_KEY = "shinrai.prefs";
export type StoredPrefs = Pick<SessionState, "locale" | "theme" | "product"> & {
    textScale: TextScaleLevel;
};

const SKU_PIN = effectiveSkuPin(
    process.env.NEXT_PUBLIC_SHINRAI_PRODUCT,
    process.env.NEXT_PUBLIC_SHINRAI_SKU_LOCKED,
);

const DEFAULT_PREFS: StoredPrefs = {
    locale: "en",
    theme: "light",
    product: SKU_PIN ?? "corporate",
    textScale: DEFAULT_TEXT_SCALE_LEVEL,
};

interface AppContextValue {
    session: SessionState | null;
    setSession: (s: SessionState | null) => void;
    locale: Locale;
    setLocale: (l: Locale) => void;
    theme: ThemeMode;
    setTheme: (t: ThemeMode) => void;
    product: Product;
    setProduct: (p: Product) => void;
    /** Set when `NEXT_PUBLIC_SHINRAI_PRODUCT` pins a single SKU. Null on the workstation. */
    skuPin: Product | null;
    textScale: TextScaleLevel;
    increaseTextScale: () => void;
    decreaseTextScale: () => void;
    resetTextScale: () => void;
    messages: Messages;
}

const AppContext = createContext<AppContextValue | null>(null);

function readSession(): SessionState | null {
    if (typeof window === "undefined") return null;
    try {
        localStorage.removeItem("shinrai.session");
        const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw) as SessionState;
        if (!parsed.token || !parsed.tenantId || !parsed.product) return null;
        if (isJwtExpired(parsed.token)) {
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
            return null;
        }
        const compatible = sessionCompatibleWithPin(parsed, SKU_PIN);
        if (!compatible) {
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
            return null;
        }
        return compatible;
    } catch {
        return null;
    }
}

function readPrefs(): StoredPrefs | null {
    if (typeof window === "undefined") return null;
    try {
        const raw = localStorage.getItem(PREFS_STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw) as Partial<StoredPrefs>;
        return {
            locale: parsed.locale === "ja" ? "ja" : "en",
            theme: "light",
            product: prefsProductForPin(
                parsed.product === "education"
                    ? "education"
                    : parsed.product === "factory"
                      ? "factory"
                      : "corporate",
                SKU_PIN,
            ),
            textScale: clampTextScaleLevel(parsed.textScale),
        };
    } catch {
        return null;
    }
}

function writePrefs(s: StoredPrefs): void {
    localStorage.setItem(
        PREFS_STORAGE_KEY,
        JSON.stringify({
            locale: s.locale,
            theme: s.theme,
            product: s.product,
            textScale: s.textScale,
        }),
    );
}

function applyTheme(_mode?: ThemeMode) {
    const root = document.documentElement;
    root.dataset.theme = "light";
    root.style.colorScheme = "light";
}

export function AppProvider({ children }: { children: ReactNode }) {
    const [session, setSessionState] = useState<SessionState | null>(null);
    const [prefs, setPrefs] = useState<StoredPrefs>(DEFAULT_PREFS);
    const [hydrated, setHydrated] = useState(false);

    useEffect(() => {
        const s = readSession();
        const storedPrefs = readPrefs() ?? DEFAULT_PREFS;
        setSessionState(s);
        setPrefs(storedPrefs);
        applyTheme("light");
        applyTextScale(storedPrefs.textScale);
        if (storedPrefs.theme !== "light") {
            writePrefs({ ...storedPrefs, theme: "light" });
        }
        resetAuthBlock();
        setHydrated(true);
    }, []);

    useEffect(() => {
        setUnauthorizedHandler(() => {
            setSessionState(null);
            try {
                sessionStorage.removeItem(SESSION_STORAGE_KEY);
            } catch {
                /* ignore */
            }
            applyTheme("light");
            const path = window.location.pathname;
            if (!path.startsWith("/login")) {
                window.location.replace("/login?reason=session_expired");
            }
        });
        return () => setUnauthorizedHandler(null);
    }, []);

    const setSession = (s: SessionState | null) => {
        const nextSession = sessionCompatibleWithPin(s, SKU_PIN);
        setSessionState(nextSession);
        if (nextSession) {
            sessionStorage.setItem(
                SESSION_STORAGE_KEY,
                JSON.stringify({ ...nextSession, theme: "light" }),
            );
            const next = {
                ...prefs,
                locale: nextSession.locale,
                theme: "light" as const,
                product: prefsProductForPin(nextSession.product, SKU_PIN),
            };
            setPrefs(next);
            writePrefs(next);
            applyTheme("light");
            resetAuthBlock();
        } else {
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
        }
    };

    const locale = session?.locale ?? prefs.locale;
    const theme: ThemeMode = "light";
    const product = prefsProductForPin(session?.product ?? prefs.product, SKU_PIN);
    const textScale = prefs.textScale;

    // <html lang> must track the locale: JA typography (:lang(ja) rules),
    // UA font selection, and screen-reader language all depend on it.
    useEffect(() => {
        document.documentElement.lang = locale;
    }, [locale]);

    const setLocale = (l: Locale) => {
        if (session) {
            setSession({ ...session, locale: l });
            return;
        }
        const next = { ...prefs, locale: l };
        setPrefs(next);
        writePrefs(next);
    };

    const setTheme = (_t: ThemeMode) => {
        applyTheme("light");
        if (session) {
            if (session.theme !== "light") {
                setSession({ ...session, theme: "light" });
            }
            return;
        }
        if (prefs.theme !== "light") {
            const next = { ...prefs, theme: "light" as const };
            setPrefs(next);
            writePrefs(next);
        }
    };

    const setProduct = (p: Product) => {
        if (SKU_PIN && p !== SKU_PIN) return;
        if (session) {
            setSession({ ...session, product: p });
            return;
        }
        const next = { ...prefs, product: p };
        setPrefs(next);
        writePrefs(next);
    };

    const setTextScaleLevel = (level: TextScaleLevel) => {
        const nextLevel = clampTextScaleLevel(level);
        applyTextScale(nextLevel);
        const next = { ...prefs, textScale: nextLevel };
        setPrefs(next);
        writePrefs(next);
    };

    const increaseTextScale = () => setTextScaleLevel(clampTextScaleLevel(textScale + 1));
    const decreaseTextScale = () => setTextScaleLevel(clampTextScaleLevel(textScale - 1));
    const resetTextScale = () => setTextScaleLevel(DEFAULT_TEXT_SCALE_LEVEL);

    const value = useMemo<AppContextValue>(
        () => ({
            session,
            setSession,
            locale,
            setLocale,
            theme,
            setTheme,
            product,
            setProduct,
            skuPin: SKU_PIN,
            textScale,
            increaseTextScale,
            decreaseTextScale,
            resetTextScale,
            messages: catalogs[locale],
        }),
        [session, locale, theme, product, textScale, prefs],
    );

    if (!hydrated) {
        return (
            <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-[var(--bg)]">
                <span className="shinrai-spinner" aria-hidden="true" />
                <span className="font-display text-sm text-[var(--color-muted)]">SHINRAI</span>
            </div>
        );
    }

    return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp() {
    const ctx = useContext(AppContext);
    if (!ctx) throw new Error("useApp must be used within AppProvider");
    return ctx;
}
