"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { FontSizeControl } from "@/components/shell/FontSizeControl";
import { PageJapanBackdrop } from "@/components/shell/ShellPageBackdrop";
import { languageName } from "@/lib/localeNames";
import { productPath } from "@/lib/product-routes";
import { loginProductsForPin } from "@/lib/productState";
import { PRODUCT_LOGO, type Product } from "@/lib/i18n";

/**
 * The products `POST /auth/login` mints a session for — all three.
 *
 * Factory included: its in-app cockpit authorises on `X-Shinrai-Product: factory`, so it
 * needs a token carrying `prd: "factory"` exactly as the other two do. Nothing here is a
 * special case, which is the point — Factory lands in its cockpit as directly as Corporate
 * and Education land in theirs. The operator bootstrap grants a membership per SKU, and
 * `/auth/switch-product` is membership-bound, so all three resolve without provisioning.
 *
 * The standalone Open Design workspace is a different destination reached at `/factory`
 * (the launcher), and is unaffected by this list.
 */
const LOGIN_PRODUCTS: readonly Product[] = ["corporate", "education", "factory"];

/**
 * Password sign-in is the ONLY lane on this page, and the only one the server accepts.
 *
 * The former no-password escape hatch minted a tenant-only session token in the browser.
 * `requireAuth` no longer honours that shape: every token must be either a version-bound
 * password session checked against the durable user row, or an explicitly product-scoped
 * ops token. A browser-minted token authenticates nothing, so the panel could only ever
 * produce a 401 — and a control that is visible but cannot work reads as broken product
 * rather than disabled feature. Its API route and the token-signing library are both
 * removed from this app, so the frontend now holds no signing key at all.
 *
 * Self-serve account creation is likewise gone: the server answers a fixed 410, accounts
 * come from the operator bootstrap, and a mode tab could only lead to an error. It used to
 * hide behind a public env flag, which left a variable describing a choice that no longer
 * exists and shipped a dead button by default.
 */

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
    const { setSession, messages, locale, setLocale, product: preferredProduct, skuPin } = useApp();
    const router = useRouter();
    const loginProducts = loginProductsForPin(skuPin, LOGIN_PRODUCTS);

    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    // Never seed the form with a product login refuses. A returning visitor whose stored
    // preference is `factory` would otherwise submit it — no pill looks selected, and the
    // request comes back `invalid_product` for a choice they did not knowingly make.
    // A single-SKU pin hides the picker and always submits that product.
    const [product, setProduct] = useState<Product>(
        skuPin ?? (LOGIN_PRODUCTS.includes(preferredProduct) ? preferredProduct : "corporate"),
    );
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const selectProduct = (next: Product) => {
        setProduct(next);
    };

    const authBase = (() => {
        if (process.env.NEXT_PUBLIC_SHINRAI_API_BASE) return process.env.NEXT_PUBLIC_SHINRAI_API_BASE;
        if (typeof window !== "undefined") {
            const h = window.location.hostname;
            if (h === "localhost" || h === "127.0.0.1") return "http://127.0.0.1:3001";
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
                body: JSON.stringify({ email: email.trim(), password, product: skuPin ?? product }),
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

                {/* No mode tabs by design — see the note at the top of this file. */}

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

                    {/* Product segmented — hidden when a single-SKU pin is baked into the FE. */}
                    {skuPin === null && loginProducts.length > 1 ? (
                        <div data-testid="login-product-picker">
                            <div className="mb-1.5 text-sm font-medium text-[var(--fg)]">{messages.product}</div>
                            <div className="flex gap-2">
                                {loginProducts.map((p) => (
                                    <ProductPill key={p} p={p} label={messages[p]} />
                                ))}
                            </div>
                        </div>
                    ) : null}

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

            </div>
        </main>
    );
}
