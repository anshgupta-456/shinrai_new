"use client";

/**
 * GlobalSearch — the centered header search pill (founder reference
 * 2026-06-12, the YouTube pattern). Submits into the Brain (ns-gated RAG) —
 * search IS knowledge search here. "/" focuses from anywhere.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { useApp } from "@/lib/app-context";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export function GlobalSearch() {
    const { messages } = useApp();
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
                router.push(`/brain?q=${encodeURIComponent(query)}`);
            }}
        >
            <div className="flex w-full max-w-xl items-center overflow-hidden rounded-full border border-[var(--line)] bg-[color-mix(in_srgb,var(--line)_18%,transparent)] focus-within:border-[var(--accent)]">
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
                    className="border-l border-[var(--line)] px-4 py-1.5 text-sm text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)]"
                >
                    ⌕
                </button>
            </div>
        </form>
    );
}
