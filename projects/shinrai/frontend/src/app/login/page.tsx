"use client";

/**
 * Login — restyled to the Homepage Presets sign-in (Fuji wash, glass card, top
 * brand strip, serif title, iconed fields), keeping EVERY real component:
 * email+password → /auth/login | /auth/signup, product selection (Corporate ·
 * Education · Factory) that scopes the cockpit, EN/JA locale, signin/signup,
 * and the dev tenant login (the ops escape hatch, auto-expanded on localhost).
 *
 * The preset's Google/Facebook/Apple buttons are intentionally NOT ported —
 * SHINRAI auth is on-prem email+password + dev-tenant; a dead social button is
 * exactly the non-working control the design language says to remove.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Mail, Lock, Eye, EyeOff } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { FontSizeControl } from "@/components/shell/FontSizeControl";
import { languageName } from "@/lib/localeNames";
import { productPath } from "@/lib/product-routes";
import { type Product } from "@/lib/i18n";
import { resolveApiBase, isLocalHostname } from "@/lib/env";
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
    const [showPw, setShowPw] = useState(false);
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
        if (isLocalHostname(h)) {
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
        if (process.env.NEXT_PUBLIC_SHINRAI_API_BASE) {
            return process.env.NEXT_PUBLIC_SHINRAI_API_BASE.replace(/\/+$/, "");
        }
        if (typeof window !== "undefined" && isLocalHostname(window.location.hostname)) {
            return resolveApiBase();
        }
        return resolveApiBase();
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
                theme: "system",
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
                theme: "system",
            });
            router.replace(productPath(devProduct, "home"));
        } catch (err) {
            setError(err instanceof Error ? err.message : "dev login failed");
        } finally {
            setBusy(false);
        }
    };

    const productLabel: Record<Product, string> = {
        corporate: messages.corporate,
        education: messages.education,
        factory: messages.factory,
    };

    const ProductPill = ({ p }: { p: Product }) => {
        const active = product === p;
        return (
            <button
                type="button"
                onClick={() => selectProduct(p)}
                aria-pressed={active}
                className={`rounded-lg border py-2 text-xs font-medium transition ${
                    active
                        ? "border-indigo-200 bg-indigo-50 text-indigo-700"
                        : "border-slate-200 bg-white/60 text-slate-600 hover:border-slate-300"
                }`}
            >
                {productLabel[p]}
            </button>
        );
    };

    return (
        <div className="relative min-h-screen w-full overflow-hidden bg-[#eaf2fb] text-slate-800">
            {/* Fuji background */}
        <main className="washi relative flex min-h-screen items-center justify-center overflow-hidden p-6">
            <div className="absolute right-4 top-4 z-10">
                <FontSizeControl />
            </div>
            {/* Ambient warm aura (per DESIGN-LANGUAGE) */}
            <div
                className="absolute inset-0 bg-cover bg-center"
                style={{ backgroundImage: "url(/bg-japan.jpg)" }}
                aria-hidden
            />
            {/* Soft sky wash + fade to white at the bottom */}
            <div className="absolute inset-0 bg-gradient-to-b from-sky-100/70 via-white/40 to-white" aria-hidden />
            {/* Ambient blobs echoing the app theme */}
            <div className="pointer-events-none absolute -top-32 -left-24 h-96 w-96 rounded-full bg-sky-200/50 blur-3xl" />
            <div className="pointer-events-none absolute top-1/2 -right-24 h-96 w-96 rounded-full bg-rose-200/40 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-32 left-1/3 h-96 w-96 rounded-full bg-amber-100/50 blur-3xl" />

            {/* Delicate arc lines */}
            <svg className="pointer-events-none absolute inset-0 h-full w-full opacity-40" preserveAspectRatio="none" aria-hidden>
                <defs>
                    <linearGradient id="arc" x1="0" x2="1">
                        <stop offset="0%" stopColor="#ffffff" stopOpacity="0" />
                        <stop offset="50%" stopColor="#ffffff" stopOpacity="0.9" />
                        <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
                    </linearGradient>
                </defs>
                <path d="M -50 520 Q 720 -80 1500 520" fill="none" stroke="url(#arc)" strokeWidth="1.2" />
                <path d="M -50 620 Q 720 40 1500 620" fill="none" stroke="url(#arc)" strokeWidth="1" />
                <path d="M -50 720 Q 720 160 1500 720" fill="none" stroke="url(#arc)" strokeWidth="0.8" />
            </svg>

            {/* Top brand strip */}
            <header className="relative z-10 mx-auto flex max-w-6xl items-center justify-between px-6 pt-6">
                <div className="flex items-center gap-2.5">
                    <div className="grid h-9 w-9 place-items-center overflow-hidden rounded-lg bg-[#0f1633] ring-1 ring-orange-500/30">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img src="/shinrai-logo.png" alt="Shinrai" className="h-9 w-9 object-cover" />
                    </div>
                    <div className="leading-tight">
                        <div className="text-sm font-semibold tracking-wide text-slate-800">SHINRAI</div>
                        <div className="text-[11px] text-slate-500">信頼 · Trust, on-prem</div>
                    </div>
                </div>
                {/* EN/JA locale toggle (real) */}
                <div className="flex items-center gap-1 rounded-full border border-slate-200/70 bg-white/70 p-1 text-xs shadow-sm backdrop-blur">
                    {(["en", "ja"] as const).map((option) => (
                        <button
                            key={option}
                            type="button"
                            onClick={() => setLocale(option)}
                            aria-pressed={locale === option}
                            className={`rounded-full px-3 py-1 transition ${
                                locale === option ? "bg-indigo-100 text-indigo-700" : "text-slate-500 hover:text-slate-700"
                            }`}
                        >
                            {languageName(locale, option)}
                        </button>
                    ))}
                </div>
            </header>

            {/* Card */}
            <main className="relative z-10 mx-auto flex min-h-[calc(100vh-6rem)] max-w-6xl items-center justify-center px-6 py-10">
                <div className="relative w-full max-w-md">
                    {/* Soft outer glow */}
                    <div className="absolute -inset-4 rounded-[2rem] bg-gradient-to-br from-sky-200/40 via-white/0 to-rose-200/30 blur-2xl" aria-hidden />

                    <div className="relative rounded-[1.75rem] border border-white/60 bg-white/70 p-8 shadow-[0_30px_80px_-30px_rgba(30,41,90,0.35)] backdrop-blur-xl">
                        {/* Hanko seal — the binding brand mark, only on login. */}
                        <div className="mx-auto -mt-16 grid h-16 w-16 place-items-center rounded-2xl border border-[#c45c3e]/40 bg-white text-[38px] font-serif leading-none text-[#c45c3e] shadow-lg" title="SHINRAI hanko" aria-hidden>
                            信
                        </div>

                        <div className="mt-4 text-center">
                            <h1 className="font-serif text-2xl text-slate-900">
                                {mode === "signin" ? messages.signIn : messages.signUp}
                            </h1>
                            <p className="mx-auto mt-1.5 max-w-xs text-sm text-slate-500">
                                {messages.tagline}
                            </p>
                        </div>

                        {/* Mode tabs */}
                        {!signupDisabled && (
                            <div className="mx-auto mt-6 grid w-full grid-cols-2 rounded-xl border border-slate-200/70 bg-white/60 p-1 text-sm">
                                <button
                                    type="button"
                                    onClick={() => setMode("signin")}
                                    aria-pressed={mode === "signin"}
                                    className={`rounded-lg py-1.5 font-medium transition ${
                                        mode === "signin" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"
                                    }`}
                                >
                                    {messages.signIn}
                                </button>
                                <button
                                    type="button"
                                    onClick={() => setMode("signup")}
                                    aria-pressed={mode === "signup"}
                                    className={`rounded-lg py-1.5 font-medium transition ${
                                        mode === "signup" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"
                                    }`}
                                >
                                    {messages.signUp}
                                </button>
                            </div>
                        )}

                        {/* Form */}
                        <form className="mt-5 space-y-3" onSubmit={submit}>
                            <label className="relative block">
                                <span className="sr-only">{messages.authEmail}</span>
                                <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                                <input
                                    type="email"
                                    value={email}
                                    onChange={(e) => setEmail(e.target.value)}
                                    placeholder="you@company.com"
                                    required
                                    autoComplete="username"
                                    className="w-full rounded-xl border border-slate-200/80 bg-white/70 py-2.5 pl-10 pr-3 text-sm outline-none placeholder:text-slate-400 focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
                                />
                            </label>

                            <label className="relative block">
                                <span className="sr-only">{messages.authPassword}</span>
                                <Lock className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                                <input
                                    type={showPw ? "text" : "password"}
                                    value={password}
                                    onChange={(e) => setPassword(e.target.value)}
                                    placeholder="••••••••"
                                    required
                                    autoComplete={mode === "signin" ? "current-password" : "new-password"}
                                    className="w-full rounded-xl border border-slate-200/80 bg-white/70 py-2.5 pl-10 pr-10 text-sm outline-none placeholder:text-slate-400 focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
                                />
                                <button
                                    type="button"
                                    onClick={() => setShowPw((v) => !v)}
                                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                                    aria-label={messages.authPassword}
                                >
                                    {showPw ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}
                                </button>
                            </label>

                            {/* Product — scopes the cockpit; needed for sign in AND sign up. */}
                            <div>
                                <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-400">
                                    {messages.product}
                                </div>
                                <div className="grid grid-cols-3 gap-2">
                                    <ProductPill p="corporate" />
                                    <ProductPill p="education" />
                                    <ProductPill p="factory" />
                                </div>
                            </div>

                            {error && (
                                <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
                                    {error}
                                </p>
                            )}

                            <button
                                type="submit"
                                disabled={busy}
                                className="mt-1 w-full rounded-xl bg-[#0f1633] py-2.5 text-sm font-medium text-white shadow-[0_10px_30px_-10px_rgba(15,22,51,0.7)] transition hover:bg-[#171f47] disabled:opacity-60"
                            >
                                {busy ? (
                                    <span className="flex items-center justify-center gap-2">
                                        <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" aria-hidden />
                                        {messages.continue}
                                    </span>
                                ) : mode === "signin" ? (
                                    messages.signIn
                                ) : (
                                    messages.signUp
                                )}
                            </button>
                        </form>

                        {/* Dev tenant login — the ops escape hatch (auto-open on localhost). */}
                        {(process.env.NEXT_PUBLIC_SHINRAI_DEV_LOGIN === "1" || isLocalhost) && (
                            <div className="mt-5 border-t border-slate-200/70 pt-4">
                                <button
                                    type="button"
                                    onClick={() => setShowDev((v) => !v)}
                                    className="flex w-full items-center justify-between text-xs font-medium text-slate-500 hover:text-slate-700"
                                >
                                    <span>{messages.devLogin}</span>
                                    <span>{showDev ? "▾" : "▸"}</span>
                                </button>
                                {showDev && (
                                    <form onSubmit={submitDev} className="mt-3 space-y-3 rounded-xl border border-slate-200/70 bg-white/50 p-3">
                                        <label className="block">
                                            <span className="mb-1 block text-[11px] font-medium text-slate-500">{messages.tenant}</span>
                                            <input
                                                value={devTenantId}
                                                onChange={(e) => setDevTenantId(e.target.value)}
                                                className="w-full rounded-lg border border-slate-200/80 bg-white/70 px-3 py-2 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
                                            />
                                        </label>
                                        <label className="block">
                                            <span className="mb-1 block text-[11px] font-medium text-slate-500">{messages.product}</span>
                                            <select
                                                value={devProduct}
                                                onChange={(e) => selectProduct(e.target.value as Product)}
                                                className="w-full rounded-lg border border-slate-200/80 bg-white/70 px-3 py-2 text-sm outline-none focus:border-indigo-300 focus:ring-2 focus:ring-indigo-100"
                                            >
                                                <option value="corporate">{messages.corporate}</option>
                                                <option value="education">{messages.education}</option>
                                                <option value="factory">{messages.factory}</option>
                                            </select>
                                        </label>
                                        <button
                                            type="submit"
                                            disabled={busy}
                                            className="w-full rounded-lg border border-slate-200 bg-white py-2 text-sm font-medium text-slate-700 shadow-sm transition hover:bg-slate-50 disabled:opacity-60"
                                        >
                                            {messages.continue}
                                        </button>
                                    </form>
                                )}
                            </div>
                        )}

                        <p className="mt-6 text-center text-[11px] text-slate-400">
                            {locale === "ja"
                                ? "オンプレミス · データは社内に留まります"
                                : "On-prem · your data never leaves your building"}
                        </p>
                    </div>
                </div>
            </main>
        </div>
    );
}
