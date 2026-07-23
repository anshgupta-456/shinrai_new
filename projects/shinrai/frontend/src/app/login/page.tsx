"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { FontSizeControl } from "@/components/shell/FontSizeControl";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { languageName } from "@/lib/localeNames";
import { productPath } from "@/lib/product-routes";
import { PRODUCT_LOGO, type Product } from "@/lib/i18n";

type AuthMode = "signin" | "signup";

const DEV_TENANT_BY_PRODUCT: Record<Product, string> = {
    corporate: "tenant-corp-0001",
    education: "tenant-edu-0001",
    factory: "tenant-factory-0001",
};

export default function LoginPage() {
    const { setSession, messages, locale, setLocale, product: preferredProduct } = useApp();
    const router = useRouter();

    const [mode, setMode] = useState<AuthMode>("signin");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [product, setProduct] = useState<Product>(preferredProduct);
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    // Dev tenant form (ops escape hatch, kept for continuity with SHINRAI_ALLOW_DEV_LOGIN).
    const [showDev, setShowDev] = useState(false);
    const [devTenantId, setDevTenantId] = useState(DEV_TENANT_BY_PRODUCT[preferredProduct]);
    const [devProduct, setDevProduct] = useState<Product>(preferredProduct);
    const signupDisabled = process.env.NEXT_PUBLIC_SHINRAI_DISABLE_SIGNUP === "1";

    // Local preview aid: on localhost, always surface + expand the no-backend dev
    // login (the backend at :3001 isn't running, so email/password can't work).
    const [isLocalhost, setIsLocalhost] = useState(false);
    useEffect(() => {
        const h = window.location.hostname;
        if (h === "localhost" || h === "127.0.0.1") {
            setIsLocalhost(true);
            setShowDev(true);
        }
    }, []);

    const selectProduct = (next: Product) => {
        setProduct(next);
        setDevProduct(next);
        setDevTenantId(DEV_TENANT_BY_PRODUCT[next]);
    };

    const authBase = (() => {
        if (process.env.NEXT_PUBLIC_SHINRAI_API_BASE) return process.env.NEXT_PUBLIC_SHINRAI_API_BASE;
        if (typeof window !== "undefined") {
            const h = window.location.hostname;
            if (h === "localhost" || h === "127.0.0.1") return "http://127.0.0.1:3051";
        }
        return "https://shinrai-api.shristyverse.com";
    })();

    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
            const endpoint = mode === "signin" ? "/auth/login" : "/auth/signup";
            const res = await fetch(`${authBase}${endpoint}`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email: email.trim(), password, product }),
            });
            if (!res.ok) {
                const text = await res.text();
                throw new Error(text || "auth failed");
            }
            const data = (await res.json()) as { token: string; tenantId: string; product: Product; displayName?: string };
            setSession({
                token: data.token,
                tenantId: data.tenantId,
                product: data.product,
                locale,
                theme: "light",
            });
            router.replace(productPath(data.product, "home"));
        } catch (err) {
            setError(err instanceof Error ? err.message : "login failed");
        } finally {
            setBusy(false);
        }
    };

    const submitDev = async (e: React.FormEvent) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
            const res = await fetch("/api/dev-login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ tenantId: devTenantId, product: devProduct }),
            });
            if (!res.ok) throw new Error(await res.text());
            const data = (await res.json()) as { token: string };
            setSession({
                token: data.token,
                tenantId: devTenantId,
                product: devProduct,
                locale,
                theme: "light",
            });
            router.replace(productPath(devProduct, "home"));
        } catch (err) {
            setError(err instanceof Error ? err.message : "dev login failed");
        } finally {
            setBusy(false);
        }
    };

    const ProductPill = ({ p, label }: { p: Product; label: string }) => (
        <button
            type="button"
            onClick={() => selectProduct(p)}
            className={`login-segment flex-1 rounded-xl border px-4 py-2.5 text-sm font-medium transition ${
                product === p ? "login-segment-active" : ""
            }`}
            aria-pressed={product === p}
        >
            {label}
        </button>
    );

    return (
        <main className="washi relative flex min-h-screen items-center justify-center overflow-hidden p-6">
            <PageJapanBackdrop />
            <div className="absolute right-4 top-4 z-10">
                <FontSizeControl />
            </div>
            {/* Ambient warm aura (per DESIGN-LANGUAGE) */}
            <div
                className="pointer-events-none absolute inset-0 opacity-40"
                aria-hidden
                style={{
                    background:
                        "radial-gradient(28rem 20rem at 20% 30%, rgb(196 92 62 / 0.25), transparent 70%), radial-gradient(24rem 18rem at 80% 70%, rgb(184 134 11 / 0.2), transparent 70%)",
                }}
            />

            <div className="shinrai-card page-enter relative z-[1] w-full max-w-md p-8 shadow-[var(--shadow-3)] md:p-10">
                {/* Hanko seal — 96px per the binding contract, only on login. */}
                <div className="mb-3 flex justify-center">
                    <div
                        className="flex h-24 w-24 items-center justify-center rounded-full border border-[var(--color-terracotta)]/40 text-[72px] font-display leading-none text-[var(--color-terracotta)]"
                        aria-hidden
                        title="SHINRAI hanko"
                    >
                        信
                    </div>
                </div>

                <h1 className="font-display mb-1 text-center text-3xl font-semibold tracking-tight">
                    {PRODUCT_LOGO}
                </h1>
                <p className="mb-6 text-center text-sm tracking-wide text-[var(--color-muted)]">
                    {messages.tagline}
                </p>

                <div className="login-language mb-5">
                    <div className="mb-1.5 text-center text-xs font-medium text-[var(--color-muted)]">
                        {messages.locale}
                    </div>
                    <div className="login-language-options" role="group" aria-label={messages.locale}>
                        {(["en", "ja"] as const).map((option) => (
                            <button
                                key={option}
                                type="button"
                                className={`login-language-option ${
                                    locale === option ? "login-language-option-active" : ""
                                }`}
                                aria-pressed={locale === option}
                                onClick={() => setLocale(option)}
                            >
                                {languageName(locale, option)}
                            </button>
                        ))}
                    </div>
                </div>

                {/* Mode tabs */}
                {!signupDisabled && (
                <div className="login-mode-tabs mb-5 flex rounded-xl p-1">
                    <button
                        type="button"
                        onClick={() => setMode("signin")}
                        className={`login-mode-tab flex-1 rounded-lg py-1.5 text-sm font-medium transition ${
                            mode === "signin" ? "login-mode-tab-active" : ""
                        }`}
                        aria-pressed={mode === "signin"}
                    >
                        {messages.signIn}
                    </button>
                    <button
                        type="button"
                        onClick={() => setMode("signup")}
                        className={`login-mode-tab flex-1 rounded-lg py-1.5 text-sm font-medium transition ${
                            mode === "signup" ? "login-mode-tab-active" : ""
                        }`}
                        aria-pressed={mode === "signup"}
                    >
                        {messages.signUp}
                    </button>
                </div>
                )}

                <form onSubmit={submit} className="space-y-4">
                    <label className="block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.authEmail}</span>
                        <input
                            type="email"
                            className="shinrai-field glass-input w-full"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            placeholder="you@company.com"
                            required
                            autoComplete="username"
                        />
                    </label>

                    <label className="block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.authPassword}</span>
                        <input
                            type="password"
                            className="shinrai-field glass-input w-full"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="••••••••"
                            required
                            autoComplete={mode === "signin" ? "current-password" : "new-password"}
                        />
                    </label>

                    {/* Product segmented (cockpit choice at login) */}
                    <div>
                        <div className="mb-1.5 text-sm font-medium">{messages.product}</div>
                        <div className="flex gap-2">
                            <ProductPill p="corporate" label={messages.corporate} />
                            <ProductPill p="education" label={messages.education} />
                            <ProductPill p="factory" label={messages.factory} />
                        </div>
                    </div>

                    {error && (
                        <p className="rounded-lg border border-[color-mix(in_srgb,var(--color-danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--color-danger)_8%,transparent)] px-3 py-2 text-sm text-[var(--color-danger)]">
                            {error}
                        </p>
                    )}

                    <button type="submit" className="shinrai-btn shinrai-btn-primary w-full py-2.5" disabled={busy}>
                        {busy ? (
                            <span className="flex items-center justify-center gap-2">
                                <span className="shinrai-spinner" aria-hidden="true" />
                                {messages.continue}
                            </span>
                        ) : mode === "signin" ? (
                            messages.signIn
                        ) : (
                            messages.signUp
                        )}
                    </button>
                </form>

                {(process.env.NEXT_PUBLIC_SHINRAI_DEV_LOGIN === "1" || isLocalhost) && (
                <div className="mt-4 border-t border-[color-mix(in_srgb,var(--color-ink)_8%,transparent)] pt-3">
                    <button
                        type="button"
                        onClick={() => setShowDev((v) => !v)}
                        className="w-full text-left text-xs text-[var(--color-muted)] underline-offset-2 hover:underline"
                    >
                        {messages.devLogin} {showDev ? "▾" : "▸"}
                    </button>
                    {showDev && (
                        <form onSubmit={submitDev} className="login-dev-panel mt-3 space-y-3 rounded-xl border p-3">
                            <label className="block text-sm">
                                <span className="mb-1 block text-xs font-medium">{messages.tenant}</span>
                                <input
                                    className="shinrai-field glass-input w-full text-sm"
                                    value={devTenantId}
                                    onChange={(e) => setDevTenantId(e.target.value)}
                                />
                            </label>
                            <label className="block text-sm">
                                <span className="mb-1 block text-xs font-medium">{messages.product}</span>
                                <select
                                    className="shinrai-field glass-input w-full text-sm"
                                    value={devProduct}
                                    onChange={(e) => {
                                        const next = e.target.value as Product;
                                        selectProduct(next);
                                    }}
                                >
                                    <option value="corporate">{messages.corporate}</option>
                                    <option value="education">{messages.education}</option>
                                    <option value="factory">{messages.factory}</option>
                                </select>
                            </label>
                            <button type="submit" className="shinrai-btn w-full py-1.5 text-sm" disabled={busy}>
                                {messages.continue}
                            </button>
                        </form>
                    )}
                </div>
                )}
            </div>
        </main>
    );
}
