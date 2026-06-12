"use client";

import Link from "next/link";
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
                {thread.messages.map((m, idx) => (
                    <article
                        key={m.message_id}
                        className={`mb-5 max-w-prose rounded-xl px-4 py-3 text-sm leading-relaxed [overflow-wrap:anywhere] ${
                            idx === thread.messages.length - 1
                                ? "shinrai-email-message-latest"
                                : "shinrai-email-message"
                        }`}
                    >
                        <p className="mb-2 text-xs font-semibold text-[var(--color-muted)]">
                            {parseSenderName(m.from)}
                        </p>
                        <div className="whitespace-pre-wrap">{m.body_text || m.subject}</div>
                    </article>
                ))}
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
