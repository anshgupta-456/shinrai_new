"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { dockAsk } from "@/components/dock/AssistantDock";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { NavIconEmail } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { formatInboxDate, parseSenderName, senderInitial } from "@/lib/emailFormat";
import type { InboxThreadDetail, InboxThreadSummary } from "@/lib/coreClient";

/**
 * CSP injected into the sandboxed email HTML iframe.
 * Scripts are blocked by sandbox (no allow-scripts) + regex strip; this CSP
 * governs passive resources. `https:` is required so real marketing/corporate
 * mail can load remote images, fonts, and linked CSS. `http:` stays blocked.
 * Tradeoff: remote tracking pixels may load when the user views rich HTML —
 * same class of egress as any HTML mail client; sandbox still blocks JS.
 */
const EMAIL_HTML_CSP = [
    "default-src 'none'",
    "style-src 'unsafe-inline' https:",
    "style-src-elem 'unsafe-inline' https:",
    "img-src data: https:",
    "font-src data: https:",
    "media-src data: https:",
].join("; ");

/** Plain body that is really HTML (or HTML-only marketing mail) without a separate html part. */
function looksLikeHtmlBody(text: string): boolean {
    const t = text.trim();
    if (!t) return false;
    if (/<html[\s>]/i.test(t) || /<(table|div|style|body|center)[\s>]/i.test(t)) return true;
    return (t.match(/&#\d+;/g)?.length ?? 0) >= 8;
}

function decodeHtmlEntities(text: string): string {
    if (typeof document === "undefined") return text;
    const ta = document.createElement("textarea");
    ta.innerHTML = text;
    return ta.value;
}

function buildEmailSrcDoc(rawHtml: string, isDark: boolean): string {
    const skin = isDark
        ? "body{margin:0;padding:12px;font-family:system-ui,sans-serif;line-height:1.5;background:#1f1c19;color:#e6e1d9;} a{color:#e8a878;}"
        : "body{margin:0;padding:12px;font-family:system-ui,sans-serif;line-height:1.5;background:#fff;color:#111;} a{color:#c45c3e;}";
    const stripped = rawHtml
        .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
        .replace(/\son\w+\s*=\s*["'][^"']*["']/gi, "")
        .replace(/\sjavascript:/gi, " ")
        .replace(/\bhttp:\/\//gi, "https://");
    return `<meta http-equiv="Content-Security-Policy" content="${EMAIL_HTML_CSP}"><style>${skin} img{max-width:100%;height:auto;}</style>${stripped}`;
}

function resolvedThemeDark(theme: string): boolean {
    if (theme === "dark") return true;
    if (theme === "light") return false;
    return typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

type TriageUrgency = "urgent" | "normal" | "low";

type InboxThreadWithTriage = InboxThreadSummary & {
    triage?: { urgency: TriageUrgency; summary?: string };
};

function isTypingTarget(el: Element | null): boolean {
    if (!el) return false;
    const tag = el.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
    return (el as HTMLElement).isContentEditable;
}

function isDialogOpen(): boolean {
    return document.querySelector('[role="dialog"]:not([hidden])') !== null;
}

function threadSearchHaystack(t: InboxThreadSummary): string {
    return [t.from, t.subject, t.snippet].filter(Boolean).join("\n");
}

function threadMatchesQuery(t: InboxThreadSummary, query: string, locale: string): boolean {
    const q = query.trim();
    if (!q) return true;
    const loc = locale === "ja" ? "ja" : "en";
    const needle = q.toLocaleLowerCase(loc);
    const hay = threadSearchHaystack(t).toLocaleLowerCase(loc);
    return hay.includes(needle);
}

function triageUrgencyLabel(urgency: TriageUrgency, locale: string): string {
    const labels: Record<TriageUrgency, { en: string; ja: string }> = {
        urgent: { en: "Urgent", ja: "緊急" },
        normal: { en: "Normal", ja: "通常" },
        low: { en: "Low", ja: "低" },
    };
    return locale === "ja" ? labels[urgency].ja : labels[urgency].en;
}

function scrollThreadIntoView(threadId: string) {
    document.getElementById(`email-thread-${threadId}`)?.scrollIntoView({ block: "nearest" });
}

interface MessagePaneProps {
    thread: InboxThreadDetail | null;
    loading: boolean;
    onBack?: () => void;
}

function MessageSkeleton() {
    return (
        <div className="flex min-h-0 flex-1 flex-col p-6" aria-hidden="true">
            <div className="mb-4 space-y-2">
                <div className="shinrai-skeleton h-6 w-3/4" />
                <div className="shinrai-skeleton h-3 w-1/3" />
            </div>
            <div className="space-y-6">
                {Array.from({ length: 2 }).map((_, i) => (
                    <div key={i} className="space-y-2">
                        <div className="shinrai-skeleton h-3 w-24" />
                        <div className="shinrai-skeleton h-16 w-full" />
                    </div>
                ))}
            </div>
        </div>
    );
}

export function MessagePane({ thread, loading, onBack }: MessagePaneProps) {
    const { messages, locale, product, theme } = useApp();
    // Per-message display mode for emails that have both plain and rich versions.
    // "rich" (default when available) | "plain"
    const [modeById, setModeById] = useState<Record<string, "rich" | "plain">>({});

    const toggleMode = (id: string) => {
        setModeById((prev: Record<string, "rich" | "plain">) => ({
            ...prev,
            [id]: (prev[id] ?? "rich") === "rich" ? "plain" : "rich",
        }));
    };

    // Detect common "this email is HTML only, please visit the URL" boilerplate that many
    // Japanese (and some EN) corporate senders include when the rich version is the real one.
    // If we see it, we surface a friendly banner so the user knows the styled content below
    // is the intended experience (matching what they see in Gmail etc.).
    function isHtmlOnlyNotice(text: string): boolean {
        if (!text) return false;
        const t = text.toLowerCase();
        return (
            t.includes("html形式") ||
            t.includes("html形式で配信") ||
            t.includes("this email is in html format") ||
            t.includes("this message is in html") ||
            t.includes("こちらのメールはhtml形式") ||
            /visit.*url|下記urlから.*ご覧|please visit the following url/i.test(text)
        );
    }

    if (loading) {
        return <MessageSkeleton />;
    }
    if (!thread) {
        return (
            <EmptyState
                className="flex-1"
                icon={<NavIconEmail className="h-7 w-7" />}
                title={messages.selectThread}
                description={messages.emailSelectHint}
            />
        );
    }
    const last = thread.messages.at(-1);
    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const isDark = resolvedThemeDark(theme);
    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            {onBack && (
                <div className="shinrai-pane-header flex items-center gap-2 px-3 py-2">
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-sm"
                        onClick={onBack}
                    >
                        ← {messages.backToInbox}
                    </button>
                </div>
            )}
            <header className="shinrai-email-reader-header shinrai-pane-header px-5 py-4">
                <h2 className="font-display text-lg font-semibold leading-snug">{thread.subject}</h2>
                {last && (
                    <p className="mt-1.5 text-xs text-[var(--color-muted)]">
                        {parseSenderName(last.from)} ·{" "}
                        {new Date(last.date).toLocaleString(loc, {
                            dateStyle: "medium",
                            timeStyle: "short",
                        })}
                    </p>
                )}
            </header>
            <div className="shinrai-email-reader-body min-h-0 flex-1 overflow-y-auto px-5 py-4">
                {thread.messages.map((m, idx) => {
                    const htmlSource =
                        m.body_html || (looksLikeHtmlBody(m.body_text || "") ? m.body_text : "");
                    const hasRich = !!htmlSource;
                    const currentMode = modeById[m.message_id] ?? (hasRich ? "rich" : "plain");
                    const showRich = hasRich && currentMode === "rich";
                    const noticeInPlain = isHtmlOnlyNotice(m.body_text || "");
                    const noticeInHtml = hasRich && isHtmlOnlyNotice(m.body_html || "");

                    return (
                        <article
                            key={m.message_id}
                            className={`email-message-card mb-5 rounded-xl px-4 py-3 text-sm leading-relaxed [overflow-wrap:anywhere] ${
                                idx === thread.messages.length - 1
                                    ? "shinrai-email-message-latest"
                                    : "shinrai-email-message"
                            }`}
                        >
                            {/* Rich email header (From / To / Date) like real mailboxes + toggle */}
                            <div className="mb-2 flex items-start justify-between border-b border-[color-mix(in_srgb,var(--color-ink)_10%,transparent)] pb-1.5 text-xs">
                                <div>
                                    <div className="font-semibold text-[var(--color-ink)]">
                                        {parseSenderName(m.from)}
                                    </div>
                                    {m.to && (
                                        <div className="text-[var(--color-muted)]">
                                            to: {m.to}
                                        </div>
                                    )}
                                    <div className="text-[var(--color-muted)]">
                                        {new Date(m.date).toLocaleString(loc, {
                                            dateStyle: "medium",
                                            timeStyle: "short",
                                        })}
                                    </div>
                                </div>

                                {hasRich && (
                                    <button
                                        type="button"
                                        onClick={() => toggleMode(m.message_id)}
                                        className="shinrai-btn shinrai-btn-ghost px-2 py-0.5 text-[10px] tracking-wide"
                                        title="Toggle between plain text and the rich HTML version sent by the provider"
                                    >
                                        {currentMode === "rich" ? messages.plainText : messages.richHTML}
                                    </button>
                                )}
                            </div>

                            {/* Helpful banner for the very common "this is an HTML email, visit the URL" pattern
                                that appears in many corporate (especially JP) messages like the Canon example.
                                We still render the best content we have; the banner explains why it looks styled. */}
                            {(noticeInPlain || noticeInHtml) && (
                                <div className="mb-2 rounded border border-[color-mix(in_srgb,var(--color-gold)_30%,transparent)] bg-[color-mix(in_srgb,var(--color-gold)_8%,transparent)] px-2 py-1 text-[10px] text-[var(--color-muted)]">
                                    {messages.emailHtmlOnlyNotice}
                                </div>
                            )}

                            {/* Body rendering.
                                - Rich HTML from the provider is shown in a strongly sandboxed iframe (primary defense
                                  against scripts/trackers in real marketing mail).
                                - Toggle allows falling back to the plain text part.
                                - When we only have plain (or the plain is the notice), we still show it cleanly. */}
                            {showRich ? (
                                <iframe
                                    title={`email-${m.message_id}`}
                                    // NO allow-same-origin: opaque origin — email HTML cannot
                                    // reach the parent session/DOM. allow-popups lets links open.
                                    sandbox="allow-popups allow-popups-to-escape-sandbox"
                                    srcDoc={buildEmailSrcDoc(htmlSource, isDark)}
                                    className="email-html-frame w-full border-0"
                                    style={{ minHeight: "480px" }}
                                />
                            ) : (
                                <div className="shinrai-email-message-plain whitespace-pre-wrap text-[var(--color-ink)]">
                                    {decodeHtmlEntities(m.body_text || m.subject)}
                                </div>
                            )}

                            {hasRich && (
                                <div className="mt-1 text-right text-[10px] text-[var(--color-muted)]">
                                    {messages.emailRichContent}
                                </div>
                            )}
                        </article>
                    );
                })}
            </div>
            <footer className="shinrai-pane-header flex gap-2 px-4 py-3">
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary text-sm"
                    onClick={() => dockAsk("email", messages.dockDraftReplyPrompt)}
                >
                    ✦ {messages.replyWithAI}
                </button>
                <Link href={productPath(product, "assistant")} className="shinrai-btn shinrai-btn-ghost text-sm">
                    {messages.openInAssistant}
                </Link>
            </footer>
        </div>
    );
}

interface ThreadListProps {
    threads: InboxThreadSummary[];
    selectedId: string | null;
    onSelect: (id: string | null) => void;
    loading: boolean;
    composeOpen?: boolean;
    variant?: "compact" | "gmail";
}

export function ThreadList({
    threads,
    selectedId,
    onSelect,
    loading,
    composeOpen = false,
    variant = "compact",
}: ThreadListProps) {
    const { messages, locale } = useApp();
    const [query, setQuery] = useState("");
    const searchRef = useRef<HTMLInputElement>(null);
    const listRef = useRef<HTMLUListElement>(null);

    const searchPlaceholder = locale === "ja" ? "受信トレイを検索…" : "Search inbox…";
    const searchLabel = locale === "ja" ? "受信トレイを検索" : "Search inbox";

    const filtered = useMemo(
        () => threads.filter((t) => threadMatchesQuery(t, query, locale)),
        [threads, query, locale],
    );

    const activeDescendantId = selectedId ? `email-thread-${selectedId}` : undefined;

    const moveSelection = useCallback(
        (delta: number) => {
            if (filtered.length === 0) return;
            const idx = filtered.findIndex((t) => t.thread_id === selectedId);
            const nextIdx =
                idx < 0
                    ? delta > 0
                        ? 0
                        : filtered.length - 1
                    : Math.max(0, Math.min(filtered.length - 1, idx + delta));
            const nextId = filtered[nextIdx].thread_id;
            onSelect(nextId);
            scrollThreadIntoView(nextId);
        },
        [filtered, selectedId, onSelect],
    );

    useEffect(() => {
        if (selectedId) scrollThreadIntoView(selectedId);
    }, [selectedId]);

    useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            if (composeOpen || isDialogOpen()) return;
            if (isTypingTarget(document.activeElement)) return;

            if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey) {
                e.preventDefault();
                searchRef.current?.focus();
                return;
            }

            if (e.key === "Escape" && selectedId) {
                e.preventDefault();
                onSelect(null);
                listRef.current?.focus();
                return;
            }

            if (e.key === "j" || e.key === "ArrowDown") {
                e.preventDefault();
                moveSelection(1);
                return;
            }

            if (e.key === "k" || e.key === "ArrowUp") {
                e.preventDefault();
                moveSelection(-1);
                return;
            }

            if (e.key === "Enter" && !selectedId && filtered.length > 0) {
                e.preventDefault();
                const id = filtered[0].thread_id;
                onSelect(id);
                scrollThreadIntoView(id);
            }
        };

        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [composeOpen, selectedId, filtered, onSelect, moveSelection]);

    if (loading) {
        return <SkeletonThreadList />;
    }
    if (threads.length === 0) {
        return (
            <EmptyState
                icon={<NavIconEmail className="h-7 w-7" />}
                title={messages.inboxFolder}
                description={messages.connectGoogleCta}
            />
        );
    }

    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className="email-inbox-search-row">
                <input
                    ref={searchRef}
                    type="search"
                    className="email-inbox-search"
                    placeholder={searchPlaceholder}
                    aria-label={searchLabel}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Escape") {
                            e.preventDefault();
                            setQuery("");
                            (e.target as HTMLInputElement).blur();
                        }
                        if (e.key === "ArrowDown" && filtered.length > 0) {
                            e.preventDefault();
                            const id = selectedId ?? filtered[0].thread_id;
                            if (!selectedId) onSelect(id);
                            scrollThreadIntoView(id);
                            listRef.current?.focus();
                        }
                    }}
                />
                {query.trim() && (
                    <span className="email-inbox-search-count" aria-live="polite">
                        {filtered.length}/{threads.length}
                    </span>
                )}
            </div>
            {filtered.length === 0 ? (
                <p className="email-inbox-search-empty" role="status">
                    {messages.searchNoResults}
                </p>
            ) : (
                <ul
                    ref={listRef}
                    className="email-thread-listbox"
                    role="listbox"
                    aria-label={messages.inboxFolder}
                    aria-activedescendant={activeDescendantId}
                    tabIndex={0}
                >
                    {filtered.map((t) => {
                        const row = t as InboxThreadWithTriage;
                        const selected = selectedId === t.thread_id;
                        const sender = parseSenderName(t.from);
                        const subject = t.subject?.trim() || "—";
                        const preview = t.snippet?.trim();
                        const urgency: TriageUrgency =
                            row.triage?.urgency === "urgent" || row.triage?.urgency === "low"
                                ? row.triage.urgency
                                : "normal";
                        const pillClass =
                            urgency === "urgent"
                                ? "email-triage-pill--urgent"
                                : urgency === "low"
                                  ? "email-triage-pill--low"
                                  : "email-triage-pill--normal";
                        return (
                            <li key={t.thread_id} role="presentation">
                                <button
                                    id={`email-thread-${t.thread_id}`}
                                    type="button"
                                    role="option"
                                    aria-selected={selected}
                                    tabIndex={selected ? 0 : -1}
                                    onClick={() => onSelect(t.thread_id)}
                                    className={`email-thread-row ${variant === "gmail" ? "email-thread-row-gmail" : ""} ${selected ? "email-thread-row-selected" : ""} ${t.unread ? "email-thread-row-unread" : ""}`}
                                >
                                    {variant === "gmail" && (
                                        <span className="email-thread-checkbox" aria-hidden="true" />
                                    )}
                                    <span className="email-thread-avatar" aria-hidden="true">
                                        {senderInitial(t.from)}
                                    </span>
                                    {variant === "gmail" ? (
                                        <>
                                            <span className="email-thread-sender truncate">{sender}</span>
                                            <span className="email-thread-gmail-main truncate">
                                                <span className="email-thread-subject">{subject}</span>
                                                {preview && (
                                                    <span className="email-thread-preview">
                                                        {" "}
                                                        — {preview}
                                                    </span>
                                                )}
                                                {row.triage?.summary && (
                                                    <span className="email-thread-preview">
                                                        {" "}
                                                        · {row.triage.summary}
                                                    </span>
                                                )}
                                            </span>
                                            <time
                                                className="email-thread-date shrink-0"
                                                dateTime={t.date}
                                            >
                                                {formatInboxDate(t.date, locale)}
                                            </time>
                                        </>
                                    ) : (
                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-baseline justify-between gap-2">
                                                <span className="email-thread-sender truncate">{sender}</span>
                                                <time
                                                    className="email-thread-date shrink-0"
                                                    dateTime={t.date}
                                                >
                                                    {formatInboxDate(t.date, locale)}
                                                </time>
                                            </div>
                                            <p className="email-thread-subject truncate">{subject}</p>
                                            {preview && (
                                                <p className="email-thread-preview truncate">{preview}</p>
                                            )}
                                            {row.triage && (
                                                <div className="email-thread-triage">
                                                    <span className={`email-triage-pill ${pillClass}`}>
                                                        {triageUrgencyLabel(urgency, locale)}
                                                    </span>
                                                    {row.triage.summary && (
                                                        <span className="email-thread-preview truncate text-[11px] opacity-80">
                                                            {row.triage.summary}
                                                        </span>
                                                    )}
                                                </div>
                                            )}
                                        </div>
                                    )}
                                    {t.unread && (
                                        <span
                                            className="email-thread-unread-dot"
                                            aria-label={messages.needsYou}
                                        />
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

function EmailAgentRail({
    thread,
    threads,
}: {
    thread: InboxThreadDetail | null;
    threads: InboxThreadSummary[];
}) {
    const { messages } = useApp();
    const [input, setInput] = useState("");
    const latestMsg = thread?.messages.at(-1);

    const submit = (e: React.FormEvent) => {
        e.preventDefault();
        if (!input.trim()) return;
        dockAsk("email", input.trim());
        setInput("");
    };

    return (
        <aside className="email-gmail-agent-rail" aria-label="SHINRAI email agent">
            <div className="email-gmail-agent-rail-header">
                <div className="flex items-center gap-2">
                    <svg className="h-5 w-5 text-[var(--accent)]" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
                    </svg>
                    <span className="font-display text-sm font-semibold">SHINRAI</span>
                </div>
                <button type="button" className="email-gmail-action-btn" aria-label="Close panel">
                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <line x1="18" y1="6" x2="6" y2="18" />
                        <line x1="6" y1="6" x2="18" y2="18" />
                    </svg>
                </button>
            </div>
            <div className="email-gmail-agent-rail-body">
                <div className="email-gmail-agent-rail-content">
                    {thread ? (
                        <div className="space-y-4">
                            <h3 className="text-sm font-semibold text-[var(--fg)]">Find information</h3>
                            <p className="text-xs text-[var(--color-muted)] leading-relaxed">
                                Ask SHINRAI to summarize the thread, draft a response, or extract key action items from this conversation.
                            </p>
                            {latestMsg?.body_text && (
                                <div className="rounded-xl border border-[var(--line)] bg-white/40 p-3 text-xs leading-relaxed">
                                    <p className="font-semibold mb-1">Recent Message Summary</p>
                                    <p className="line-clamp-4 text-[var(--color-muted)]">{latestMsg.body_text}</p>
                                </div>
                            )}
                        </div>
                    ) : (
                        <div className="space-y-3">
                            <h3 className="text-sm font-semibold text-[var(--fg)]">Inbox Overview</h3>
                            <p className="text-xs text-[var(--color-muted)] leading-relaxed">
                                You have {threads.length} messages in your inbox.
                            </p>
                        </div>
                    )}
                </div>
                <div className="email-gmail-agent-rail-footer">
                    <div className="email-gmail-agent-chips">
                        <button
                            type="button"
                            className="email-gmail-agent-chip"
                            onClick={() => dockAsk("email", messages.agentEmailCatchUpPrompt)}
                        >
                            Summarize this email
                        </button>
                        <button
                            type="button"
                            className="email-gmail-agent-chip"
                            onClick={() => dockAsk("email", messages.dockDraftReplyPrompt)}
                        >
                            Draft a reply
                        </button>
                        <button
                            type="button"
                            className="email-gmail-agent-chip"
                            onClick={() => dockAsk("email", "List all action items from this email thread.")}
                        >
                            List action items
                        </button>
                    </div>
                    <form onSubmit={submit} className="email-gmail-agent-input-container">
                        <input
                            type="text"
                            className="email-gmail-agent-input"
                            placeholder="Ask SHINRAI..."
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                        />
                        <button type="submit" className="email-gmail-action-btn" disabled={!input.trim()}>
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <line x1="22" y1="2" x2="11" y2="13" />
                                <polygon points="22 2 15 22 11 13 2 9 22 2" />
                            </svg>
                        </button>
                    </form>
                </div>
            </div>
        </aside>
    );
}

interface EmailShellProps {
    threads: InboxThreadSummary[];
    thread: InboxThreadDetail | null;
    selectedId: string | null;
    onSelect: (id: string | null) => void;
    onRefresh: () => void;
    onCompose: () => void;
    loading: boolean;
    detailLoading: boolean;
    connected: boolean;
    composeOpen?: boolean;
}

export function EmailShell({
    threads,
    thread,
    selectedId,
    onSelect,
    onRefresh,
    onCompose,
    loading,
    detailLoading,
    connected,
    composeOpen = false,
}: EmailShellProps) {
    const { messages } = useApp();
    const [activeFolder, setActiveFolder] = useState("inbox");

    if (!connected) {
        return (
            <GoogleConnectPanel
                description={messages.connectGoogleCta}
                variant="page"
            />
        );
    }

    return (
        <div className="email-gmail-shell">
            {/* Folder Sidebar */}
            <aside className="email-gmail-sidebar">
                <button
                    type="button"
                    className="email-gmail-compose-btn"
                    onClick={onCompose}
                >
                    <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M12 20h9M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
                    </svg>
                    <span>{messages.compose}</span>
                </button>
                <nav className="email-gmail-folder-list">
                    <button
                        type="button"
                        className={`email-gmail-folder-item ${activeFolder === "inbox" ? "email-gmail-folder-item-active" : ""}`}
                        onClick={() => {
                            setActiveFolder("inbox");
                            onSelect(null);
                        }}
                    >
                        <div className="flex items-center gap-3">
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <rect x="3" y="4" width="18" height="16" rx="2" />
                                <path d="m3 8 9 6 9-6" />
                            </svg>
                            <span>{messages.inboxFolder}</span>
                        </div>
                        {threads.filter(t => t.unread).length > 0 && (
                            <span className="text-xs font-semibold">{threads.filter(t => t.unread).length}</span>
                        )}
                    </button>
                    <button
                        type="button"
                        className={`email-gmail-folder-item ${activeFolder === "starred" ? "email-gmail-folder-item-active" : ""}`}
                        onClick={() => setActiveFolder("starred")}
                    >
                        <div className="flex items-center gap-3">
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
                            </svg>
                            <span>Starred</span>
                        </div>
                    </button>
                    <button
                        type="button"
                        className={`email-gmail-folder-item ${activeFolder === "sent" ? "email-gmail-folder-item-active" : ""}`}
                        onClick={() => setActiveFolder("sent")}
                    >
                        <div className="flex items-center gap-3">
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <line x1="22" y1="2" x2="11" y2="13" />
                                <polygon points="22 2 15 22 11 13 2 9 22 2" />
                            </svg>
                            <span>Sent</span>
                        </div>
                    </button>
                    <button
                        type="button"
                        className={`email-gmail-folder-item ${activeFolder === "drafts" ? "email-gmail-folder-item-active" : ""}`}
                        onClick={() => setActiveFolder("drafts")}
                    >
                        <div className="flex items-center gap-3">
                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                                <polyline points="14 2 14 8 20 8" />
                                <line x1="16" y1="13" x2="8" y2="13" />
                                <line x1="16" y1="17" x2="8" y2="17" />
                                <polyline points="10 9 9 9 8 9" />
                            </svg>
                            <span>Drafts</span>
                        </div>
                    </button>
                </nav>
            </aside>

            {/* Main Area */}
            <main className="email-gmail-main">
                {!selectedId ? (
                    <>
                        {/* Inbox Top Bar */}
                        <div className="email-gmail-topbar">
                            <div className="email-gmail-actions-left">
                                <button type="button" className="email-gmail-checkbox" aria-label="Select all">
                                    <div className="w-2 h-2 rounded-sm bg-transparent" />
                                </button>
                                <button
                                    type="button"
                                    className="email-gmail-action-btn"
                                    onClick={onRefresh}
                                    title={messages.refresh}
                                >
                                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                        <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                                    </svg>
                                </button>
                                <button type="button" className="email-gmail-action-btn" title="Mark all read">
                                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                        <polyline points="20 6 9 17 4 12" />
                                    </svg>
                                </button>
                                <button type="button" className="email-gmail-action-btn" title="More">
                                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                        <circle cx="12" cy="12" r="1" />
                                        <circle cx="12" cy="5" r="1" />
                                        <circle cx="12" cy="19" r="1" />
                                    </svg>
                                </button>
                            </div>
                            <div className="email-gmail-actions-right">
                                <span>1-{threads.length} of {threads.length}</span>
                                <div className="flex gap-1">
                                    <button type="button" className="email-gmail-action-btn" disabled title="Newer">
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polyline points="15 18 9 12 15 6" />
                                        </svg>
                                    </button>
                                    <button type="button" className="email-gmail-action-btn" disabled title="Older">
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polyline points="9 18 15 12 9 6" />
                                        </svg>
                                    </button>
                                </div>
                            </div>
                        </div>

                        {/* Thread List */}
                        <div className="email-gmail-list">
                            <ThreadList
                                threads={threads}
                                selectedId={selectedId}
                                onSelect={onSelect}
                                loading={loading}
                                composeOpen={composeOpen}
                                variant="gmail"
                            />
                        </div>
                    </>
                ) : (
                    <div className="email-gmail-reader-shell">
                        <div className="flex flex-col min-h-0 flex-1">
                            {/* Reader Top Bar */}
                            <div className="email-gmail-topbar">
                                <div className="email-gmail-actions-left">
                                    <button
                                        type="button"
                                        className="email-gmail-action-btn"
                                        onClick={() => onSelect(null)}
                                        title="Back to Inbox"
                                    >
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <line x1="19" y1="12" x2="5" y2="12" />
                                            <polyline points="12 19 5 12 12 5" />
                                        </svg>
                                    </button>
                                    <button type="button" className="email-gmail-action-btn" title="Archive">
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polyline points="21 8 21 21 3 21 3 8" />
                                            <rect x="1" y="3" width="22" height="5" />
                                            <line x1="10" y1="12" x2="14" y2="12" />
                                        </svg>
                                    </button>
                                    <button type="button" className="email-gmail-action-btn" title="Delete">
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polyline points="3 6 5 6 21 6" />
                                            <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                                            <line x1="10" y1="11" x2="10" y2="17" />
                                            <line x1="14" y1="11" x2="14" y2="17" />
                                        </svg>
                                    </button>
                                    <button type="button" className="email-gmail-action-btn" title="Mark unread">
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z" />
                                            <polyline points="22,6 12,13 2,6" />
                                        </svg>
                                    </button>
                                </div>
                                <div className="email-gmail-actions-right">
                                    <span>1 of 1</span>
                                    <div className="flex gap-1">
                                        <button type="button" className="email-gmail-action-btn" disabled title="Newer">
                                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                                <polyline points="15 18 9 12 15 6" />
                                            </svg>
                                        </button>
                                        <button type="button" className="email-gmail-action-btn" disabled title="Older">
                                            <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                                <polyline points="9 18 15 12 9 6" />
                                            </svg>
                                        </button>
                                    </div>
                                </div>
                            </div>

                            {/* Reader Main Pane */}
                            <div className="email-gmail-reader">
                                <div className="email-gmail-subject-header">
                                    <h2 className="email-gmail-subject-title">{thread?.subject || ""}</h2>
                                    <button
                                        type="button"
                                        className="email-gmail-summarize-btn"
                                        onClick={() => dockAsk("email", messages.agentEmailTriagePrompt)}
                                    >
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
                                        </svg>
                                        <span>Summarize this email</span>
                                    </button>
                                </div>

                                <MessagePane
                                    thread={thread}
                                    loading={detailLoading}
                                />

                                {/* Bottom reply buttons */}
                                <div className="email-gmail-bottom-actions">
                                    <button
                                        type="button"
                                        className="email-gmail-bottom-btn"
                                        onClick={() => dockAsk("email", messages.dockDraftReplyPrompt)}
                                    >
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polyline points="9 17 4 12 9 7" />
                                            <path d="M20 18v-2a4 4 0 0 0-4-4H4" />
                                        </svg>
                                        <span>Reply</span>
                                    </button>
                                    <button
                                        type="button"
                                        className="email-gmail-bottom-btn"
                                        onClick={() => dockAsk("email", messages.dockDraftReplyPrompt)}
                                    >
                                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                            <polyline points="17 17 22 12 17 7" />
                                            <path d="M4 18v-2a4 4 0 0 1 4-4h14" />
                                        </svg>
                                        <span>Forward</span>
                                    </button>
                                </div>
                            </div>
                        </div>
                        {/* Right Gemini-style Agent Rail */}
                        <EmailAgentRail thread={thread} threads={threads} />
                    </div>
                )}
            </main>
        </div>
    );
}
