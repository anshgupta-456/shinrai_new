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
    const sender = thread?.messages.at(-1)?.from;
    const subject = thread?.subject?.trim();
    return (
        <aside className="email-agent-rail shinrai-pane" aria-label="SHINRAI email agent">
            <div className="email-agent-rail-header">
                <div>
                    <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[var(--accent)]">
                        SHINRAI
                    </p>
                    <h2 className="font-display text-base font-semibold">
                        {messages.agentEmailTriage}
                    </h2>
                </div>
                <span className="email-agent-orb" aria-hidden="true">
                    信
                </span>
            </div>
            <div className="email-agent-rail-body">
                {thread ? (
                    <div className="rounded-xl border border-[var(--line)] p-3 text-xs">
                        <p className="mb-1 font-semibold">{subject || messages.selectThread}</p>
                        {sender && (
                            <p className="truncate text-[var(--color-muted)]">
                                {parseSenderName(sender)}
                            </p>
                        )}
                    </div>
                ) : (
                    <p className="text-sm text-[var(--color-muted)]">
                        {threads.length} {messages.inboxFolder.toLocaleLowerCase()} · {messages.agentEmailStatus
                            .replace("{total}", String(threads.length))
                            .replace("{unread}", String(threads.filter((t) => t.unread).length))}
                    </p>
                )}
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary w-full justify-center text-sm"
                    onClick={() => dockAsk("email", messages.agentEmailCatchUpPrompt)}
                >
                    ✦ {messages.agentEmailCatchUp}
                </button>
                <button
                    type="button"
                    className="shinrai-btn w-full justify-center text-sm"
                    onClick={() => dockAsk("email", messages.agentEmailTriagePrompt)}
                >
                    ✦ {messages.agentEmailTriage}
                </button>
                <button
                    type="button"
                    className="shinrai-btn w-full justify-center text-sm"
                    onClick={() => dockAsk("email", messages.dockDraftReplyPrompt)}
                >
                    ✦ {messages.replyWithAI}
                </button>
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

    if (!connected) {
        return (
            <GoogleConnectPanel
                description={messages.connectGoogleCta}
                variant="page"
            />
        );
    }

    if (!selectedId) {
        return (
            <section className="email-gmail-inbox shinrai-pane">
                <div className="shinrai-pane-header flex items-center justify-between px-3 py-2.5">
                    <span className="text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                        {messages.inboxFolder}
                    </span>
                    <div className="flex gap-2">
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-xs"
                            onClick={onRefresh}
                        >
                            {messages.refresh}
                        </button>
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary px-2.5 py-1 text-xs"
                            onClick={onCompose}
                        >
                            {messages.compose}
                        </button>
                    </div>
                </div>
                <ThreadList
                    threads={threads}
                    selectedId={selectedId}
                    onSelect={onSelect}
                    loading={loading}
                    composeOpen={composeOpen}
                    variant="gmail"
                />
            </section>
        );
    }

    return (
        <div className="email-gmail-reader-shell">
            <section className="email-gmail-reader-main shinrai-pane">
                <MessagePane
                    thread={thread}
                    loading={detailLoading}
                    onBack={() => onSelect(null)}
                />
            </section>
            <EmailAgentRail thread={thread} threads={threads} />
        </div>
    );
}
