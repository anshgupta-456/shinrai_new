"use client";

import Link from "next/link";
import { useState } from "react";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { dockAsk } from "@/components/dock/AssistantDock";
import { EmptyState } from "@/components/ui/EmptyState";
import { SkeletonThreadList } from "@/components/ui/Skeleton";
import { NavIconEmail } from "@/components/ui/NavIcons";
import { useApp } from "@/lib/app-context";
import { productPath } from "@/lib/product-routes";
import { formatInboxDate, parseSenderName, senderInitial } from "@/lib/emailFormat";
import type { InboxThreadDetail, InboxThreadSummary } from "@/lib/coreClient";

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
    const { messages, locale, product } = useApp();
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
    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            {onBack && (
                <div className="shinrai-pane-header flex items-center gap-2 px-3 py-2 md:hidden">
                    <button
                        type="button"
                        className="shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-sm"
                        onClick={onBack}
                    >
                        ← {messages.backToInbox}
                    </button>
                </div>
            )}
            <header className="shinrai-pane-header px-5 py-4">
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
            <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
                {thread.messages.map((m, idx) => {
                    const hasRich = !!m.body_html;
                    const currentMode = modeById[m.message_id] ?? (hasRich ? "rich" : "plain");
                    const showRich = hasRich && currentMode === "rich";
                    const noticeInPlain = isHtmlOnlyNotice(m.body_text || "");
                    const noticeInHtml = hasRich && isHtmlOnlyNotice(m.body_html || "");

                    return (
                        <article
                            key={m.message_id}
                            className={`mb-5 max-w-prose rounded-xl px-4 py-3 text-sm leading-relaxed [overflow-wrap:anywhere] ${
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
                                    // NO allow-same-origin: the frame is an opaque origin, so email HTML
                                    // can never reach the parent's storage/DOM. allow-popups lets links open.
                                    sandbox="allow-popups allow-popups-to-escape-sandbox"
                                    // Zero-egress on tenant mail (sacred invariant #4): a CSP meta blocks
                                    // ALL external resource loads — remote <img> tracking pixels, external
                                    // CSS, fonts, beacons — so merely viewing a stored email leaks nothing
                                    // to third parties. Inline (data:) images + inline styles still render.
                                    // The sandbox already neutralizes scripts; the regexes are belt-and-suspenders.
                                    srcDoc={(() => {
                                        const CSP =
                                            "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:;";
                                        const raw = m.body_html || "";
                                        const stripped = raw
                                            .replace(/<script[\s\S]*?>[\s\S]*?<\/script>/gi, "")
                                            .replace(/\son\w+\s*=\s*["'][^"']*["']/gi, "")
                                            .replace(/\sjavascript:/gi, " ");
                                        return `<meta http-equiv="Content-Security-Policy" content="${CSP}">${stripped}`;
                                    })()}
                                    className="email-html-frame w-full border-0"
                                    style={{
                                        minHeight: "480px",
                                        background: "white",
                                        color: "#111",
                                    }}
                                />
                            ) : (
                                <div className="whitespace-pre-wrap text-[var(--color-ink)]">
                                    {m.body_text || m.subject}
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
}

export function ThreadList({ threads, selectedId, onSelect, loading }: ThreadListProps) {
    const { messages, locale } = useApp();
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
        <ul className="min-h-0 flex-1 overflow-y-auto" role="list">
            {threads.map((t) => {
                const selected = selectedId === t.thread_id;
                const sender = parseSenderName(t.from);
                const subject = t.subject?.trim() || "—";
                const preview = t.snippet?.trim();
                return (
                    <li key={t.thread_id} role="listitem">
                        <button
                            type="button"
                            onClick={() => onSelect(t.thread_id)}
                            aria-current={selected ? "true" : undefined}
                            className={`email-thread-row ${selected ? "email-thread-row-selected" : ""} ${t.unread ? "email-thread-row-unread" : ""}`}
                        >
                            <span className="email-thread-avatar" aria-hidden="true">
                                {senderInitial(t.from)}
                            </span>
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

                                {/* Triage rail (P9·4): urgency pill + genius summary (language of the mail).
                                    Visual "what needs me" without claiming any action — still moat-gated for replies. */}
                                {(t as any).triage && (
                                    <div className="mt-1 flex items-center gap-2">
                                        <span
                                            className={`inline-block rounded px-1.5 py-px text-[10px] font-medium tracking-wide
                                                ${(t as any).triage.urgency === "urgent"
                                                    ? "bg-[var(--color-terracotta)]/15 text-[var(--color-terracotta)]"
                                                    : (t as any).triage.urgency === "low"
                                                    ? "bg-[color-mix(in_srgb,var(--color-ink)_8%,transparent)] text-[var(--color-muted)]"
                                                    : "bg-[color-mix(in_srgb,var(--color-gold)_15%,transparent)] text-[var(--color-ink)]"}`}
                                        >
                                            {(t as any).triage.urgency}
                                        </span>
                                        {(t as any).triage.summary && (
                                            <span className="email-thread-preview truncate text-[11px] opacity-80">
                                                {(t as any).triage.summary}
                                            </span>
                                        )}
                                    </div>
                                )}
                            </div>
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
}: EmailShellProps) {
    const { messages, product } = useApp();

    if (!connected) {
        return (
            <GoogleConnectPanel
                description={messages.connectGoogleCta}
                variant="page"
            />
        );
    }

    return (
        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
            <section
                className={`flex w-full min-w-0 flex-col border-r border-[var(--glass-border)] shinrai-pane md:w-80 lg:w-96 ${
                    selectedId ? "hidden md:flex" : "flex"
                }`}
            >
                <div className="shinrai-pane-header flex items-center justify-between px-3 py-2.5">
                    <span className="text-xs font-semibold uppercase tracking-wide text-[var(--color-muted)]">
                        {messages.inboxFolder}
                    </span>
                    <div className="flex gap-2">
                        <button type="button" className="shinrai-btn shinrai-btn-ghost px-2.5 py-1 text-xs" onClick={onRefresh}>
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
                />
            </section>
            <section
                className={`min-w-0 flex-1 shinrai-pane ${selectedId ? "flex" : "hidden md:flex"}`}
            >
                <MessagePane
                    thread={thread}
                    loading={detailLoading}
                    onBack={selectedId ? () => onSelect(null) : undefined}
                />
            </section>
        </div>
    );
}
