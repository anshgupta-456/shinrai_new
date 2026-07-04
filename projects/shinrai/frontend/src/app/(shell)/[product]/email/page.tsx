"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useApp } from "@/lib/app-context";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { ComposeModal, type ComposeSeed } from "@/components/email/ComposeModal";
import { EmailShell } from "@/components/email/EmailShell";
import { FactoryWorkflowBanner } from "@/components/factory/FactoryWorkflow";
import { factoryPageText } from "@/lib/factoryWorkflow";
import type { EmailFolderId } from "@/components/email/FolderSidebar";
import { FeatureUnavailablePage } from "@/components/ui/FeatureUnavailablePage";
import { PageHeader } from "@/components/ui/PageHeader";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import {
    archiveInboxThread,
    getGoogleStatus,
    getInboxThread,
    listApprovals,
    listInboxThreads,
    markInboxThreadRead,
    markInboxThreadUnread,
    summarizeInboxThread,
    trashInboxThread,
    RateLimitedError,
    type ApprovalRow,
    type InboxThreadDetail,
    type InboxThreadOverview,
    type InboxThreadSummary,
} from "@/lib/coreClient";

const EMAIL_ACTIONS = new Set(["email_send_new_draft", "email_send_reply_draft"]);

export default function EmailPage() {
    return (
        <Suspense>
            <EmailPageInner />
        </Suspense>
    );
}

