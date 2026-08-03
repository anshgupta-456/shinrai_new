"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { FontSizeControl } from "@/components/shell/FontSizeControl";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { languageName } from "@/lib/localeNames";
import { productPath } from "@/lib/product-routes";
import { PRODUCT_LOGO, type Product } from "@/lib/i18n";

const DEV_TENANT_BY_PRODUCT: Record<Product, string> = {
    corporate: "tenant-corp-0001",
    education: "tenant-edu-0001",
    factory: "tenant-factory-0001",
};

/**
 * The products a password session can be minted for.
 *
 * Factory is absent because `POST /auth/login` refuses it with `invalid_product` — it is a
 * standalone plane reached from an existing Core session via `/auth/factory/session`, not a
 * third membership you sign into. Offering it here produced a 400 on click, which is the
 * worst of both: the affordance implies it works and the error says otherwise.
 */
/**
 * The products `POST /auth/login` mints a session for — all three.
 *
 * Factory included: its in-app cockpit authorises on `X-Shinrai-Product: factory`, so it
 * needs a token carrying `prd: "factory"` exactly as the other two do. Nothing here is a
 * special case, which is the point — Factory lands in its cockpit as directly as Corporate
 * and Education land in theirs.
 *
 * The standalone Open Design workspace is a different destination reached at `/factory`
 * (the launcher), and is unaffected by this list.
 */
const LOGIN_PRODUCTS: readonly Product[] = ["corporate", "education", "factory"];

/**
 * Whether to offer the dev tenant lane at all.
 *
 * Mirrors the server-side `SHINRAI_ALLOW_DEV_LOGIN` that actually gates `/api/dev-login`;
 * this public flag is only the UI's view of it, so both must be set for the panel to work.
 *
 * It used to be `=== "1" || isLocalhost`, on the reasoning that a local FE has no backend
 * so password login cannot work anyway. That stopped being true the moment the Core BE ran
 * locally: the panel appeared, expanded itself, and every submission returned 403 from a
 * route the deployment had deliberately switched off. A control that is visible only when
 * it cannot work is worse than one that is absent — it reads as broken product rather than
 * disabled feature.
 *
 * Deliberately NOT localhost-derived: "am I on a laptop" is not the same question as "has
 * this deployment opened a no-password lane", and only the second one should reveal it.
 */
const DEV_LOGIN_ENABLED = process.env.NEXT_PUBLIC_SHINRAI_DEV_LOGIN === "1";

/** Turn a failed auth response into something a person can read. */
async function authErrorMessage(res: Response): Promise<string> {
    try {
        const body = (await res.json()) as { error?: string; message?: string };
        return body.message || body.error || `auth failed (${res.status})`;
    } catch {
        return `auth failed (${res.status})`;
    }
}

export default function LoginPage() {
    const { setSession, messages, locale, setLocale, product: preferredProduct } = useApp();
    const router = useRouter();

    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    // Never seed the form with a product login refuses. A returning visitor whose stored
    // preference is `factory` would otherwise submit it — no pill looks selected, and the
    // request comes back `invalid_product` for a choice they did not knowingly make.
    const [product, setProduct] = useState<Product>(
        LOGIN_PRODUCTS.includes(preferredProduct) ? preferredProduct : "corporate",
    );
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    // Dev tenant form (ops escape hatch). Shown ONLY when the deployment says the lane is
    // open — see DEV_LOGIN_ENABLED.
    const [showDev, setShowDev] = useState(false);
    const [devTenantId, setDevTenantId] = useState(DEV_TENANT_BY_PRODUCT[preferredProduct]);
    const [devProduct, setDevProduct] = useState<Product>(preferredProduct);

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
            const res = await fetch(`${authBase}/auth/login`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email: email.trim(), password, product }),
            });
            if (!res.ok) {
                // The BE answers failures as `{ error, message? }`. Rendering the raw body
                // put literal JSON in front of the user — `{"error":"invalid_credentials"}`
                // on a mistyped password. Read the field; fall back to the status only when
                // the body is not the shape we expect.
                throw new Error(await authErrorMessage(res));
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
        <main className="login-page washi relative flex min-h-screen items-center justify-center overflow-hidden p-6">
            <PageJapanBackdrop />
            <div className="absolute right-4 top-4 z-10">
                <FontSizeControl />
            </div>
            {/* Soft accent wash — kept light so the art backdrop reads through */}
            <div className="login-page-aura pointer-events-none absolute inset-0" aria-hidden />

            <div className="login-card page-enter relative z-[1] w-full max-w-md p-8 md:p-10">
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

                <h1 className="font-display mb-1 text-center text-3xl font-semibold tracking-tight text-[var(--fg)]">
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

                {/* No mode tabs: public signup is retired.
                    `POST /auth/signup` is a fixed 410 on every path — accounts are
                    provisioned by the operator bootstrap, not self-serve — so a Sign-up tab
                    could only ever lead to an error. It used to be hidden behind
                    NEXT_PUBLIC_SHINRAI_DISABLE_SIGNUP, which left an env var describing a
                    choice that no longer exists and shipped a dead button by default. */}

                <form onSubmit={submit} className="space-y-4">
                    <label className="login-label block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.authEmail}</span>
                        <input
                            type="email"
                            className="login-field shinrai-field w-full"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            placeholder="you@company.com"
                            required
                            autoComplete="username"
                        />
                    </label>

                    <label className="login-label block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.authPassword}</span>
                        <input
                            type="password"
                            className="login-field shinrai-field w-full"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            placeholder="••••••••"
                            required
                            autoComplete="current-password"
                        />
                    </label>

                    {/* Product segmented (cockpit choice at login) */}
                    <div>
                        <div className="mb-1.5 text-sm font-medium text-[var(--fg)]">{messages.product}</div>
                        <div className="flex gap-2">
                            {LOGIN_PRODUCTS.map((p) => (
                                <ProductPill key={p} p={p} label={messages[p]} />
                            ))}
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
                        ) : (
                            messages.signIn
                        )}
                    </button>
                </form>

                {DEV_LOGIN_ENABLED && (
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
                            <label className="login-label block text-sm">
                                <span className="mb-1 block text-xs font-medium">{messages.tenant}</span>
                                <input
                                    className="login-field shinrai-field w-full text-sm"
                                    value={devTenantId}
                                    onChange={(e) => setDevTenantId(e.target.value)}
                                />
                            </label>
                            <label className="login-label block text-sm">
                                <span className="mb-1 block text-xs font-medium">{messages.product}</span>
                                <select
                                    className="login-field shinrai-field w-full text-sm"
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
                            <button type="submit" className="shinrai-btn shinrai-btn-primary w-full py-1.5 text-sm" disabled={busy}>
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
