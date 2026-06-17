"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { dockAsk } from "@/components/dock/AssistantDock";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { NavIconEmail } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import { formatInboxDate, formatFileSize, parseSenderName, senderInitial } from "@/lib/emailFormat";
import type { InboxAttachment, InboxThreadDetail, InboxThreadSummary } from "@/lib/coreClient";
import {
    WorkspacePrimaryBtn,
    WorkspaceShell,
    WorkspaceTopbar,
} from "@/components/shell/WorkspaceShell";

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
    const pageBg = isDark ? "#1f1c19" : "#ffffff";
    const reset =
        "html,body{margin:0;padding:0;width:100%!important;max-width:100%!important;height:auto;min-height:100%;background:" +
        pageBg +
        ";overflow-x:hidden!important;overflow-y:visible;}";
    const responsive =
        "*,*::before,*::after{box-sizing:border-box;}img,video,iframe,svg{max-width:100%!important;height:auto!important;}table{max-width:100%!important;}td,th{max-width:100%!important;word-wrap:break-word;overflow-wrap:anywhere;}@media only screen and (max-width:620px){table,tbody,tr,td,div{width:100%!important;max-width:100%!important;min-width:0!important;}}";
    const skin = isDark
        ? `${reset}body{font-family:system-ui,sans-serif;line-height:1.5;color:#f5f0e8;}a{color:#e8a878;}`
        : `${reset}body{font-family:system-ui,sans-serif;line-height:1.5;color:#1c1917;}a{color:#c45c3e;}`;
    const stripped = rawHtml
        .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
        .replace(/\son\w+\s*=\s*["'][^"']*["']/gi, "")
        .replace(/\sjavascript:/gi, " ")
        .replace(/\bhttp:\/\//gi, "https://");
    return `<meta http-equiv="Content-Security-Policy" content="${EMAIL_HTML_CSP}"><base target="_blank" rel="noopener noreferrer"><style>${skin}${responsive}</style>${stripped}`;
}

function measureEmailDocHeight(doc: Document): number {
    const body = doc.body;
    const html = doc.documentElement;
    let max = 0;
    const bump = (v: number) => {
        if (v > max) max = v;
    };
    bump(body.scrollHeight);
    bump(body.offsetHeight);
    bump(html.scrollHeight);
    bump(html.offsetHeight);
    bump(body.getBoundingClientRect().height);
    body.querySelectorAll("img, table, tr, div, section, center").forEach((el) => {
        bump(el.getBoundingClientRect().bottom);
    });
    body.querySelectorAll("img").forEach((img) => {
        const el = img as HTMLImageElement;
        if (el.naturalHeight > 0) {
            bump(el.offsetTop + el.naturalHeight);
        }
        bump(el.offsetTop + el.offsetHeight);
    });
    return Math.ceil(Math.min(Math.max(max, 48), 12000));
}

