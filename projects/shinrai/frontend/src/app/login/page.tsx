"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { PRODUCT_LOGO, type Product } from "@/lib/i18n";

type AuthMode = "signin" | "signup";

export default function LoginPage() {
    const { setSession, messages } = useApp();
    const router = useRouter();

    const [mode, setMode] = useState<AuthMode>("signin");
    const [email, setEmail] = useState("user@shinrai.shristyverse.com");
    const [password, setPassword] = useState("password123");
    const [product, setProduct] = useState<Product>("corporate");
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    // Dev tenant form (ops escape hatch, kept for continuity with SHINRAI_ALLOW_DEV_LOGIN).
    const [showDev, setShowDev] = useState(false);
    const [devTenantId, setDevTenantId] = useState("tenant-corp-0001");
    const [devProduct, setDevProduct] = useState<Product>("corporate");

    const authBase = (() => {
        if (typeof window !== "undefined") {
            const h = window.location.hostname;
            if (h === "localhost" || h === "127.0.0.1") return "http://localhost:3001";
        }
        return process.env.NEXT_PUBLIC_SHINRAI_API_BASE || "https://shinrai-api.shristyverse.com";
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
                locale: "en",
                theme: "system",
            });
            router.replace(productPath(data.product, "assistant"));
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
                locale: "en",
                theme: "system",
            });
            router.replace(productPath(devProduct, "assistant"));
        } catch (err) {
            setError(err instanceof Error ? err.message : "dev login failed");
        } finally {
            setBusy(false);
        }
    };

    const ProductPill = ({ p, label }: { p: Product; label: string }) => (
        <button
            type="button"
            onClick={() => setProduct(p)}
            className={`flex-1 rounded-xl border px-4 py-2.5 text-sm font-medium transition
                ${product === p
                    ? "border-[var(--color-terracotta)] bg-[color-mix(in_srgb,var(--color-terracotta)_12%,transparent)] text-[var(--color-ink)]"
                    : "border-[color-mix(in_srgb,var(--color-ink)_12%,transparent)] bg-white/60 text-[var(--color-muted)] hover:bg-white/80"}`}
            aria-pressed={product === p}
        >
            {label}
        </button>
    );

    return (
        <main className="washi relative flex min-h-screen items-center justify-center overflow-hidden p-6">
            {/* Ambient warm aura (per DESIGN-LANGUAGE) */}
            <div
                className="pointer-events-none absolute inset-0 opacity-40"
                aria-hidden
                style={{
                    background:
                        "radial-gradient(28rem 20rem at 20% 30%, rgb(196 92 62 / 0.25), transparent 70%), radial-gradient(24rem 18rem at 80% 70%, rgb(184 134 11 / 0.2), transparent 70%)",
                }}
            />

            <div className="shinrai-card page-enter relative w-full max-w-md p-8 shadow-[var(--shadow-3)] md:p-10">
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

                {/* Mode tabs */}
                <div className="mb-5 flex rounded-xl border border-[color-mix(in_srgb,var(--color-ink)_10%,transparent)] bg-white/60 p-1">
                    <button
                        type="button"
                        onClick={() => setMode("signin")}
                        className={`flex-1 rounded-lg py-1.5 text-sm font-medium ${mode === "signin" ? "bg-white shadow-sm" : "text-[var(--color-muted)]"}`}
                        aria-pressed={mode === "signin"}
                    >
                        {messages.signIn}
                    </button>
                    <button
                        type="button"
                        onClick={() => setMode("signup")}
                        className={`flex-1 rounded-lg py-1.5 text-sm font-medium ${mode === "signup" ? "bg-white shadow-sm" : "text-[var(--color-muted)]"}`}
                        aria-pressed={mode === "signup"}
                    >
                        {messages.signUp}
                    </button>
                </div>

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

                <p className="mt-3 text-center text-[11px] text-[var(--color-muted)]">{messages.demoCredentials}</p>

                {/* Ops escape: the old tenant picker, only useful when the BE allows dev login. */}
                <div className="mt-4 border-t border-[color-mix(in_srgb,var(--color-ink)_8%,transparent)] pt-3">
                    <button
                        type="button"
                        onClick={() => setShowDev((v) => !v)}
                        className="w-full text-left text-xs text-[var(--color-muted)] underline-offset-2 hover:underline"
                    >
                        {messages.devLogin} {showDev ? "▾" : "▸"}
                    </button>
                    {showDev && (
                        <form onSubmit={submitDev} className="mt-3 space-y-3 rounded-xl border border-[color-mix(in_srgb,var(--color-ink)_8%,transparent)] bg-white/40 p-3">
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
                                    onChange={(e) => setDevProduct(e.target.value as Product)}
                                >
                                    <option value="corporate">{messages.corporate}</option>
                                    <option value="education">{messages.education}</option>
                                </select>
                            </label>
                            <button type="submit" className="shinrai-btn w-full py-1.5 text-sm" disabled={busy}>
                                {messages.continue}
                            </button>
                        </form>
                    )}
                </div>
            </div>
        </main>
    );
}
