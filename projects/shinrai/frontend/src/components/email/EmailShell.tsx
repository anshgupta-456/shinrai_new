"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { GoogleConnectPanel } from "@/components/google/GoogleConnectPanel";
import { EmailAiOverview } from "@/components/email/EmailAiOverview";
import { useApp } from "@/lib/app-context";
import { bareAddress, replySubject } from "@/lib/emailFormat";
import type { InboxThreadDetail, InboxThreadOverview, InboxThreadSummary } from "@/lib/coreClient";
import type { ComposeSeed } from "@/components/email/ComposeModal";
import { WorkspaceShell } from "@/components/shell/WorkspaceShell";
import { FolderSidebar, type EmailFolderId } from "./FolderSidebar";
import { ListTopbar } from "./ListTopbar";
import { MessageThread } from "./MessageThread";
import { ReaderToolbar } from "./ReaderToolbar";
import { ThreadList } from "./ThreadList";
import { buildForwardBody, forwardSubject, threadMatchesQuery } from "./emailUtils";

export { ThreadList } from "./ThreadList";
export { MessageThread as MessagePane } from "./MessageThread";

export interface EmailShellProps {
    threads: InboxThreadSummary[];
    thread: InboxThreadDetail | null;
    selectedId: string | null;
    onSelect: (id: string | null) => void;
    onRefresh: () => void;
    onCompose: () => void;
    onForward: (seed: ComposeSeed) => void;
    /** Opens the compose form on a reply seed (the page's compose callback, as the email page's Reply does). */
    onReply: (seed: ComposeSeed) => void;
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
    activeFolder?: EmailFolderId;
    onFolderSelect?: (folder: EmailFolderId) => void;
}

export function EmailShell({
    threads,
    thread,
    selectedId,
    onSelect,
    onRefresh,
    onCompose,
    onForward,
    onReply,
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
    activeFolder = "inbox",
    onFolderSelect,
}: EmailShellProps) {
    const { messages, locale, product } = useApp();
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

    const selectedSummary = selectedId
        ? threads.find((t) => t.thread_id === selectedId)
        : undefined;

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

    // The structured compose form, never a dock ask: the subject (and an IMAP thread id, imap-subj:<subject>) is the
    // sender's text, and a prompt built from it reached the inbox agent as the user's own instruction. The form drafts
    // through the fenced reply drafter and mints through compose-intent; nothing sends without the seal.
    const handleReply = () => {
        if (!thread) return;
        const last = thread.messages.at(-1);
        onReply({
            mode: "reply",
            threadId: thread.thread_id,
            to: last ? bareAddress(last.from) : "",
            subject: replySubject(thread.subject),
            body: "",
        });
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
            <GoogleConnectPanel
                description={product === "factory" ? "" : messages.connectGoogleCta}
                minimal={product === "factory"}
                variant="page"
            />
        );
    }

    const folderSidebar = (
        <FolderSidebar
            threads={threads}
            activeFolder={activeFolder}
            onCompose={onCompose}
            onFolderSelect={onFolderSelect}
        />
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
                            <MessageThread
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
