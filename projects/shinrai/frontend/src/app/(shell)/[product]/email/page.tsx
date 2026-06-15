"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useApp } from "@/lib/app-context";
import { AgentBriefing } from "@/components/agent/AgentBriefing";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { ComposeModal } from "@/components/email/ComposeModal";
import { EmailShell } from "@/components/email/EmailShell";
import { PageHeader } from "@/components/ui/PageHeader";
import { useProductSegmentGuard } from "@/lib/useProductSegmentGuard";
import {
    getGoogleStatus,
    getInboxThread,
    listApprovals,
    listInboxThreads,
    RateLimitedError,
    type ApprovalRow,
    type InboxThreadDetail,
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
    useProductSegmentGuard("corporate");
    const params = useSearchParams();
    const { messages, session, product } = useApp();
    const [connected, setConnected] = useState(false);
    const [threads, setThreads] = useState<InboxThreadSummary[]>([]);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [thread, setThread] = useState<InboxThreadDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [rateLimited, setRateLimited] = useState(false);
    const [detailLoading, setDetailLoading] = useState(false);
    const [composeOpen, setComposeOpen] = useState(false);
    const [pending, setPending] = useState<ApprovalRow[]>([]);
    const [autoSelected, setAutoSelected] = useState(false);

    // render-loop CLASS guard (2026-06-11/12 gotcha): apiOpts must be
    // referentially stable or every effect depending on it refetches forever
    const apiOpts = useMemo(
        () => (session ? { token: session.token, product: session.product } : null),
        [session?.token, session?.product],
    );

    const unreadCount = useMemo(() => threads.filter((t) => t.unread).length, [threads]);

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
        if (!apiOpts) return;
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
                    const list = await listInboxThreads(apiOpts);
                    setThreads(list);
                    if (!autoSelected && list.length > 0) {
                        const firstUnread = list.find((t) => t.unread);
                        setSelectedId((firstUnread ?? list[0]).thread_id);
                        setAutoSelected(true);
                    }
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
            }
            await refreshPending();
        } catch {
            setConnected(false);
            setThreads([]);
        } finally {
            setLoading(false);
        }
    }, [apiOpts, autoSelected, refreshPending]);

    useEffect(() => {
        void refresh();
    }, [refresh]);

    useEffect(() => {
        const thread = params.get("thread");
        if (thread) {
            setSelectedId(thread);
            setAutoSelected(true);
        }
    }, [params]);

    useEffect(() => {
        const t = setInterval(() => void refreshPending(), 8000);
        return () => clearInterval(t);
    }, [refreshPending]);

    useEffect(() => {
        if (!apiOpts || !selectedId) {
            setThread(null);
            return;
        }
        setDetailLoading(true);
        void getInboxThread(apiOpts, selectedId)
            .then(setThread)
            .catch(() => setThread(null))
            .finally(() => setDetailLoading(false));
    }, [apiOpts, selectedId]);

    const statusLine = messages.agentEmailStatus
        .replace("{total}", String(threads.length))
        .replace("{unread}", String(unreadCount));

    const signals = [
        ...(unreadCount > 0
            ? [
                  {
                      count: unreadCount,
                      label: messages.needsYou,
                      onClick: () => {
                          const next = threads.find((t) => t.unread);
                          if (next) setSelectedId(next.thread_id);
                      },
                  },
              ]
            : []),
        ...(pending.length > 0
            ? [
                  {
                      count: pending.length,
                      label: messages.agentEmailPending,
                      onClick: () => {
                          document.getElementById("email-pending-approvals")?.scrollIntoView({
                              behavior: "smooth",
                              block: "nearest",
                          });
                      },
                  },
              ]
            : []),
    ];

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.email}
                subtitle={messages.emailSubtitle}
                actions={
                    connected ? (
                        <button
                            type="button"
                            className="shinrai-btn shinrai-btn-primary text-sm"
                            onClick={() => setComposeOpen(true)}
                        >
                            {messages.compose}
                        </button>
                    ) : undefined
                }
            />
            {rateLimited && (
                <p className="shrink-0 border-b border-[var(--line)] bg-[color-mix(in_srgb,var(--color-gold)_10%,transparent)] px-4 py-2 text-sm">
                    {messages.gmailRateLimited}
                </p>
            )}
            {connected && (
                <div className="shrink-0 px-4 pt-3 md:px-5">
                    <AgentBriefing
                        page="email"
                        status={statusLine}
                        signals={signals}
                        loading={loading}
                        actions={[
                            { label: messages.agentEmailCatchUp, prompt: messages.agentEmailCatchUpPrompt },
                            { label: messages.agentEmailTriage, prompt: messages.agentEmailTriagePrompt },
                            { label: messages.dockDraftReply, prompt: messages.dockDraftReplyPrompt },
                        ]}
                    />
                </div>
            )}
            {pending.length > 0 && (
                <div
                    id="email-pending-approvals"
                    className="stagger-in shrink-0 space-y-2 border-b border-[var(--line)] px-4 py-3 md:px-5"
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
            <div className="min-h-0 flex-1">
                <EmailShell
                    threads={threads}
                    thread={thread}
                    selectedId={selectedId}
                    onSelect={setSelectedId}
                    onRefresh={() => void refresh()}
                    onCompose={() => setComposeOpen(true)}
                    loading={loading}
                    detailLoading={detailLoading}
                    connected={connected}
                    composeOpen={composeOpen}
                />
            </div>
            <ComposeModal open={composeOpen} onClose={() => setComposeOpen(false)} />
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
                          ? `Inbox overview: ${threads.length} threads, ${unreadCount} unread. Recent: ${threads
                                .slice(0, 8)
                                .map((t) => `"${t.subject}" from ${t.from}${t.unread ? " [UNREAD]" : ""}`)
                                .join("; ")}`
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
