"use client";

/**
 * BrainSearch — the knowledge console (P8·7 slice 5): query GBrain, ranked
 * chunks with document/page/score, quote-highlighted source preview, assistant deep-link.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { CitationDocPanel } from "@/components/sources/CitationDocPanel";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonBrainResults } from "@/components/ui/Skeleton";
import { NavIconBrain } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import type { BrainSearchResult } from "@/lib/coreClient";
import { productPath } from "@/lib/product-routes";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

interface BrainSearchResponse {
    results: BrainSearchResult[];
    dense_used?: boolean;
    rerank_used?: boolean;
}

function isTypingTarget(el: Element | null): boolean {
    if (!el) return false;
    const tag = el.tagName;
    return (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        (el as HTMLElement).isContentEditable
    );
}

function formatPageRange(pageStart: number, pageEnd: number, locale: string): string {
    const p = locale === "ja" ? "p." : "p.";
    if (pageEnd !== pageStart) return `${p}${pageStart}–${pageEnd}`;
    return `${p}${pageStart}`;
}

function degradeNote(
    denseUsed: boolean | undefined,
    rerankUsed: boolean | undefined,
    locale: string,
): string | null {
    const denseOff = denseUsed === false;
    const rerankOff = rerankUsed === false;
    if (!denseOff && !rerankOff) return null;
    if (denseOff && rerankOff) {
        return locale === "ja"
            ? "一部の検索処理が利用できないため、キーワード一致のみで並べ替えています。"
            : "Some retrieval steps were unavailable — results are ranked by keyword match only.";
    }
    if (denseOff) {
        return locale === "ja"
            ? "意味検索が利用できないため、キーワード一致で並べ替えています。"
            : "Semantic search was unavailable — results are ranked by keyword match.";
    }
    return locale === "ja"
        ? "再ランクが利用できないため、融合スコアで並べ替えています。"
        : "Reranking was unavailable — results use the fused retrieval order.";
}

export function BrainSearch({
    onSelect,
    initialQuery,
    minimal = false,
}: {
    onSelect?: (r: BrainSearchResult | null) => void;
    /** Pre-filled query (the header GlobalSearch deep-link) — runs once. */
    initialQuery?: string;
    /** Hide teaching copy on workflow-first pages. */
    minimal?: boolean;
}) {
    const { session, product, messages, locale } = useApp();
    const router = useRouter();
    const [query, setQuery] = useState(initialQuery ?? "");
    const [results, setResults] = useState<BrainSearchResult[] | null>(null);
    const [degrade, setDegrade] = useState<{ dense_used?: boolean; rerank_used?: boolean } | null>(
        null,
    );
    const [expandedId, setExpandedId] = useState<string | null>(null);
    const [focusIndex, setFocusIndex] = useState<number | null>(null);
    const [busy, setBusy] = useState(false);
    const [hasSearched, setHasSearched] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const searchRef = useRef<HTMLInputElement>(null);
    const listRef = useRef<HTMLUListElement>(null);
    const autoRan = useRef(false);

    const copy = useMemo(
        () => ({
            clear: locale === "ja" ? "クリア" : "Clear",
            search: messages.brainSearch,
            searchLabel: messages.brainSearchPlaceholder,
            keyboardHint: locale === "ja" ? "/ でフォーカス" : "/ to focus",
            preSearchTitle: locale === "ja" ? "ナレッジを検索" : "Search your knowledge",
            preSearchBody:
                product === "education"
                    ? messages.brainEducationPreSearchBody
                    : product === "factory"
                      ? messages.brainFactoryPreSearchBody
                    : messages.brainCorporatePreSearchBody,
            errorGeneric:
                locale === "ja" ? "検索に失敗しました。しばらくして再試行してください。" : "Search failed — try again in a moment.",
            errorUnavailable:
                locale === "ja"
                    ? "ナレッジベースは現在利用できません。"
                    : "The knowledge base is unavailable right now.",
            relevance: locale === "ja" ? "関連度" : "Relevance",
            resultCount: (n: number) =>
                locale === "ja" ? `${n}件の結果` : `${n} result${n === 1 ? "" : "s"}`,
        }),
        [
            locale,
            product,
            messages.brainCorporatePreSearchBody,
            messages.brainEducationPreSearchBody,
            messages.brainFactoryPreSearchBody,
            messages.brainSearch,
            messages.brainSearchPlaceholder,
        ],
    );

    const maxScore = useMemo(() => {
        if (!results?.length) return 1;
        return Math.max(...results.map((r) => r.score), 0.001);
    }, [results]);

    const degradeMessage = degradeNote(degrade?.dense_used, degrade?.rerank_used, locale);
    const showHints = !minimal;

    const setExpanded = useCallback(
        (r: BrainSearchResult | null) => {
            if (!r) {
                setExpandedId(null);
                onSelect?.(null);
                return;
            }
            setExpandedId((prev) => {
                const next = prev === r.chunk_id ? null : r.chunk_id;
                onSelect?.(next ? r : null);
                return next;
            });
        },
        [onSelect],
    );

    const search = async () => {
        if (!session || !query.trim() || busy) return;
        setBusy(true);
        setError(null);
        setExpandedId(null);
        setFocusIndex(null);
        onSelect?.(null);
        try {
            const res = await fetch("/agent/brain/search", {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${session.token}`,
                    "x-shinrai-product": product,
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ query: query.trim() }),
            });
            if (!res.ok) {
                if (res.status === 503) throw new Error(copy.errorUnavailable);
                throw new Error(copy.errorGeneric);
            }
            const data = (await res.json()) as BrainSearchResponse;
            setResults(data.results ?? []);
            setDegrade({ dense_used: data.dense_used, rerank_used: data.rerank_used });
            setHasSearched(true);
            if ((data.results?.length ?? 0) > 0) {
                setFocusIndex(0);
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : copy.errorGeneric);
            setResults(null);
            setDegrade(null);
            setHasSearched(true);
        } finally {
            setBusy(false);
        }
    };

    useEffect(() => {
        if (initialQuery && !autoRan.current) {
            autoRan.current = true;
            void search();
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [initialQuery]);

    const scrollResultIntoView = useCallback((chunkId: string) => {
        document.getElementById(`brain-result-${chunkId}`)?.scrollIntoView({ block: "nearest" });
    }, []);

    const focusedChunkId =
        focusIndex !== null && results?.[focusIndex] ? results[focusIndex].chunk_id : null;

    const moveFocus = useCallback(
        (delta: number) => {
            if (!results?.length) return;
            setFocusIndex((prev) => {
                const idx = prev ?? (delta > 0 ? -1 : results.length);
                const next = Math.max(0, Math.min(results.length - 1, idx + delta));
                const id = results[next].chunk_id;
                scrollResultIntoView(id);
                return next;
            });
        },
        [results, scrollResultIntoView],
    );

    useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            const active = document.activeElement;
            const inSearch = active === searchRef.current;
            const typing = isTypingTarget(active);

            if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey && !inSearch) {
                if (!typing) {
                    e.preventDefault();
                    searchRef.current?.focus();
                }
                return;
            }

            if (typing) return;

            if (!results?.length || busy) return;

            if (e.key === "ArrowDown") {
                e.preventDefault();
                moveFocus(1);
                return;
            }

            if (e.key === "ArrowUp") {
                e.preventDefault();
                moveFocus(-1);
                return;
            }

            if (e.key === "Enter" && focusIndex !== null) {
                e.preventDefault();
                const r = results[focusIndex];
                if (r) setExpanded(r);
                return;
            }

            if (e.key === "Escape" && expandedId) {
                e.preventDefault();
                setExpanded(null);
                listRef.current?.focus();
            }
        };

        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [results, busy, focusIndex, expandedId, moveFocus, setExpanded]);

    useEffect(() => {
        if (!focusedChunkId) return;
        const el = document.getElementById(`brain-result-${focusedChunkId}`)?.querySelector<HTMLElement>(
            '[role="option"]',
        );
        el?.focus({ preventScroll: true });
    }, [focusedChunkId]);

    const askAssistant = (r: BrainSearchResult) => {
        sessionStorage.setItem(
            "shinrai.composer.prefill",
            `${messages.brainDeepLinkPrefix} "${r.title}" (p.${r.page_start}): ${r.content.slice(0, 280)}`,
        );
        router.push(productPath(product, "assistant"));
    };

    return (
        <section className="brain-search" aria-label={messages.brain}>
            <form
                className="brain-search-form"
                onSubmit={(e) => {
                    e.preventDefault();
                    void search();
                }}
            >
                <div className="brain-search-field-wrap">
                    <input
                        ref={searchRef}
                        name="brain-query"
                        type="search"
                        className="brain-search-field"
                        placeholder={copy.searchLabel}
                        aria-label={copy.searchLabel}
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        autoComplete="off"
                        spellCheck={false}
                    />
                    {query.length > 0 && (
                        <button
                            type="button"
                            className="brain-search-clear"
                            onClick={() => {
                                setQuery("");
                                searchRef.current?.focus();
                            }}
                            aria-label={copy.clear}
                        >
                            ×
                        </button>
                    )}
                </div>
                <button
                    type="submit"
                    className="shinrai-btn shinrai-btn-primary brain-search-submit"
                    disabled={busy || !query.trim()}
                    aria-busy={busy}
                >
                    {copy.search}
                </button>
            </form>
            {showHints && (
                <p className="brain-search-hint" aria-hidden="true">
                    {copy.keyboardHint}
                </p>
            )}

            {error && (
                <p className="brain-error" role="alert">
                    {error}
                </p>
            )}

            {busy && <SkeletonBrainResults count={5} />}

            {!busy && !hasSearched && results === null && !error && (
                <EmptyState
                    icon={<NavIconBrain className="h-7 w-7" />}
                    title={copy.preSearchTitle}
                    description={showHints ? copy.preSearchBody : undefined}
                    className="brain-empty-presearch"
                />
            )}

            {!busy && hasSearched && results !== null && results.length === 0 && !error && (
                <EmptyState
                    icon={
                        <svg
                            width="22"
                            height="22"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="2"
                            aria-hidden="true"
                        >
                            <circle cx="11" cy="11" r="7" />
                            <path d="m21 21-4.3-4.3" />
                        </svg>
                    }
                    title={messages.noResults}
                    description={showHints ? messages.brainHint : undefined}
                />
            )}

            {!busy && results !== null && results.length > 0 && (
                <div className="brain-results-wrap">
                    <div className="brain-results-meta">
                        <span className="brain-results-count">{copy.resultCount(results.length)}</span>
                        {degradeMessage && (
                            <p className="brain-degrade-note" role="status">
                                {degradeMessage}
                            </p>
                        )}
                    </div>
                    <ul
                        ref={listRef}
                        className="brain-results-list stagger-in"
                        role="listbox"
                        aria-label={copy.searchLabel}
                        tabIndex={-1}
                    >
                        {results.map((r, index) => {
                            const isExpanded = expandedId === r.chunk_id;
                            const isFocused = focusedChunkId === r.chunk_id;
                            const relevancePct = Math.max(8, Math.round((r.score / maxScore) * 100));
                            const rank = index + 1;

                            return (
                                <li key={r.chunk_id} id={`brain-result-${r.chunk_id}`} role="presentation">
                                    <div
                                        role="option"
                                        aria-selected={isFocused || isExpanded}
                                        className={`brain-result-row ${isFocused ? "brain-result-row-focused" : ""} ${
                                            isExpanded ? "brain-result-row-expanded" : ""
                                        }`}
                                        onClick={() => {
                                            setFocusIndex(index);
                                            setExpanded(r);
                                        }}
                                        onKeyDown={(e) => {
                                            if (e.key === "Enter" || e.key === " ") {
                                                e.preventDefault();
                                                setExpanded(r);
                                            }
                                        }}
                                        tabIndex={isFocused ? 0 : -1}
                                    >
                                        <div className="brain-result-header">
                                            <div className="brain-result-meta">
                                                <span className="brain-result-rank" aria-hidden="true">
                                                    #{rank}
                                                </span>
                                                <span className="brain-result-title">{r.title}</span>
                                                <span className="brain-result-page">
                                                    {formatPageRange(r.page_start, r.page_end, locale)}
                                                </span>
                                            </div>
                                            <div
                                                className="brain-relevance"
                                                aria-label={`${copy.relevance} ${rank}`}
                                            >
                                                <span className="brain-relevance-label">{copy.relevance}</span>
                                                <span className="brain-relevance-track" aria-hidden="true">
                                                    <span
                                                        className="brain-relevance-fill"
                                                        style={{ width: `${relevancePct}%` }}
                                                    />
                                                </span>
                                            </div>
                                        </div>
                                        <p className="brain-chunk-text">{r.content}</p>

                                        {isExpanded && (
                                            <div className="brain-evidence-panel">
                                                <CitationDocPanel
                                                    citation={{
                                                        ref: rank,
                                                        document_id: r.document_id,
                                                        title: r.title,
                                                        chunk_id: r.chunk_id,
                                                        chunk_index: r.chunk_index,
                                                        page_start: r.page_start,
                                                        page_end: r.page_end,
                                                        char_start: 0,
                                                        char_end: r.content.length,
                                                        evidence_type: r.evidence_type,
                                                        quote: r.content.trim(),
                                                    }}
                                                    quoteFocusKey={`brain-${r.chunk_id}`}
                                                />
                                                <button
                                                    type="button"
                                                    className="shinrai-btn shinrai-btn-ghost brain-ask-btn"
                                                    onClick={(e) => {
                                                        e.stopPropagation();
                                                        askAssistant(r);
                                                    }}
                                                >
                                                    {messages.askAssistantAboutThis}
                                                </button>
                                            </div>
                                        )}
                                    </div>
                                </li>
                            );
                        })}
                    </ul>
                </div>
            )}
        </section>
    );
}
