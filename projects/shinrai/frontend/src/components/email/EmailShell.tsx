"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { EmailAiOverview } from "@/components/email/EmailAiOverview";
import { dockAsk } from "@/components/dock/AssistantDock";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { NavIconEmail } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import { formatInboxDate, formatFileSize, parseSenderName, senderInitial } from "@/lib/emailFormat";
import type { InboxAttachment, InboxThreadDetail, InboxThreadOverview, InboxThreadSummary } from "@/lib/coreClient";
import type { ComposeSeed } from "@/components/email/ComposeModal";
import {
    WorkspacePrimaryBtn,
    WorkspaceShell,
    WorkspaceTopbar,
} from "@/components/shell/WorkspaceShell";

/**
 * CSP injected into the sandboxed email HTML iframe.
 * Scripts are blocked by sandbox (no allow-scripts) + regex strip; this CSP
 * governs passive resources. Two variants:
 * - LOCAL: default, blocks all remote http/https — only data:/blob: resources
 *   render. Prevents tracking-pixel egress until the user explicitly opts in.
 * - REMOTE: allows https: passive resources (images, fonts, linked CSS)
 *   after the user clicks "Load remote content" for a specific message.
 */
const EMAIL_CSP_LOCAL = [
    "default-src 'none'",
    "style-src 'unsafe-inline'",
    "style-src-elem 'unsafe-inline'",
    "img-src data: blob:",
    "font-src data:",
    "media-src data: blob:",
].join("; ");

