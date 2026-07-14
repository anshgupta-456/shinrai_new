"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { resetAuthBlock, setUnauthorizedHandler } from "./coreClient";
import { catalogs, isProduct, type Locale, type Messages, type Product } from "./i18n";
import {
    parseStoredPreferences,
    parseStoredSession,
    type SessionState,
    type StoredPreferences,
    type ThemeMode,
} from "./productState";
import { isJwtExpired } from "./sessionAuth";

export type { SessionState, ThemeMode } from "./productState";

const SESSION_STORAGE_KEY = "shinrai.session";
const PREFS_STORAGE_KEY = "shinrai.prefs";
const DEFAULT_PREFS: StoredPreferences = {
    locale: "en",
    theme: "system",
    product: "corporate",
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
    messages: Messages;
}

const AppContext = createContext<AppContextValue | null>(null);

function readSession(): SessionState | null {
    if (typeof window === "undefined") return null;
    try {
        localStorage.removeItem("shinrai.session");
        const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
        if (!raw) return null;
        const parsed = parseStoredSession(JSON.parse(raw));
        if (!parsed) {
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
            return null;
        }
        if (isJwtExpired(parsed.token)) {
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
            return null;
        }
        return parsed;
    } catch {
        try {
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
        } catch {
            /* storage unavailable */
        }
        return null;
    }
}

function readPrefs(): StoredPreferences | null {
    if (typeof window === "undefined") return null;
    try {
        const raw = localStorage.getItem(PREFS_STORAGE_KEY);
        if (!raw) return null;
        const parsed = parseStoredPreferences(JSON.parse(raw));
        if (!parsed) localStorage.removeItem(PREFS_STORAGE_KEY);
        return parsed;
    } catch {
        try {
            localStorage.removeItem(PREFS_STORAGE_KEY);
        } catch {
            /* storage unavailable */
        }
        return null;
    }
}

function writePrefs(s: StoredPreferences): void {
    const validated = parseStoredPreferences(s);
    if (!validated) throw new TypeError("Invalid Core preferences");
    localStorage.setItem(
        PREFS_STORAGE_KEY,
        JSON.stringify(validated),
    );
}

function applyTheme(mode: ThemeMode) {
    const root = document.documentElement;
    const resolved =
        mode === "system"
            ? window.matchMedia("(prefers-color-scheme: dark)").matches
                ? "dark"
                : "light"
            : mode;
    root.dataset.theme = resolved;
}

export function AppProvider({ children }: { children: ReactNode }) {
    const [session, setSessionState] = useState<SessionState | null>(null);
    const [prefs, setPrefs] = useState<StoredPreferences>(DEFAULT_PREFS);
    const [hydrated, setHydrated] = useState(false);

    useEffect(() => {
        const s = readSession();
        const storedPrefs = s ?? readPrefs() ?? DEFAULT_PREFS;
        setSessionState(s);
        setPrefs(storedPrefs);
        if (storedPrefs) {
            applyTheme(storedPrefs.theme ?? "system");
            resetAuthBlock();
        } else {
            applyTheme("system");
        }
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
            applyTheme("system");
            const path = window.location.pathname;
            if (!path.startsWith("/login")) {
                window.location.replace("/login?reason=session_expired");
            }
        });
        return () => setUnauthorizedHandler(null);
    }, []);

    const setSession = (s: SessionState | null) => {
        if (s) {
            const validated = parseStoredSession(s);
            if (!validated) {
                setSessionState(null);
                sessionStorage.removeItem(SESSION_STORAGE_KEY);
                throw new TypeError("Invalid Core session");
            }
            setSessionState(validated);
            sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(validated));
            setPrefs({ locale: validated.locale, theme: validated.theme, product: validated.product });
            writePrefs(validated);
            applyTheme(validated.theme);
            resetAuthBlock();
        } else {
            setSessionState(null);
            sessionStorage.removeItem(SESSION_STORAGE_KEY);
        }
    };

    const locale = session?.locale ?? prefs.locale;
    const theme = session?.theme ?? prefs.theme;
    const product = session?.product ?? prefs.product;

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

    const setTheme = (t: ThemeMode) => {
        applyTheme(t);
        if (session) {
            setSession({ ...session, theme: t });
            return;
        }
        const next = { ...prefs, theme: t };
        setPrefs(next);
        writePrefs(next);
    };

    const setProduct = (p: Product) => {
        if (!isProduct(p)) throw new TypeError("Invalid Core product");
        if (session) {
            setSession({ ...session, product: p });
            return;
        }
        const next = { ...prefs, product: p };
        setPrefs(next);
        writePrefs(next);
    };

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
            messages: catalogs[locale],
        }),
        [session, locale, theme, product, prefs],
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
