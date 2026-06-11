"use client";

import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { useApp } from "@/lib/app-context";
import { listApprovals } from "@/lib/coreClient";
import type { ApprovalActionKind } from "@core-events";
import { useCallback, useEffect, useState } from "react";

interface PendingDraft {
    draft_id: string;
    action_kind: ApprovalActionKind;
    title: string;
    summary: string;
    expires_at?: string;
}

export default function ApprovalsPage() {
    const { session, product, messages } = useApp();
    const [drafts, setDrafts] = useState<PendingDraft[]>([]);

    const reload = useCallback(async () => {
        if (!session) return;
        const rows = await listApprovals({ token: session.token, product });
        setDrafts(
            rows.map((r) => ({
                draft_id: r.draft_id,
                action_kind: r.action_kind as ApprovalActionKind,
                title: r.title,
                summary: r.summary,
                expires_at: r.expires_at,
            })),
        );
    }, [session, product]);

    useEffect(() => {
        void reload();
    }, [reload]);

    return (
        <div className="h-full overflow-y-auto"><div className="mx-auto max-w-2xl p-6">
            <h1 className="font-display mb-6 text-2xl font-semibold">{messages.pendingApprovals}</h1>
            {drafts.length === 0 ? (
                <p className="text-sm text-[var(--color-muted)]">{messages.noApprovals}</p>
            ) : (
                <div className="space-y-4">
                    {drafts.map((d) => (
                        <ApprovalCard
                            key={d.draft_id}
                            draft={d}
                            onResolved={() => void reload()}
                        />
                    ))}
                </div>
            )}
        </div>
        </div>
    );
}