"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { HankoSeal } from "@/components/brand/HankoSeal";
import type { Product } from "@/lib/i18n";

export default function LoginPage() {
    const { setSession, messages } = useApp();
    const router = useRouter();
    const [tenantId, setTenantId] = useState("tenant-corp-0001");
    const [product, setProduct] = useState<Product>("corporate");
    const [error, setError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
            const res = await fetch("/api/dev-login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ tenantId, product }),
            });
            if (!res.ok) throw new Error(await res.text());
            const data = (await res.json()) as { token: string };
            setSession({
                token: data.token,
                tenantId,
                product,
                locale: "en",
                theme: "system",
            });
            router.replace(productPath(product, "assistant"));
        } catch (err) {
            setError(err instanceof Error ? err.message : "login failed");
        } finally {
            setBusy(false);
        }
    };

    return (
        <main className="washi relative flex min-h-screen items-center justify-center overflow-hidden p-6">
            <div
                className="pointer-events-none absolute inset-0 opacity-40"
                aria-hidden
                style={{
                    background:
                        "radial-gradient(28rem 20rem at 20% 30%, rgb(196 92 62 / 0.25), transparent 70%), radial-gradient(24rem 18rem at 80% 70%, rgb(184 134 11 / 0.2), transparent 70%)",
                }}
            />
            <form
                onSubmit={submit}
                className="shinrai-card page-enter relative w-full max-w-md p-8 shadow-[var(--shadow-3)] md:p-10"
            >
                <div className="mb-5 flex justify-center">
                    <div className="rounded-full bg-[color-mix(in_srgb,var(--accent)_8%,transparent)] p-3">
                        <HankoSeal size={96} />
                    </div>
                </div>
                <h1 className="font-display mb-1 text-center text-3xl font-semibold tracking-tight">
                    {messages.brand}
                </h1>
                <p className="mb-8 text-center text-sm tracking-wide text-[var(--color-muted)]">
                    {messages.tagline}
                </p>
                <label className="mb-4 block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.tenant}</span>
                    <input
                        name="tenantId"
                        className="shinrai-field glass-input"
                        value={tenantId}
                        onChange={(e) => setTenantId(e.target.value)}
                        required
                    />
                </label>
                <label className="mb-6 block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.product}</span>
                    <select
                        name="product"
                        className="shinrai-field glass-input"
                        value={product}
                        onChange={(e) => setProduct(e.target.value as Product)}
                    >
                        <option value="corporate">{messages.corporate}</option>
                        <option value="education">{messages.education}</option>
                    </select>
                </label>
                {error && (
                    <p className="mb-4 rounded-lg border border-[color-mix(in_srgb,var(--color-danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--color-danger)_8%,transparent)] px-3 py-2 text-sm text-[var(--color-danger)]">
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
                        messages.continue
                    )}
                </button>
            </form>
        </main>
    );
}
