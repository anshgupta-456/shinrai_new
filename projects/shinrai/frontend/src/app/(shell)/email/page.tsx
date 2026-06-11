"use client";

import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/lib/app-context";
import { AssistantDock } from "@/components/dock/AssistantDock";
import { EmailShell } from "@/components/email/EmailShell";
import {
    getGoogleStatus,
    getInboxThread,
    listInboxThreads,
    type InboxThreadDetail,
    type InboxThreadSummary,
} from "@/lib/coreClient";

export default function EmailPage() {
    const { messages, session, product } = useApp();
    const [connected, setConnected] = useState(false);
    const [threads, setThreads] = useState<InboxThreadSummary[]>([]);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [thread, setThread] = useState<InboxThreadDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [detailLoading, setDetailLoading] = useState(false);

    const apiOpts = session ? { token: session.token, product: session.product } : null;

    const refresh = useCallback(async () => {
        if (!apiOpts) return;
        setLoading(true);
        try {
            const status = await getGoogleStatus(apiOpts);
            setConnected(status.connected);
            if (status.connected) {
                setThreads(await listInboxThreads(apiOpts));
            } else {
                setThreads([]);
            }
        } catch {
            setConnected(false);
            setThreads([]);
        } finally {
            setLoading(false);
        }
    }, [session, product]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        void refresh();
    }, [refresh]);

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
    }, [session, product, selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

    return (
        <div className="flex h-full flex-col">
            <header className="border-b border-[var(--line)] px-4 py-3 md:hidden">
                <h1 className="font-display text-xl font-semibold">{messages.email}</h1>
            </header>
            <EmailShell
                threads={threads}
                thread={thread}
                selectedId={selectedId}
                onSelect={setSelectedId}
                onRefresh={() => void refresh()}
                loading={loading}
                detailLoading={detailLoading}
                connected={connected}
            />
            <AssistantDock
                page="email"
                context={
                    thread
                        ? `Selected email thread: "${thread.subject}"\n` +
                          thread.messages
                              .map((m) => `From ${m.from} (${m.date}): ${m.body_text.slice(0, 800)}`)
                              .join("\n---\n")
                              .slice(0, 5000)
                        : null
                }
                suggestions={[
                    { label: messages.dockSummarizeThread, prompt: messages.dockSummarizeThreadPrompt },
                    { label: messages.dockDraftReply, prompt: messages.dockDraftReplyPrompt },
                ]}
            />
        </div>
    );
}
