"use client";

/**
 * GlobalSearch — the centered header search pill (founder reference
 * 2026-06-12, the YouTube pattern). Submits into the Brain (ns-gated RAG) —
 * search IS knowledge search here. "/" focuses from anywhere.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { NavIconSearch } from "@/components/ui/NavIcons";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export function GlobalSearch() {
    const { messages, product } = useApp();
    const router = useRouter();
    const [q, setQ] = useState("");
    const inputRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
            const t = e.target as HTMLElement;
            if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable) return;
            e.preventDefault();
            inputRef.current?.focus();
        };
        document.addEventListener("keydown", onKey);
        return () => document.removeEventListener("keydown", onKey);
    }, []);

    return (
        <form
            role="search"
            className="hidden min-w-0 flex-1 justify-center sm:flex"
            onSubmit={(e) => {
                e.preventDefault();
                const query = q.trim();
                if (!query) return;
                router.push(`${productPath(product, "brain")}?q=${encodeURIComponent(query)}`);
            }}
        >
            <div className="glass-input flex w-full max-w-xl items-center overflow-hidden rounded-full border border-[var(--glass-border)] shadow-[var(--shadow-1)] focus-within:border-[color-mix(in_srgb,var(--accent)_40%,var(--line))] focus-within:shadow-[0_0_0_3px_color-mix(in_srgb,var(--accent)_12%,transparent)]">
                <input
                    ref={inputRef}
                    name="global-search"
                    className="min-w-0 flex-1 bg-transparent px-4 py-1.5 text-sm outline-none"
                    placeholder={messages.globalSearch}
                    aria-label={messages.globalSearch}
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                />
                <button
                    type="submit"
                    aria-label={messages.globalSearch}
                    className="flex shrink-0 items-center justify-center self-stretch border-l border-[var(--line)] px-3.5 text-[var(--color-muted)] transition hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)] hover:text-[var(--accent)]"
                >
                    <NavIconSearch className="h-[18px] w-[18px]" />
                </button>
            </div>
        </form>
    );
}
