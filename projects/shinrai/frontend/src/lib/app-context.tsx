"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { resetAuthBlock, setUnauthorizedHandler } from "./coreClient";
import { catalogs, type Locale, type Messages, type Product } from "./i18n";
import { isJwtExpired } from "./sessionAuth";

export type ThemeMode = "light" | "dark" | "system";

interface SessionState {
    token: string;
    tenantId: string;
    product: Product;
    locale: Locale;
    theme: ThemeMode;
}

const STORAGE_KEY = "shinrai.session";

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
        const raw = localStorage.getItem(STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw) as SessionState;
        if (!parsed.token || !parsed.tenantId || !parsed.product) return null;
        if (isJwtExpired(parsed.token)) {
            localStorage.removeItem(STORAGE_KEY);
            return null;
        }
        return parsed;
    } catch {
        return null;
    }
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
    const [hydrated, setHydrated] = useState(false);

    useEffect(() => {
        const s = readSession();
        setSessionState(s);
        if (s) {
            applyTheme(s.theme ?? "system");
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
                localStorage.removeItem(STORAGE_KEY);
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
        setSessionState(s);
        if (s) {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
            applyTheme(s.theme ?? "system");
            resetAuthBlock();
        } else {
            localStorage.removeItem(STORAGE_KEY);
            applyTheme("system");
        }
    };

    const locale = session?.locale ?? "en";
    const theme = session?.theme ?? "system";
    const product = session?.product ?? "corporate";

    // <html lang> must track the locale: JA typography (:lang(ja) rules),
    // UA font selection, and screen-reader language all depend on it.
    useEffect(() => {
        document.documentElement.lang = locale;
    }, [locale]);

    const setLocale = (l: Locale) => {
        if (!session) return;
        setSession({ ...session, locale: l });
    };

    const setTheme = (t: ThemeMode) => {
        applyTheme(t);
        if (session) setSession({ ...session, theme: t });
    };

    const setProduct = (p: Product) => {
        if (!session) return;
        setSession({ ...session, product: p });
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
        [session, locale, theme, product],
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
