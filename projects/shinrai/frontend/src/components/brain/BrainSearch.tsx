"use client";

/**
 * BrainSearch — the knowledge console (P8·7 slice 5): query GBrain, ranked
 * chunks with document/page/score, bbox evidence, assistant deep-link.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { BboxOverlay } from "@/components/sources/BboxOverlay";
import { useApp } from "@/lib/app-context";
import { brainSearch, type BrainSearchResult } from "@/lib/coreClient";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export function BrainSearch({
    onSelect,
    initialQuery,
}: {
    onSelect?: (r: BrainSearchResult | null) => void;
    /** Pre-filled query (the header GlobalSearch deep-link) — runs once. */
    initialQuery?: string;
}) {
    const { session, product, messages } = useApp();
    const router = useRouter();
    const [query, setQuery] = useState(initialQuery ?? "");
    const [results, setResults] = useState<BrainSearchResult[] | null>(null);
    const [active, setActive] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    // header deep-link: run the prefilled query once on mount
    const autoRan = useRef(false);
    useEffect(() => {
        if (initialQuery && !autoRan.current) {
            autoRan.current = true;
            void search();
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [initialQuery]);

    const search = async () => {
        if (!session || !query.trim() || busy) return;
        setBusy(true);
        setError(null);
        try {
            const rs = await brainSearch({ token: session.token, product }, query.trim());
            setResults(rs);
        } catch (err) {
            setError(err instanceof Error ? err.message : "search failed");
            setResults(null);
        } finally {
            setBusy(false);
        }
    };

    const askAssistant = (r: BrainSearchResult) => {
        sessionStorage.setItem(
            "shinrai.composer.prefill",
            `${messages.brainDeepLinkPrefix} "${r.title}" (p.${r.page_start}): ${r.content.slice(0, 280)}`,
        );
        router.push("/assistant");
    };

    return (
        <div className="space-y-4">
            <form
                className="flex gap-2"
                onSubmit={(e) => {
                    e.preventDefault();
                    void search();
                }}
            >
                <input
                    name="brain-query"
                    className="min-w-0 flex-1 rounded-lg border border-[var(--line)] bg-[var(--surface)] px-4 py-3 text-sm"
                    placeholder={messages.brainSearchPlaceholder}
                    aria-label={messages.brainSearchPlaceholder}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                />
                <button
                    type="submit"
                    className="shinrai-btn shinrai-btn-primary px-5"
                    disabled={busy || !query.trim()}
                >
                    {messages.brainSearch}
                </button>
            </form>
            {error && <p className="text-sm text-[var(--color-danger)]">{error}</p>}
            {results !== null && results.length === 0 && (
                <p className="py-6 text-center text-sm text-[var(--color-muted)]">
                    {messages.noResults}
                </p>
            )}
            {results !== null && results.length > 0 && (
                <ul className="stagger-in space-y-3">
                    {results.map((r) => {
                        const key = r.chunk_id;
                        const isActive = active === key;
                        return (
                            <li key={key}>
                                <button
                                    type="button"
                                    className={`shinrai-card shinrai-card-interactive w-full p-4 text-left text-sm ${
                                        isActive ? "border-[var(--accent)]" : ""
                                    }`}
                                    onClick={() => {
                                        setActive(isActive ? null : key);
                                        onSelect?.(isActive ? null : r);
                                    }}
                                >
                                    <div className="mb-1 flex items-center justify-between gap-2">
                                        <span className="font-display min-w-0 truncate font-semibold">
                                            {r.title}
                                        </span>
                                        <span className="tabular shrink-0 text-xs text-[var(--color-muted)]">
                                            p.{r.page_start}
                                            {r.page_end !== r.page_start ? `–${r.page_end}` : ""} ·{" "}
                                            {messages.relevance} {r.score.toFixed(2)}
                                        </span>
                                    </div>
                                    <p className="line-clamp-3 text-[var(--color-muted)]">
                                        {r.content}
                                    </p>
                                    {isActive && (
                                        <div className="mt-3 space-y-3">
                                            {r.bbox && (
                                                <BboxOverlay bbox={r.bbox} page={r.page_start} />
                                            )}
                                            <span
                                                role="button"
                                                tabIndex={0}
                                                className="shinrai-btn shinrai-btn-ghost inline-flex text-xs"
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    askAssistant(r);
                                                }}
                                                onKeyDown={(e) => {
                                                    if (e.key === "Enter") askAssistant(r);
                                                }}
                                            >
                                                {messages.askAssistantAboutThis}
                                            </span>
                                        </div>
                                    )}
                                </button>
                            </li>
                        );
                    })}
                </ul>
            )}
        </div>
    );
}
