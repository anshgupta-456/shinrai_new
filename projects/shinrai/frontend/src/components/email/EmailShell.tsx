"use client";

import Link from "next/link";
import { useApp } from "@/lib/app-context";
import type { InboxThreadDetail, InboxThreadSummary } from "@/lib/coreClient";

interface MessagePaneProps {
    thread: InboxThreadDetail | null;
    loading: boolean;
}

export function MessagePane({ thread, loading }: MessagePaneProps) {
    const { messages } = useApp();
    if (loading) {
        return (
            <div className="flex flex-1 items-center justify-center p-6 text-sm text-[var(--color-muted)]">
                …
            </div>
        );
    }
    if (!thread) {
        return (
            <div className="flex flex-1 items-center justify-center p-6 text-sm text-[var(--color-muted)]">
                {messages.selectThread}
            </div>
        );
    }
    const last = thread.messages.at(-1);
    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <header className="border-b border-[var(--line)] px-4 py-3">
                <h2 className="font-display text-lg font-semibold">{thread.subject}</h2>
                {last && (
                    <p className="mt-1 text-xs text-[var(--color-muted)]">
                        {last.from} · {new Date(last.date).toLocaleString()}
                    </p>
                )}
            </header>
            <div className="flex-1 overflow-y-auto p-4">
                {thread.messages.map((m) => (
                    <article key={m.message_id} className="mb-6 whitespace-pre-wrap text-sm leading-relaxed">
                        <p className="mb-1 text-xs font-medium text-[var(--color-muted)]">{m.from}</p>
                        <div>{m.body_text || m.subject}</div>
                    </article>
                ))}
            </div>
            <footer className="border-t border-[var(--line)] p-3">
                <Link href="/assistant" className="shinrai-btn shinrai-btn-primary text-sm">
                    {messages.openInAssistant}
                </Link>
            </footer>
        </div>
    );
}

interface ThreadListProps {
    threads: InboxThreadSummary[];
    selectedId: string | null;
    onSelect: (id: string) => void;
    loading: boolean;
}

export function ThreadList({ threads, selectedId, onSelect, loading }: ThreadListProps) {
    const { messages } = useApp();
    if (loading) {
        return <div className="p-4 text-sm text-[var(--color-muted)]">…</div>;
    }
    if (threads.length === 0) {
        return <div className="p-4 text-sm text-[var(--color-muted)]">{messages.connectGoogleCta}</div>;
    }
    return (
        <ul className="overflow-y-auto">
            {threads.map((t) => (
                <li key={t.thread_id}>
                    <button
                        type="button"
                        onClick={() => onSelect(t.thread_id)}
                        className={`w-full border-b border-[var(--line)] px-3 py-3 text-left text-sm transition hover:bg-[var(--bg)] ${
                            selectedId === t.thread_id ? "bg-[var(--bg)]" : ""
                        }`}
                    >
                        <div className="flex items-center gap-2">
                            {t.unread && (
                                <span className="h-2 w-2 shrink-0 rounded-full bg-[var(--accent)]" />
                            )}
                            <span className="truncate font-medium">{t.from || t.subject}</span>
                        </div>
                        <p className="truncate text-xs text-[var(--color-muted)]">{t.subject}</p>
                        <p className="mt-0.5 truncate text-xs text-[var(--color-muted)]">{t.snippet}</p>
                    </button>
                </li>
            ))}
        </ul>
    );
}

interface EmailShellProps {
    threads: InboxThreadSummary[];
    thread: InboxThreadDetail | null;
    selectedId: string | null;
    onSelect: (id: string) => void;
    onRefresh: () => void;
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
    loading,
    detailLoading,
    connected,
}: EmailShellProps) {
    const { messages } = useApp();
    const folders = [
        { id: "inbox", label: messages.inboxFolder, active: true },
        { id: "sent", label: messages.sentFolder, active: false },
        { id: "drafts", label: messages.draftsFolder, active: false },
    ];

    if (!connected) {
        return (
            <div className="p-8 text-center">
                <p className="text-sm text-[var(--color-muted)]">{messages.connectGoogleCta}</p>
                <Link href="/settings" className="shinrai-btn shinrai-btn-primary mt-4 inline-flex">
                    {messages.settings}
                </Link>
            </div>
        );
    }

    return (
        <div className="flex h-[calc(100vh-3.5rem)] flex-col md:flex-row">
            <aside className="hidden w-40 shrink-0 border-r border-[var(--line)] p-3 md:block">
                <nav className="space-y-1 text-sm">
                    {folders.map((f) => (
                        <div
                            key={f.id}
                            className={`rounded-lg px-2 py-1.5 ${f.active ? "bg-[var(--accent)]/10 font-medium" : "text-[var(--color-muted)]"}`}
                        >
                            {f.label}
                        </div>
                    ))}
                </nav>
            </aside>
            <section className="flex w-full min-w-0 flex-col border-r border-[var(--line)] md:w-72 lg:w-80">
                <div className="flex items-center justify-between border-b border-[var(--line)] px-3 py-2">
                    <span className="text-xs font-medium text-[var(--color-muted)]">{messages.needsYou}</span>
                    <div className="flex gap-2">
                        <button type="button" className="shinrai-btn shinrai-btn-ghost text-xs" onClick={onRefresh}>
                            {messages.refresh}
                        </button>
                        <Link href="/assistant" className="shinrai-btn shinrai-btn-primary text-xs">
                            {messages.compose}
                        </Link>
                    </div>
                </div>
                <ThreadList
                    threads={threads}
                    selectedId={selectedId}
                    onSelect={onSelect}
                    loading={loading}
                />
            </section>
            <section className="hidden min-w-0 flex-1 md:flex">
                <MessagePane thread={thread} loading={detailLoading} />
            </section>
        </div>
    );
}