function readerIframeMinHeight(): number {
    if (typeof window === "undefined") return 480;
    return Math.max(Math.floor(window.innerHeight * 0.62), 360);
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

function EmailHtmlFrame({ srcDoc, title }: { srcDoc: string; title: string }) {
    const ref = useRef<HTMLIFrameElement>(null);
    const observerRef = useRef<ResizeObserver | null>(null);

    const resize = useCallback(() => {
        const iframe = ref.current;
        const doc = iframe?.contentDocument;
        if (!iframe || !doc?.body) return;

        const apply = () => {
            // Expand before measuring — a short iframe clips layout and under-reports height.
            iframe.style.width = "100%";
            iframe.style.maxWidth = "100%";
            iframe.style.height = "10000px";
            const contentHeight = measureEmailDocHeight(doc);
            const height = Math.max(contentHeight, readerIframeMinHeight());
            iframe.style.height = `${height}px`;
        };

        apply();

        doc.querySelectorAll("img").forEach((img) => {
            if (!img.complete) {
                img.addEventListener("load", apply, { once: true });
                img.addEventListener("error", apply, { once: true });
            }
        });

        if (typeof ResizeObserver !== "undefined") {
            observerRef.current?.disconnect();
            observerRef.current = new ResizeObserver(apply);
            observerRef.current.observe(doc.body);
        }
    }, []);

    useEffect(() => {
        observerRef.current?.disconnect();
        observerRef.current = null;
        resize();
        const timers = [50, 200, 600, 1500, 3000].map((ms) => window.setTimeout(resize, ms));
        return () => {
            timers.forEach((t) => window.clearTimeout(t));
            observerRef.current?.disconnect();
            observerRef.current = null;
        };
    }, [srcDoc, resize]);

    return (
        <iframe
            ref={ref}
            title={title}
            sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
            srcDoc={srcDoc}
            className="email-html-frame"
            scrolling="auto"
            onLoad={resize}
        />
    );
}

interface MessagePaneProps {
    thread: InboxThreadDetail | null;
    loading: boolean;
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

export function MessagePane({ thread, loading }: MessagePaneProps) {
    const { messages, locale, theme } = useApp();
    const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());

    useEffect(() => {
        if (!thread?.messages.length) {
            setExpandedIds(new Set());
            return;
        }
        const last = thread.messages[thread.messages.length - 1];
        setExpandedIds(new Set([last.message_id]));
    }, [thread?.thread_id, thread?.messages]);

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

    const toggleExpanded = (messageId: string) => {
        setExpandedIds((prev) => {
            const next = new Set(prev);
            if (next.has(messageId)) next.delete(messageId);
            else next.add(messageId);
            return next;
        });
    };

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

    const loc = locale === "ja" ? "ja-JP" : "en-US";
    const isDark = resolvedThemeDark(theme);
    const summarizeLabel = locale === "ja" ? "要約" : "Summarize";

    return (
        <div className="email-gmail-messages">
            {thread.messages.map((m) => {
                const htmlSource =
                    m.body_html || (looksLikeHtmlBody(m.body_text || "") ? m.body_text : "");
                const hasRich = !!htmlSource;
                const showRich = hasRich;
                const noticeInPlain = isHtmlOnlyNotice(m.body_text || "");
                const noticeInHtml = hasRich && isHtmlOnlyNotice(m.body_html || "");
                const expanded = expandedIds.has(m.message_id);
                const snippet = (m.body_text || "").replace(/\s+/g, " ").trim().slice(0, 120);
                const attachments = m.attachments ?? [];

                return (
                    <article
                        key={m.message_id}
                        className={`email-gmail-message-item ${expanded ? "" : "email-gmail-message-collapsed"}`}
                    >
                        <header
                            className="email-gmail-message-header"
                            onClick={() => !expanded && toggleExpanded(m.message_id)}
                            role={expanded ? undefined : "button"}
                            tabIndex={expanded ? undefined : 0}
                            onKeyDown={(e) => {
                                if (!expanded && (e.key === "Enter" || e.key === " ")) {
                                    e.preventDefault();
                                    toggleExpanded(m.message_id);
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
                                {expanded && (
                                    <button
                                        type="button"
                                        className="email-gmail-summarize-btn"
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            dockAsk("email", messages.dockSummarizeThreadPrompt);
                                        }}
                                        title={messages.dockSummarizeThread}
                                    >
                                        <svg
                                            className="h-3.5 w-3.5"
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            strokeWidth="2"
                                            aria-hidden
                                        >
                                            <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
                                        </svg>
                                        <span>{summarizeLabel}</span>
                                    </button>
                                )}
                                {thread.messages.length > 1 && (
                                    <button
                                        type="button"
                                        className="email-gmail-action-btn"
                                        aria-label={expanded ? "Collapse" : "Expand"}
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

                        {attachments.length > 0 && (
                            <div className="email-gmail-attachments" aria-label="Attachments">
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

                        <div
                            className={
                                showRich && expanded
                                    ? "email-gmail-message-body email-gmail-message-body--rich"
                                    : "email-gmail-message-body"
                            }
                        >
                            {(noticeInPlain || noticeInHtml) && expanded && (
                                <div className="email-gmail-html-notice">
                                    {messages.emailHtmlOnlyNotice}
                                </div>
                            )}
                            {showRich ? (
                                <div
                                    className="email-gmail-html-host"
                                    data-theme={isDark ? "dark" : "light"}
                                >
                                    <EmailHtmlFrame
                                        title={`email-${m.message_id}`}
                                        srcDoc={buildEmailSrcDoc(htmlSource, isDark)}
                                    />
                                </div>
                            ) : (
                                <div className="email-gmail-message-body-plain">
                                    {decodeHtmlEntities(m.body_text || m.subject)}
                                </div>
                            )}
                        </div>
                    </article>
                );
            })}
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

function InboxTopbar({
    threads,
    onRefresh,
    selectedId,
    onBack,
}: {
    threads: InboxThreadSummary[];
    onRefresh: () => void;
    selectedId: string | null;
    onBack?: () => void;
}) {
    const { messages } = useApp();
    return (
        <WorkspaceTopbar
            left={
                <>
                    {onBack && (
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
                    )}
                    {!selectedId && (
                        <button type="button" className="email-gmail-checkbox" aria-label="Select all">
                            <div className="w-2 h-2 rounded-sm bg-transparent" />
                        </button>
                    )}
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
                </>
            }
            right={
                <>
                    <span>
                        1-{threads.length} of {threads.length}
                    </span>
                </>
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
    loading,
    detailLoading,
    connected,
    composeOpen = false,
}: EmailShellProps) {
    const { messages } = useApp();
    const [activeFolder, setActiveFolder] = useState("inbox");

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
                <button
                    type="button"
                    className={`workspace-folder-item ${activeFolder === "inbox" ? "workspace-folder-item-active" : ""}`}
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
                    {threads.filter((t) => t.unread).length > 0 && (
                        <span className="text-xs font-semibold">{threads.filter((t) => t.unread).length}</span>
                    )}
                </button>
                <button
                    type="button"
                    className={`workspace-folder-item ${activeFolder === "starred" ? "workspace-folder-item-active" : ""}`}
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
                    className={`workspace-folder-item ${activeFolder === "sent" ? "workspace-folder-item-active" : ""}`}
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
                    className={`workspace-folder-item ${activeFolder === "drafts" ? "workspace-folder-item-active" : ""}`}
                    onClick={() => setActiveFolder("drafts")}
                >
                    <div className="flex items-center gap-3">
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                            <polyline points="14 2 14 8 20 8" />
                        </svg>
                        <span>Drafts</span>
                    </div>
                </button>
            </nav>
        </>
    );

    return (
        <WorkspaceShell sidebar={folderSidebar} className="email-gmail-shell">
            {!selectedId ? (
                <>
                    <InboxTopbar threads={threads} onRefresh={onRefresh} selectedId={null} />
                    <div className="email-gmail-list min-h-0 flex-1">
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
                <div className="email-gmail-reader-shell min-h-0 flex-1">
                    <div className="email-gmail-list-pane">
                        <InboxTopbar threads={threads} onRefresh={onRefresh} selectedId={selectedId} />
                        <ThreadList
                            threads={threads}
                            selectedId={selectedId}
                            onSelect={onSelect}
                            loading={loading}
                            composeOpen={composeOpen}
                            variant="gmail"
                        />
                    </div>
                    <div className="email-gmail-reader-column">
                        <InboxTopbar
                            threads={threads}
                            onRefresh={onRefresh}
                            selectedId={selectedId}
                            onBack={() => onSelect(null)}
                        />
                        <div className="email-gmail-thread-scroll">
                            <MessagePane thread={thread} loading={detailLoading} />
                        </div>
                    </div>
                </div>
            )}
        </WorkspaceShell>
    );
}
