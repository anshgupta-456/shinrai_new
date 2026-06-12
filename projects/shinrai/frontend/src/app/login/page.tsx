"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApp } from "@/lib/app-context";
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
            router.replace("/assistant");
        } catch (err) {
            setError(err instanceof Error ? err.message : "login failed");
        } finally {
            setBusy(false);
        }
    };

    return (
        <main className="washi flex min-h-screen items-center justify-center p-6">
            <form onSubmit={submit} className="shinrai-card page-enter w-full max-w-md p-8 shadow-[var(--shadow-3)]">
                <div className="mb-4 flex justify-center">
                    <HankoSeal size={96} />
                </div>
                <h1 className="font-display mb-1 text-center text-2xl font-semibold">
                    {messages.brand}
                </h1>
                <p className="mb-6 text-center text-sm text-[var(--color-muted)]">
                    {messages.tagline}
                </p>
                <label className="mb-4 block text-sm">
                    <span className="mb-1 block">{messages.tenant}</span>
                    <input
                        name="tenantId"
                        className="w-full rounded-lg border border-[var(--line)] bg-transparent px-3 py-2"
                        value={tenantId}
                        onChange={(e) => setTenantId(e.target.value)}
                        required
                    />
                </label>
                <label className="mb-6 block text-sm">
                    <span className="mb-1 block">{messages.product}</span>
                    <select
                        name="product"
                        className="w-full rounded-lg border border-[var(--line)] bg-transparent px-3 py-2"
                        value={product}
                        onChange={(e) => setProduct(e.target.value as Product)}
                    >
                        <option value="corporate">{messages.corporate}</option>
                        <option value="education">{messages.education}</option>
                    </select>
                </label>
                {error && <p className="mb-4 text-sm text-[var(--color-danger)]">{error}</p>}
                <button type="submit" className="shinrai-btn shinrai-btn-primary w-full" disabled={busy}>
                    {messages.continue}
                </button>
            </form>
        </main>
    );
}