const EMAIL_CSP_REMOTE = [
    "default-src 'none'",
    "style-src 'unsafe-inline' https:",
    "style-src-elem 'unsafe-inline' https:",
    "img-src data: blob: https:",
    "font-src data: https:",
    "media-src data: blob: https:",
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

function hasRemoteResources(html: string): boolean {
    return (
        /(?:src|href|background)\s*=\s*["']https?:\/\//i.test(html) ||
        /url\s*\(\s*["']?https?:\/\//i.test(html)
    );
}

function buildEmailSrcDoc(rawHtml: string, _isDark: boolean, allowRemote = false): string {
    // Marketing HTML is authored for light backgrounds — always use a light canvas
    // inside our chrome (Gmail / Apple Mail pattern; dark chrome, faithful HTML).
    const pageBg = "#ffffff";
    const reset =
        "html,body{margin:0;padding:0;width:100%!important;max-width:100%!important;height:auto;min-height:100%;background:" +
        pageBg +
        ";overflow-x:hidden!important;overflow-y:visible;}";
    const responsive =
        "*,*::before,*::after{box-sizing:border-box;}img,video,iframe,svg{max-width:100%!important;height:auto!important;}table{max-width:100%!important;}td,th{max-width:100%!important;word-wrap:break-word;overflow-wrap:anywhere;}@media only screen and (max-width:620px){table,tbody,tr,td,div{width:100%!important;max-width:100%!important;min-width:0!important;}}";
    const skin = `${reset}body{font-family:system-ui,sans-serif;line-height:1.5;color:#1c1917;}a{color:#c45c3e;}`;
    const stripped = rawHtml
        .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
        .replace(/\son\w+\s*=\s*["'][^"']*["']/gi, "")
        .replace(/\sjavascript:/gi, " ")
        .replace(/\bhttp:\/\//gi, "https://");
    const csp = allowRemote ? EMAIL_CSP_REMOTE : EMAIL_CSP_LOCAL;
    return `<meta http-equiv="Content-Security-Policy" content="${csp}"><base target="_blank" rel="noopener noreferrer"><style>${skin}${responsive}</style>${stripped}`;
}

function readerIframeMinHeight(): number {
    if (typeof window === "undefined") return 280;
    return Math.max(Math.floor(window.innerHeight * 0.35), 200);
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

function forwardSubject(subject: string): string {
    const s = subject.trim();
    if (/^(fwd|fw):/i.test(s)) return s;
    return `Fwd: ${s}`;
}

function buildForwardBody(thread: InboxThreadDetail): string {
    return thread.messages
        .map((m) => {
            const header =
                `---------- Forwarded message ---------\n` +
                `From: ${m.from}\n` +
                `Date: ${m.date}\n` +
                `Subject: ${m.subject}\n` +
                `To: ${m.to}\n\n`;
            return header + (m.body_text || "").trim();
        })
        .join("\n\n");
}

function formatPlainBody(text: string): string {
    const decoded = decodeHtmlEntities(text);
    return decoded
        .replace(/\r\n/g, "\n")
        .replace(/[ \t]+\n/g, "\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
}

function measureIframeContent(iframe: HTMLIFrameElement): number {
    try {
        const doc = iframe.contentDocument;
        if (!doc?.body) return readerIframeMinHeight();
        return Math.ceil(
            Math.max(
                doc.documentElement?.scrollHeight ?? 0,
                doc.body.scrollHeight,
                doc.body.offsetHeight,
                80,
            ),
        );
    } catch {
        return readerIframeMinHeight();
    }
}

function EmailHtmlFrame({
    srcDoc,
    title,
    fillViewport = false,
}: {
    srcDoc: string;
    title: string;
    /** Solo-thread last message: grow with the reader scroll lane. */
    fillViewport?: boolean;
}) {
    const ref = useRef<HTMLIFrameElement>(null);
    const hostRef = useRef<HTMLDivElement | null>(null);

    const resize = useCallback(() => {
        const iframe = ref.current;
        const host = hostRef.current ?? iframe?.parentElement;
        if (!iframe) return;

        const contentH = measureIframeContent(iframe);
        const minH = readerIframeMinHeight();

        if (fillViewport && host) {
            const hostHeight = host.clientHeight;
            const height =
                hostHeight > 0 ? Math.max(hostHeight, minH, contentH) : Math.max(minH, contentH);
            iframe.style.height = `${height}px`;
        } else {
            const cap = Math.min(
                typeof window !== "undefined" ? window.innerHeight * 0.58 : 560,
                640,
            );
            const height = Math.min(Math.max(contentH, minH), cap);
            iframe.style.height = `${height}px`;
        }
        iframe.style.width = "100%";
        iframe.style.maxWidth = "100%";
    }, [fillViewport]);

    useEffect(() => {
        const host = hostRef.current ?? ref.current?.parentElement;
        resize();
        const timers = [50, 200, 600].map((ms) => window.setTimeout(resize, ms));

        let ro: ResizeObserver | undefined;
        if (host && typeof ResizeObserver !== "undefined") {
            ro = new ResizeObserver(() => resize());
            ro.observe(host);
        }

        return () => {
            timers.forEach((t) => window.clearTimeout(t));
            ro?.disconnect();
        };
    }, [srcDoc, resize]);

    return (
        <div ref={hostRef} className="email-gmail-html-host-inner">
            <iframe
                ref={ref}
                title={title}
                sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
                srcDoc={srcDoc}
                className="email-html-frame"
                scrolling="auto"
                onLoad={resize}
            />
        </div>
    );
}

interface MessagePaneProps {
    thread: InboxThreadDetail | null;
    loading: boolean;
    error?: string | null;
    onRetry?: () => void;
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

export function MessagePane({ thread, loading, error, onRetry }: MessagePaneProps) {
    const { messages, locale, theme } = useApp();
    const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());
    const [remoteAllowedIds, setRemoteAllowedIds] = useState<Set<string>>(new Set());

    useEffect(() => {
        if (!thread?.messages.length) {
            setExpandedIds(new Set());
            setRemoteAllowedIds(new Set());
            return;
        }
        const last = thread.messages[thread.messages.length - 1];
        setExpandedIds(new Set([last.message_id]));
        setRemoteAllowedIds(new Set());
    }, [thread?.thread_id]);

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
    if (!thread && error) {
        return (
            <EmptyState
                className="flex-1"
                icon={<NavIconEmail className="h-7 w-7" />}
                title={error}
                description={messages.emailSelectHint}
                action={
                    onRetry ? (
                        <button type="button" className="shinrai-btn shinrai-btn-primary" onClick={onRetry}>
                            {messages.retryAnswer}
                        </button>
                    ) : undefined
                }
            />
        );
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

    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const isDark = resolvedThemeDark(theme);
    const multiMessage = thread.messages.length > 1;
    const lastId = thread.messages[thread.messages.length - 1]?.message_id ?? "";

    const toggleExpanded = (messageId: string) => {
        setExpandedIds((prev) => {
            if (prev.has(messageId)) {
                return new Set([lastId]);
            }
            return new Set([messageId]);
        });
    };

    const selectMessage = (messageId: string) => {
        setExpandedIds(new Set([messageId]));
    };

    return (
        <div
            className={
                multiMessage ? "email-gmail-messages email-gmail-messages--thread" : "email-gmail-messages email-gmail-messages--solo"
            }
        >
            {thread.messages.map((m) => {
                const htmlSource =
                    m.body_html || (looksLikeHtmlBody(m.body_text || "") ? m.body_text : "");
                const hasRich = !!htmlSource;
                const showRich = hasRich;
                const noticeInPlain = isHtmlOnlyNotice(m.body_text || "");
                const noticeInHtml = hasRich && isHtmlOnlyNotice(m.body_html || "");
                const expanded = expandedIds.has(m.message_id);
                const isLast = m.message_id === lastId;
                const snippet = (m.body_text || "").replace(/\s+/g, " ").trim().slice(0, 120);
                const attachments = m.attachments ?? [];
                const hasRemote = hasRich && hasRemoteResources(htmlSource);
                const remoteAllowed = remoteAllowedIds.has(m.message_id);

                return (
                    <article
                        key={m.message_id}
                        className={`email-gmail-message-item ${expanded ? "email-gmail-message-expanded" : "email-gmail-message-collapsed"}`}
                    >
                        <header
                            className="email-gmail-message-header"
                            onClick={() => multiMessage && !expanded && selectMessage(m.message_id)}
                            role={multiMessage && !expanded ? "button" : undefined}
                            tabIndex={multiMessage && !expanded ? 0 : undefined}
                            onKeyDown={(e) => {
                                if (
                                    multiMessage &&
                                    !expanded &&
                                    (e.key === "Enter" || e.key === " ")
                                ) {
                                    e.preventDefault();
                                    selectMessage(m.message_id);
                                }
                            }}
                        >
                            <div className="email-gmail-message-avatar" aria-hidden="true">
                                {senderInitial(m.from)}
                            </div>
                            <div className="email-gmail-message-meta min-w-0">
                                <div className="email-gmail-message-topline">
                                    <span className="email-gmail-message-from">
                                        {parseSenderName(m.from)}
                                    </span>
                                    <time
                                        className="email-gmail-message-date"
                                        dateTime={m.date}
                                    >
                                        {new Date(m.date).toLocaleString(loc, {
                                            dateStyle: expanded ? "medium" : "short",
                                            timeStyle: "short",
                                        })}
                                    </time>
                                </div>
                                {expanded && m.to && (
                                    <div className="email-gmail-message-to-line">to {m.to}</div>
                                )}
                                {!expanded && snippet && (
                                    <p className="email-gmail-message-snippet">{snippet}</p>
                                )}
                            </div>
                            <div className="email-gmail-message-toolbar">
                                {thread.messages.length > 1 && (
                                    <button
                                        type="button"
                                        className="email-gmail-action-btn"
                                        aria-label={expanded ? messages.collapse : messages.expand}
                                        aria-expanded={expanded}
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            toggleExpanded(m.message_id);
                                        }}
                                    >
                                        <svg
                                            className={`h-4 w-4 transition-transform ${expanded ? "rotate-180" : ""}`}
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="2"
                                        >
                                            <polyline points="6 9 12 15 18 9" />
                                        </svg>
                                    </button>
                                )}
                            </div>
                        </header>

                        {expanded && attachments.length > 0 && (
                            <div className="email-gmail-attachments" aria-label={messages.attachments}>
                                {attachments.map((att: InboxAttachment) => (
                                    <div
                                        key={att.attachment_id}
                                        className="email-gmail-attachment-chip"
                                        title={att.filename}
                                    >
                                        <svg
                                            className="h-4 w-4 shrink-0 text-[var(--color-muted)]"
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="2"
                                            aria-hidden
                                        >
                                            <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
                                        </svg>
                                        <span>{att.filename}</span>
                                        {att.size > 0 && (
                                            <span className="email-gmail-attachment-meta">
                                                {formatFileSize(att.size)}
                                            </span>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}

                        {expanded && (
                        <div
                            className={
                                showRich
                                    ? "email-gmail-message-body email-gmail-message-body--rich"
                                    : "email-gmail-message-body"
                            }
                        >
                            {(noticeInPlain || noticeInHtml) && (
                                <div className="email-gmail-html-notice">
                                    {messages.emailHtmlOnlyNotice}
                                </div>
                            )}
                            {hasRemote && !remoteAllowed && (
                                <div className="email-remote-content-bar">
                                    <svg className="email-remote-content-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
                                        <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
                                        <path d="M7 11V7a5 5 0 0 1 10 0v4" />
                                    </svg>
                                    <span>{messages.emailRemoteBlocked}</span>
                                    <button
                                        type="button"
                                        onClick={() =>
                                            setRemoteAllowedIds((prev) => new Set([...prev, m.message_id]))
                                        }
                                    >
                                        {messages.emailLoadRemote}
                                    </button>
                                </div>
                            )}
                            {showRich ? (
                                <div
                                    className="email-gmail-html-host"
                                    data-theme={isDark ? "dark" : "light"}
                                >
                                    <EmailHtmlFrame
                                        title={`email-${m.message_id}`}
                                        srcDoc={buildEmailSrcDoc(htmlSource, isDark, remoteAllowed)}
                                        fillViewport={!multiMessage || expanded}
                                    />
                                </div>
                            ) : (
                                <div className="email-gmail-message-body-plain">
                                    {formatPlainBody(m.body_text || m.subject)}
                                </div>
                            )}
                        </div>
                        )}
                    </article>
                );
            })}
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
    query: string;
    onQueryChange: (q: string) => void;
}

export function ThreadList({
    threads,
    selectedId,
    onSelect,
    loading,
    composeOpen = false,
    variant = "compact",
    query,
    onQueryChange,
}: ThreadListProps) {
    const { messages, locale } = useApp();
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
                    onChange={(e) => onQueryChange(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Escape") {
                            e.preventDefault();
                            onQueryChange("");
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
                                            </span>
                                            {row.triage?.urgency === "urgent" && (
                                                <span className={`email-triage-pill email-triage-pill--urgent email-thread-gmail-urgent`}>
                                                    {triageUrgencyLabel("urgent", locale)}
                                                </span>
                                            )}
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

interface EmailShellProps {
    threads: InboxThreadSummary[];
    thread: InboxThreadDetail | null;
    selectedId: string | null;
    onSelect: (id: string | null) => void;
    onRefresh: () => void;
    onCompose: () => void;
    onForward: (seed: ComposeSeed) => void;
    onArchiveThread: (threadId: string) => Promise<void>;
    onTrashThread: (threadId: string) => Promise<void>;
    onMarkThreadRead: (threadId: string) => Promise<void>;
    onMarkThreadUnread: (threadId: string) => Promise<void>;
    onSummarizeThread: (threadId: string) => Promise<InboxThreadOverview>;
    loading: boolean;
    detailLoading: boolean;
    detailError?: string | null;
    onRetryThread?: () => void;
    connected: boolean;
    composeOpen?: boolean;
}

function ListTopbar({ onRefresh }: { onRefresh: () => void }) {
    const { messages } = useApp();
    return (
        <WorkspaceTopbar
            left={
                <button
                    type="button"
                    className="email-gmail-action-btn"
                    onClick={onRefresh}
                    title={messages.refresh}
                    aria-label={messages.refresh}
                >
                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                    </svg>
                </button>
            }
        />
    );
}

function ReaderToolbar({
    currentIndex,
    total,
    unread,
    busy,
    onBack,
    onRefresh,
    onPrev,
    onNext,
    onArchive,
    onTrash,
    onToggleRead,
}: {
    currentIndex: number;
    total: number;
    unread: boolean;
    busy: boolean;
    onBack: () => void;
    onRefresh: () => void;
    onPrev: () => void;
    onNext: () => void;
    onArchive: () => void;
    onTrash: () => void;
    onToggleRead: () => void;
}) {
    const { messages } = useApp();
    const pos = currentIndex >= 0 ? currentIndex + 1 : 0;

    return (
        <WorkspaceTopbar className="email-gmail-reader-toolbar"
            left={
                <>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        onClick={onBack}
                        title={messages.backToInbox}
                        aria-label={messages.backToInbox}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <line x1="19" y1="12" x2="5" y2="12" />
                            <polyline points="12 19 5 12 12 5" />
                        </svg>
                    </button>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        disabled={busy}
                        onClick={onArchive}
                        title={messages.emailArchive}
                        aria-label={messages.emailArchive}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <polyline points="21 8 12 13 3 8" />
                            <rect x="3" y="4" width="18" height="4" rx="1" />
                        </svg>
                    </button>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        disabled={busy}
                        onClick={onTrash}
                        title={messages.emailDelete}
                        aria-label={messages.emailDelete}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <polyline points="3 6 5 6 21 6" />
                            <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
                            <path d="M10 11v6M14 11v6" />
                            <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
                        </svg>
                    </button>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        disabled={busy}
                        onClick={onToggleRead}
                        title={unread ? messages.emailMarkRead : messages.emailMarkUnread}
                        aria-label={unread ? messages.emailMarkRead : messages.emailMarkUnread}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            {unread ? (
                                <path d="M22 12h-6l-2 3-2-3H2" />
                            ) : (
                                <>
                                    <path d="M4 4h16v12H4z" />
                                    <path d="m22 6-10 7L2 6" />
                                </>
                            )}
                        </svg>
                    </button>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        onClick={onRefresh}
                        title={messages.refresh}
                        aria-label={messages.refresh}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                        </svg>
                    </button>
                </>
            }
            right={
                <div className="email-gmail-pagination">
                    <span className="email-gmail-pagination-label">
                        {pos} of {total}
                    </span>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        disabled={currentIndex <= 0}
                        onClick={onPrev}
                        aria-label={messages.previous}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <polyline points="15 18 9 12 15 6" />
                        </svg>
                    </button>
                    <button
                        type="button"
                        className="email-gmail-action-btn"
                        disabled={currentIndex < 0 || currentIndex >= total - 1}
                        onClick={onNext}
                        aria-label={messages.next}
                    >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <polyline points="9 18 15 12 9 6" />
                        </svg>
                    </button>
                </div>
            }
        />
    );
}

export function EmailShell({
    threads,
    thread,
    selectedId,
    onSelect,
    onRefresh,
    onCompose,
    onForward,
    onArchiveThread,
    onTrashThread,
    onMarkThreadRead,
    onMarkThreadUnread,
    onSummarizeThread,
    loading,
    detailLoading,
    detailError,
    onRetryThread,
    connected,
    composeOpen = false,
}: EmailShellProps) {
    const { messages, locale } = useApp();
    const [inboxQuery, setInboxQuery] = useState("");
    const [toolbarBusy, setToolbarBusy] = useState(false);
    const [overview, setOverview] = useState<InboxThreadOverview | null>(null);
    const [overviewExpanded, setOverviewExpanded] = useState(false);
    const [summarizeLoading, setSummarizeLoading] = useState(false);
    const [summarizeError, setSummarizeError] = useState<string | null>(null);

    useEffect(() => {
        setOverview(thread?.overview ?? null);
        setOverviewExpanded(!!thread?.overview);
        setSummarizeError(null);
        setSummarizeLoading(false);
    }, [thread?.thread_id, thread?.overview]);

    const filteredThreads = useMemo(
        () => threads.filter((t) => threadMatchesQuery(t, inboxQuery, locale)),
        [threads, inboxQuery, locale],
    );

    const currentIndex = selectedId
        ? filteredThreads.findIndex((t) => t.thread_id === selectedId)
        : -1;

    const selectedSummary =
        selectedId ? threads.find((t) => t.thread_id === selectedId) : undefined;

    const navigateAfterRemove = useCallback(
        (removedId: string) => {
            const idx = filteredThreads.findIndex((t) => t.thread_id === removedId);
            if (idx < 0) {
                onSelect(null);
                return;
            }
            const remaining = filteredThreads.filter((t) => t.thread_id !== removedId);
            if (remaining.length === 0) {
                onSelect(null);
                return;
            }
            const next = remaining[Math.min(idx, remaining.length - 1)];
            onSelect(next.thread_id);
        },
        [filteredThreads, onSelect],
    );

    const runToolbarAction = useCallback(
        async (fn: () => Promise<void>, removed = false) => {
            if (!selectedId || toolbarBusy) return;
            setToolbarBusy(true);
            try {
                await fn();
                if (removed) navigateAfterRemove(selectedId);
                onRefresh();
            } finally {
                setToolbarBusy(false);
            }
        },
        [selectedId, toolbarBusy, navigateAfterRemove, onRefresh],
    );

    const goPrev = () => {
        if (currentIndex > 0) onSelect(filteredThreads[currentIndex - 1].thread_id);
    };

    const goNext = () => {
        if (currentIndex >= 0 && currentIndex < filteredThreads.length - 1) {
            onSelect(filteredThreads[currentIndex + 1].thread_id);
        }
    };

    const handleReply = () => {
        if (!thread) return;
        const prompt =
            `Draft a polite reply to the email thread "${thread.subject}" using your email reply tool. ` +
            messages.dockDraftReplyPrompt;
        dockAsk("email", prompt);
    };

    const handleForward = () => {
        if (!thread) return;
        onForward({
            mode: "forward",
            subject: forwardSubject(thread.subject),
            body: buildForwardBody(thread),
        });
    };

    const handleSummarize = () => {
        if (!selectedId || summarizeLoading) return;
        setSummarizeLoading(true);
        setSummarizeError(null);
        setOverviewExpanded(true);
        void onSummarizeThread(selectedId)
            .then((o) => setOverview(o))
            .catch(() => setSummarizeError(messages.emailOverviewFailed))
            .finally(() => setSummarizeLoading(false));
    };

    if (!connected) {
        return (
            <GoogleConnectPanel description={messages.connectGoogleCta} variant="page" />
        );
    }

    const folderSidebar = (
        <>
            <WorkspacePrimaryBtn onClick={onCompose}>
                <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M12 20h9M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
                </svg>
                <span>{messages.compose}</span>
            </WorkspacePrimaryBtn>
            <nav className="workspace-folder-list" aria-label={messages.inboxFolder}>
                <button type="button" className="workspace-folder-item workspace-folder-item-active">
                    <div className="flex items-center gap-3">
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <rect x="3" y="4" width="18" height="16" rx="2" />
                            <path d="m3 8 9 6 9-6" />
                        </svg>
                        <span>{messages.inboxFolder}</span>
                    </div>
                    {threads.filter((t) => t.unread).length > 0 && (
                        <span className="text-xs font-semibold">{threads.filter((t) => t.unread).length}</span>
                    )}
                </button>
            </nav>
        </>
    );

    return (
        <WorkspaceShell sidebar={folderSidebar} className="email-gmail-shell">
            {!selectedId ? (
                <>
                    <ListTopbar onRefresh={onRefresh} />
                    <div className="email-gmail-list min-h-0 flex-1">
                        <ThreadList
                            threads={threads}
                            selectedId={selectedId}
                            onSelect={onSelect}
                            loading={loading}
                            composeOpen={composeOpen}
                            variant="gmail"
                            query={inboxQuery}
                            onQueryChange={setInboxQuery}
                        />
                    </div>
                </>
            ) : (
                <div className="email-gmail-reader-shell min-h-0 flex-1">
                    <div className="email-gmail-list-pane">
                        <ListTopbar onRefresh={onRefresh} />
                        <ThreadList
                            threads={threads}
                            selectedId={selectedId}
                            onSelect={onSelect}
                            loading={loading}
                            composeOpen={composeOpen}
                            variant="gmail"
                            query={inboxQuery}
                            onQueryChange={setInboxQuery}
                        />
                    </div>
                    <div className="email-gmail-reader-column">
                        <div className="email-gmail-reader-sticky-top">
                            <ReaderToolbar
                                currentIndex={currentIndex}
                                total={filteredThreads.length}
                                unread={selectedSummary?.unread ?? false}
                                busy={toolbarBusy}
                                onBack={() => onSelect(null)}
                                onRefresh={onRefresh}
                                onPrev={goPrev}
                                onNext={goNext}
                                onArchive={() =>
                                    runToolbarAction(() => onArchiveThread(selectedId!), true)
                                }
                                onTrash={() =>
                                    runToolbarAction(() => onTrashThread(selectedId!), true)
                                }
                                onToggleRead={() =>
                                    runToolbarAction(() =>
                                        selectedSummary?.unread
                                            ? onMarkThreadRead(selectedId!)
                                            : onMarkThreadUnread(selectedId!),
                                    )
                                }
                            />
                            {thread && (
                                <div className="email-gmail-subject-bar">
                                    <h1 className="email-gmail-thread-subject">{thread.subject}</h1>
                                    <EmailAiOverview
                                        overview={overview}
                                        loading={summarizeLoading}
                                        error={summarizeError}
                                        expanded={overviewExpanded}
                                        onToggleExpanded={() => setOverviewExpanded((v) => !v)}
                                        onSummarize={handleSummarize}
                                    />
                                </div>
                            )}
                        </div>
                        <div className="email-gmail-thread-scroll">
                            <MessagePane
                                thread={thread}
                                loading={detailLoading}
                                error={detailError}
                                onRetry={onRetryThread}
                            />
                        </div>
                        {thread && (
                            <div className="email-gmail-bottom-actions email-gmail-bottom-actions--pinned">
                                <button
                                    type="button"
                                    className="email-gmail-bottom-btn"
                                    onClick={handleReply}
                                >
                                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                        <polyline points="9 17 4 12 9 7" />
                                        <path d="M20 18v-2a4 4 0 0 0-4-4H4" />
                                    </svg>
                                    <span>{messages.dockDraftReply}</span>
                                </button>
                                <button
                                    type="button"
                                    className="email-gmail-bottom-btn"
                                    onClick={handleForward}
                                >
                                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                        <polyline points="17 17 22 12 17 7" />
                                        <path d="M4 18v-2a4 4 0 0 1 4-4h14" />
                                    </svg>
                                    <span>{messages.emailForward}</span>
                                </button>
                            </div>
                        )}
                    </div>
                </div>
            )}
        </WorkspaceShell>
    );
}
