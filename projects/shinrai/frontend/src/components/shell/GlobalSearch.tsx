"use client";

/**
 * GlobalSearch — Mac Spotlight-style federated search (founder directive 2026-06-12).
 * Searches chats, knowledge, files, email, calendar, and app pages in one overlay.
 * Pattern reference: IDEABOX internal-rag GraphSearch (multi-lane results).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { NavIconSearch } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import {
    omnisearch,
    type OmnisearchCalendarHit,
    type OmnisearchChatHit,
    type OmnisearchEmailHit,
    type OmnisearchFileHit,
    type OmnisearchResponse,
    type BrainSearchResult,
} from "@/lib/coreClient";
import type { Messages, Product } from "@/lib/i18n";
import { productPath } from "@/lib/product-routes";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

type HitKind = "page" | "chat" | "knowledge" | "file" | "email" | "calendar";

interface FlatHit {
    kind: HitKind;
    id: string;
    title: string;
    subtitle?: string;
    href: string;
}

const CORP_PAGES = ["assistant", "email", "calendar", "meetings", "files", "brain", "approvals", "settings"] as const;
const EDU_PAGES = ["assistant", "grading", "exams", "files", "brain", "approvals", "settings"] as const;
const FACTORY_PAGE_ROUTES: Array<{ segment: string; labelKey: keyof Messages }> = [
    { segment: "assistant", labelKey: "assistant" },
    { segment: "email", labelKey: "email" },
    { segment: "cases", labelKey: "rfqCockpit" },
    { segment: "sketch", labelKey: "sketch" },
    { segment: "quotes", labelKey: "quotes" },
    { segment: "files", labelKey: "files" },
    { segment: "brain", labelKey: "brain" },
    { segment: "approvals", labelKey: "approvals" },
    { segment: "settings", labelKey: "settings" },
];

function matchPages(product: Product, query: string, messages: Messages): FlatHit[] {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    if (product === "factory") {
        return FACTORY_PAGE_ROUTES.filter(({ segment, labelKey }) => {
            const label = messages[labelKey]?.toLowerCase() ?? segment;
            return label.includes(q) || segment.includes(q);
        }).map(({ segment, labelKey }) => ({
            kind: "page" as const,
            id: segment,
            title: messages[labelKey] ?? segment,
            href: productPath(product, segment),
        }));
    }
    const segments = product === "education" ? EDU_PAGES : CORP_PAGES;
    return segments
        .filter((seg) => {
            const label = messages[seg as keyof Messages]?.toLowerCase() ?? seg;
            return label.includes(q) || seg.includes(q);
        })
        .map((seg) => ({
            kind: "page" as const,
            id: seg,
            title: messages[seg as keyof Messages] ?? seg,
            href: productPath(product, seg),
        }));
}

function flattenResults(
    product: Product,
    query: string,
    messages: Messages,
    data: OmnisearchResponse | null,
): FlatHit[] {
    const pages = matchPages(product, query, messages);
    if (!data) return pages;

    const chats: FlatHit[] = data.chats.map((c: OmnisearchChatHit) => ({
        kind: "chat",
        id: c.chat_id,
        title: c.title || messages.untitledChat,
        subtitle: c.snippet,
        href: `${productPath(product, "assistant")}?chat=${encodeURIComponent(c.chat_id)}`,
    }));

    const knowledge: FlatHit[] = data.knowledge.map((k: BrainSearchResult) => ({
        kind: "knowledge",
        id: k.chunk_id,
        title: k.title,
        subtitle: k.content.slice(0, 120),
        href: `${productPath(product, "brain")}?q=${encodeURIComponent(query)}`,
    }));

    const files: FlatHit[] = data.files.map((f: OmnisearchFileHit) => ({
        kind: "file",
        id: f.file_id,
        title: f.name,
        subtitle: f.kind,
        href: `${productPath(product, "files")}?file=${encodeURIComponent(f.file_id)}`,
    }));

    const email: FlatHit[] =
        product === "corporate" || product === "factory"
            ? data.email.map((m: OmnisearchEmailHit) => ({
                  kind: "email",
                  id: m.thread_id,
                  title: m.from_addr,
                  subtitle: m.snippet,
                  href: `${productPath(product, "email")}?thread=${encodeURIComponent(m.thread_id)}`,
              }))
            : [];

    const calendar: FlatHit[] =
        product === "corporate"
            ? data.calendar.map((e: OmnisearchCalendarHit) => ({
                  kind: "calendar",
                  id: e.event_id,
                  title: e.title,
                  subtitle: new Date(e.starts_at).toLocaleString(),
                  href: `${productPath(product, "calendar")}?event=${encodeURIComponent(e.event_id)}`,
              }))
            : [];

    return [...pages, ...chats, ...knowledge, ...files, ...email, ...calendar];
}

function groupByKind(hits: FlatHit[]) {
    return {
        page: hits.filter((h) => h.kind === "page"),
        chat: hits.filter((h) => h.kind === "chat"),
        knowledge: hits.filter((h) => h.kind === "knowledge"),
        file: hits.filter((h) => h.kind === "file"),
        email: hits.filter((h) => h.kind === "email"),
        calendar: hits.filter((h) => h.kind === "calendar"),
    };
}

export function GlobalSearch() {
    const { messages, product, session } = useApp();
    const router = useRouter();
    const [open, setOpen] = useState(false);
    const [query, setQuery] = useState("");
    const [results, setResults] = useState<OmnisearchResponse | null>(null);
    const [loading, setLoading] = useState(false);
    const [activeIdx, setActiveIdx] = useState(0);
    const inputRef = useRef<HTMLInputElement>(null);
    const abortRef = useRef<AbortController | null>(null);

    const openSpotlight = useCallback(() => {
        setOpen(true);
        requestAnimationFrame(() => inputRef.current?.focus());
    }, []);

    const closeSpotlight = useCallback(() => {
        setOpen(false);
        abortRef.current?.abort();
    }, []);

    const flatHits = useMemo(
        () => flattenResults(product, query, messages, results),
        [product, query, messages, results],
    );
    const grouped = useMemo(() => groupByKind(flatHits), [flatHits]);

    useEffect(() => {
        setActiveIdx(0);
    }, [query, results]);

    useEffect(() => {
        const onKey = (e: KeyboardEvent) => {
            const mod = e.metaKey || e.ctrlKey;
            if (mod && e.key.toLowerCase() === "k") {
                e.preventDefault();
                if (open) closeSpotlight();
                else openSpotlight();
                return;
            }
            if (e.key === "/" && !mod && !e.altKey) {
                const t = e.target as HTMLElement;
                if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable) return;
                e.preventDefault();
                openSpotlight();
            }
        };
        document.addEventListener("keydown", onKey);
        return () => document.removeEventListener("keydown", onKey);
    }, [open, openSpotlight, closeSpotlight]);

    useEffect(() => {
        if (!open) return;
        const prev = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        return () => {
            document.body.style.overflow = prev;
        };
    }, [open]);

    useEffect(() => {
        if (!open || !session) return;
        const q = query.trim();
        if (q.length < 2) {
            setResults(null);
            setLoading(false);
            return;
        }
        abortRef.current?.abort();
        const ac = new AbortController();
        abortRef.current = ac;
        setLoading(true);
        const t = window.setTimeout(() => {
            void omnisearch({ token: session.token, product }, q, ac.signal)
                .then((r) => {
                    if (!ac.signal.aborted) setResults(r);
                })
                .catch(() => {
                    if (!ac.signal.aborted) setResults(null);
                })
                .finally(() => {
                    if (!ac.signal.aborted) setLoading(false);
                });
        }, 220);
        return () => {
            clearTimeout(t);
            ac.abort();
        };
    }, [open, query, session, product]);

    const navigate = useCallback(
        (hit: FlatHit) => {
            closeSpotlight();
            setQuery("");
            setResults(null);
            router.push(hit.href);
        },
        [closeSpotlight, router],
    );

    const onOverlayKeyDown = (e: React.KeyboardEvent) => {
        if (e.key === "Escape") {
            e.preventDefault();
            closeSpotlight();
            return;
        }
        if (e.key === "ArrowDown") {
            e.preventDefault();
            setActiveIdx((i) => Math.min(i + 1, Math.max(flatHits.length - 1, 0)));
        }
        if (e.key === "ArrowUp") {
            e.preventDefault();
            setActiveIdx((i) => Math.max(i - 1, 0));
        }
        if (e.key === "Enter" && flatHits[activeIdx]) {
            e.preventDefault();
            navigate(flatHits[activeIdx]);
        }
    };

    const columnEntries = useMemo(() => {
        const visible = [
            { key: "page" as const, label: messages.searchColumnPages, items: grouped.page, show: true },
            { key: "chat" as const, label: messages.searchColumnChats, items: grouped.chat, show: true },
            {
                key: "knowledge" as const,
                label: messages.searchColumnKnowledge,
                items: grouped.knowledge,
                show: true,
            },
            { key: "file" as const, label: messages.searchColumnFiles, items: grouped.file, show: true },
            {
                key: "email" as const,
                label: messages.searchColumnEmail,
                items: grouped.email,
                show: product === "corporate" || product === "factory",
            },
            {
                key: "calendar" as const,
                label: messages.searchColumnCalendar,
                items: grouped.calendar,
                show: product === "corporate",
            },
        ].filter((c) => c.show);
        let idx = 0;
        return visible.map((col) => ({
            ...col,
            items: col.items.map((hit) => ({ hit, flatIdx: idx++ })),
        }));
    }, [grouped, product, messages]);

    const spotlight =
        open &&
        createPortal(
            <div
                className="fixed inset-0 z-[200] flex items-center justify-center p-4 sm:p-6"
                role="dialog"
                aria-modal="true"
                aria-label={messages.spotlightTitle}
                onKeyDown={onOverlayKeyDown}
            >
                <button
                    type="button"
                    aria-label={messages.close}
                    className="absolute inset-0 border-0 bg-[color-mix(in_srgb,var(--bg)_72%,#000_28%)] backdrop-blur-2xl backdrop-saturate-150"
                    onClick={closeSpotlight}
                />
                <div className="glass-panel relative flex max-h-[min(82vh,720px)] min-h-[min(42vh,320px)] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-[var(--glass-border)] shadow-[var(--shadow-3)]">
                    <div className="shrink-0 border-b border-[var(--line)] px-4 py-4 sm:px-5">
                        <div className="flex items-center gap-3">
                            <NavIconSearch className="h-5 w-5 shrink-0 text-[var(--color-muted)]" />
                            <input
                                ref={inputRef}
                                name="global-search"
                                className="min-w-0 flex-1 bg-transparent text-base outline-none"
                                placeholder={messages.globalSearch}
                                aria-label={messages.spotlightTitle}
                                value={query}
                                onChange={(e) => setQuery(e.target.value)}
                                autoComplete="off"
                                spellCheck={false}
                            />
                            {loading && (
                                <span className="shinrai-spinner h-4 w-4 shrink-0" aria-hidden />
                            )}
                            <kbd className="hidden shrink-0 rounded-md border border-[var(--line)] px-1.5 py-0.5 text-[10px] text-[var(--color-muted)] sm:inline">
                                esc
                            </kbd>
                        </div>
                        <p className="mt-2 pl-8 text-xs leading-relaxed text-[var(--color-muted)]">
                            {messages.spotlightHint}
                            <span className="ml-2 rounded border border-[var(--line)] px-1 py-px text-[10px] opacity-80">
                                ⌘K
                            </span>
                        </p>
                    </div>

                    <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
                        {query.trim().length < 2 ? (
                            <p className="py-8 text-center text-sm text-[var(--color-muted)]">
                                {messages.searchTypeHint}
                            </p>
                        ) : flatHits.length === 0 && !loading ? (
                            <p className="py-8 text-center text-sm text-[var(--color-muted)]">
                                {messages.searchNoResults}
                            </p>
                        ) : (
                            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
                                {columnEntries.map((col) => (
                                    <section key={col.key} className="min-w-0">
                                        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                                            {col.label}
                                        </h3>
                                        {col.items.length === 0 ? (
                                            <p className="text-xs text-[var(--color-muted)] opacity-70">
                                                {messages.searchNoResults}
                                            </p>
                                        ) : (
                                            <ul className="space-y-1">
                                                {col.items.map(({ hit, flatIdx }) => {
                                                    const active = flatIdx === activeIdx;
                                                    return (
                                                        <li key={`${hit.kind}-${hit.id}`}>
                                                            <button
                                                                type="button"
                                                                className={`w-full rounded-lg px-2.5 py-2 text-left transition ${
                                                                    active
                                                                        ? "bg-[color-mix(in_srgb,var(--accent)_14%,transparent)] ring-1 ring-[color-mix(in_srgb,var(--accent)_35%,var(--line))]"
                                                                        : "hover:bg-[color-mix(in_srgb,var(--line)_40%,transparent)]"
                                                                }`}
                                                                onMouseEnter={() => setActiveIdx(flatIdx)}
                                                                onClick={() => navigate(hit)}
                                                            >
                                                                <p className="truncate text-sm font-medium">
                                                                    {hit.title}
                                                                </p>
                                                                {hit.subtitle && (
                                                                    <p className="truncate text-xs text-[var(--color-muted)]">
                                                                        {hit.subtitle}
                                                                    </p>
                                                                )}
                                                            </button>
                                                        </li>
                                                    );
                                                })}
                                            </ul>
                                        )}
                                    </section>
                                ))}
                            </div>
                        )}
                    </div>
                </div>
            </div>,
            document.body,
        );

    return (
        <>
            <button
                type="button"
                className="shinrai-btn shinrai-btn-ghost h-11 w-11 shrink-0 p-0 sm:hidden"
                onClick={openSpotlight}
                aria-label={messages.globalSearch}
                aria-expanded={open}
                title={messages.globalSearch}
            >
                <NavIconSearch className="h-[18px] w-[18px]" />
            </button>

            <div
                role="search"
                className="hidden min-w-0 flex-1 justify-start sm:flex"
            >
                <button
                    type="button"
                    className="flex w-full max-w-xl cursor-text items-center gap-2.5 overflow-hidden rounded-full border px-4 py-2 transition hover:border-[color-mix(in_srgb,var(--accent)_35%,var(--line))]"
                    style={{
                        background: "var(--surface)",
                        border: "1px solid var(--line)",
                    }}
                    onClick={openSpotlight}
                    aria-label={messages.globalSearch}
                    aria-expanded={open}
                >
                    <NavIconSearch className="h-[18px] w-[18px] shrink-0 text-[var(--color-muted)]" />
                    <span className="min-w-0 flex-1 truncate text-left text-sm text-[var(--color-muted)]">
                        {messages.globalSearch}
                    </span>
                    <kbd className="hidden shrink-0 rounded-md border border-[var(--line)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--color-muted)] sm:inline">
                        ⌘K
                    </kbd>
                </button>
            </div>

            {spotlight}
        </>
    );
}