function EmailPageInner() {
    const blocked = useProductSegmentGuard(["corporate", "factory"]);
    const params = useSearchParams();
    const { messages, session, product, locale } = useApp();
    const [connected, setConnected] = useState(false);
    const [folder, setFolder] = useState<EmailFolderId>("inbox");
    const [threads, setThreads] = useState<InboxThreadSummary[]>([]);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [thread, setThread] = useState<InboxThreadDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [rateLimited, setRateLimited] = useState(false);
    const [detailLoading, setDetailLoading] = useState(false);
    const [detailError, setDetailError] = useState<string | null>(null);
    const [composeOpen, setComposeOpen] = useState(false);
    const [composeSeed, setComposeSeed] = useState<ComposeSeed | null>(null);
    const [pending, setPending] = useState<ApprovalRow[]>([]);

    const apiOpts = useMemo(
        () => (session ? { token: session.token, product, locale } : null),
        [session?.token, product, locale],
    );

    const refreshPending = useCallback(async () => {
        if (!apiOpts) return;
        try {
            const rows = await listApprovals(apiOpts, "pending");
            setPending(rows.filter((a) => EMAIL_ACTIONS.has(a.action_kind)));
        } catch {
            setPending([]);
        }
    }, [apiOpts]);

    const refresh = useCallback(async () => {
        if (!apiOpts || blocked) return;
        setLoading(true);
        setRateLimited(false);
        try {
            let status;
            try {
                status = await getGoogleStatus(apiOpts);
            } catch {
                await new Promise((r) => setTimeout(r, 1500));
                status = await getGoogleStatus(apiOpts);
            }
            setConnected(status.connected);
            if (status.connected) {
                try {
                    const [list] = await Promise.all([
                        listInboxThreads(apiOpts, 50, folder),
                        refreshPending(),
                    ]);
                    setThreads(list);
                } catch (err) {
                    if (err instanceof RateLimitedError) {
                        setRateLimited(true);
                        setThreads([]);
                    } else {
                        throw err;
                    }
                }
            } else {
                setThreads([]);
                await refreshPending();
            }
        } catch {
            setConnected(false);
            setThreads([]);
        } finally {
            setLoading(false);
        }
    }, [apiOpts, blocked, folder, refreshPending]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    useEffect(() => {
        const thread = params.get("thread");
        if (thread) setSelectedId(thread);
    }, [params]);

    useEffect(() => {
        const t = setInterval(() => void refreshPending(), 8000);
        return () => clearInterval(t);
    }, [refreshPending]);

    useEffect(() => {
        if (!apiOpts || blocked || !selectedId) {
            setThread(null);
            return;
        }
        let cancelled = false;
        setDetailLoading(true);
        setDetailError(null);
        const wasUnread = threads.find((t) => t.thread_id === selectedId)?.unread;

        void getInboxThread(apiOpts, selectedId)
            .then((detail) => {
                if (cancelled) return;
                setThread(detail);
                setDetailLoading(false);
                setDetailError(null);

                if (wasUnread) {
                    void markInboxThreadRead(apiOpts, selectedId).then(() => {
                        setThreads((prev) =>
                            prev.map((t) =>
                                t.thread_id === selectedId ? { ...t, unread: false } : t,
                            ),
                        );
                    });
                }

                if (!detail.overview) {
                    void summarizeInboxThread(apiOpts, selectedId)
                        .then((overview) => {
                            if (!cancelled) {
                                setThread((prev) =>
                                    prev?.thread_id === selectedId ? { ...prev, overview } : prev,
                                );
                            }
                        })
                        .catch(() => {
                            // fail-soft — summarize pill remains
                        });
                }
            })
            .catch(() => {
                if (!cancelled) {
                    setThread(null);
                    setDetailError(messages.emailThreadLoadFailed);
                }
                setDetailLoading(false);
            });

        return () => {
            cancelled = true;
        };
    }, [apiOpts, blocked, selectedId, threads, messages.emailThreadLoadFailed]);

    const openCompose = useCallback(() => {
        setComposeSeed(null);
        setComposeOpen(true);
    }, []);

    const openForward = useCallback((seed: ComposeSeed) => {
        setComposeSeed(seed);
        setComposeOpen(true);
    }, []);

    const closeCompose = useCallback(() => {
        setComposeOpen(false);
        setComposeSeed(null);
    }, []);

    const archiveThread = useCallback(
        async (threadId: string) => {
            if (!apiOpts) return;
            await archiveInboxThread(apiOpts, threadId);
        },
        [apiOpts],
    );

    const trashThread = useCallback(
        async (threadId: string) => {
            if (!apiOpts) return;
            await trashInboxThread(apiOpts, threadId);
        },
        [apiOpts],
    );

    const markRead = useCallback(
        async (threadId: string) => {
            if (!apiOpts) return;
            await markInboxThreadRead(apiOpts, threadId);
        },
        [apiOpts],
    );

    const markUnread = useCallback(
        async (threadId: string) => {
            if (!apiOpts) return;
            await markInboxThreadUnread(apiOpts, threadId);
        },
        [apiOpts],
    );

    const summarizeThread = useCallback(
        async (threadId: string) => {
            if (!apiOpts) throw new Error("not authenticated");
            const overview = await summarizeInboxThread(apiOpts, threadId);
            setThread((prev) =>
                prev?.thread_id === threadId ? { ...prev, overview } : prev,
            );
            return overview;
        },
        [apiOpts],
    );

    const retryThreadLoad = useCallback(() => {
        if (!selectedId) return;
        setDetailError(null);
        setThread(null);
        setSelectedId(null);
        queueMicrotask(() => setSelectedId(selectedId));
    }, [selectedId]);

    const handleFolderSelect = useCallback((next: EmailFolderId) => {
        setFolder(next);
        setSelectedId(null);
        setThread(null);
    }, []);

    const unreadCount = threads.filter((t) => t.unread).length;
    const selectedSubject = thread?.subject?.trim();

    if (blocked) {
        return <FeatureUnavailablePage />;
    }

    return (
        <div className="workspace-page flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.email}
                variant={product === "factory" ? "compact" : "default"}
                subtitle={product === "factory" ? undefined : messages.emailSubtitle}
                actions={
                    <span className="shinrai-badge shinrai-badge-muted">
                        {connected
                            ? messages.agentEmailStatus
                                  .replace("{total}", String(threads.length))
                                  .replace(
                                      "{unread}",
                                      String(unreadCount),
                                  )
                            : messages.googleNotConnected}
                    </span>
                }
            />
            {product === "factory" && (
                <div className="factory-email-workflow">
                    <FactoryWorkflowBanner
                        active="email"
                        locale={locale}
                        title={factoryPageText(locale, "email", "bannerTitle")}
                        metrics={[
                            {
                                label: factoryPageText(locale, "email", "metricThreads"),
                                value: connected ? String(threads.length) : "0",
                                tone: connected ? "ready" : "attention",
                            },
                            {
                                label: factoryPageText(locale, "email", "metricUnread"),
                                value: String(unreadCount),
                                tone: unreadCount > 0 ? "waiting" : "ready",
                            },
                            {
                                label: factoryPageText(locale, "email", "metricPendingSeal"),
                                value: String(pending.length),
                                tone: pending.length > 0 ? "waiting" : "ready",
                            },
                        ]}
                    />
                </div>
            )}
            {rateLimited && (
                <p className="shrink-0 border-b border-[var(--line)] bg-[color-mix(in_srgb,var(--color-gold)_10%,transparent)] px-3 py-2 text-sm">
                    {messages.gmailRateLimited}
                </p>
            )}
            {pending.length > 0 && (
                <div
                    id="email-pending-approvals"
                    className="stagger-in shrink-0 space-y-2 border-b border-[var(--line)] px-3 py-2"
                >
                    {pending.map((d) => (
                        <ApprovalCard
                            key={d.draft_id}
                            draft={{
                                draft_id: d.draft_id,
                                action_kind: d.action_kind as never,
                                title: d.title,
                                summary: d.summary,
                                expires_at: d.expires_at,
                            }}
                            onResolved={() => void refreshPending()}
                        />
                    ))}
                </div>
            )}
            {product !== "factory" && (
            <div className="shrink-0 border-b border-[var(--line)] px-3 py-2">
                <PageCommandCenter
                    title={messages.emailCommandCenter}
                    items={[
                        {
                            label: messages.emailCommandTriage,
                            value: connected
                                ? messages.emailCommandTriageValue.replace(
                                      "{unread}",
                                      String(unreadCount),
                                  )
                                : messages.emailCommandTriageDisconnected,
                            detail: connected
                                ? messages.emailCommandTriageDetail
                                : messages.emailCommandTriageDisconnectedDetail,
                            state: !connected ? "attention" : unreadCount > 0 ? "waiting" : "ready",
                        },
                        {
                            label: messages.emailCommandReadiness,
                            value: connected
                                ? messages.emailCommandReadinessValue.replace(
                                      "{total}",
                                      String(threads.length),
                                  )
                                : messages.emailCommandReadinessDisconnected,
                            detail: selectedSubject
                                ? messages.emailCommandReadinessSelected.replace(
                                      "{subject}",
                                      selectedSubject,
                                  )
                                : connected
                                  ? messages.emailCommandReadinessDetail
                                  : messages.emailCommandReadinessDisconnectedDetail,
                            state: connected ? "ready" : "attention",
                        },
                        {
                            label: messages.emailCommandTrust,
                            value: messages.emailCommandTrustValue.replace(
                                "{pending}",
                                String(pending.length),
                            ),
                            detail: messages.emailCommandTrustDetail,
                            state: pending.length > 0 ? "waiting" : "ready",
                        },
                    ]}
                />
            </div>
            )}
            <div className="min-h-0 flex-1">
                <EmailShell
                    threads={threads}
                    thread={thread}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                    onRefresh={() => void refresh()}
                    onCompose={openCompose}
                    onForward={openForward}
                    onArchiveThread={archiveThread}
                    onTrashThread={trashThread}
                    onMarkThreadRead={markRead}
                    onMarkThreadUnread={markUnread}
                    onSummarizeThread={summarizeThread}
                    loading={loading}
                    detailLoading={detailLoading}
                    detailError={detailError}
                    onRetryThread={retryThreadLoad}
                    connected={connected}
                    composeOpen={composeOpen}
                    activeFolder={folder}
                    onFolderSelect={handleFolderSelect}
                />
            </div>
            <ComposeModal open={composeOpen} onClose={closeCompose} seed={composeSeed} />
            <AssistantDock
                page="email"
                context={
                    thread
                        ? `Selected email thread: "${thread.subject}"\n` +
                          thread.messages
                              .map((m) => `From ${m.from} (${m.date}): ${m.body_text.slice(0, 800)}`)
                              .join("\n---\n")
                              .slice(0, 5000)
                        : threads.length > 0
                          ? `Inbox overview: ${threads.length} threads, ${threads.filter((t) => t.unread).length} unread.`
                          : null
                }
                suggestions={[
                    { label: messages.agentEmailCatchUp, prompt: messages.agentEmailCatchUpPrompt },
                    { label: messages.agentEmailTriage, prompt: messages.agentEmailTriagePrompt },
                    { label: messages.dockDraftReply, prompt: messages.dockDraftReplyPrompt },
                ]}
            />
        </div>
    );
}
