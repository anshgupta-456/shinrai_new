"use client";

import type { ApprovalActionKind } from "@core-events";
import { useApp } from "@/lib/app-context";
import { NavIconApprovals } from "@/components/ui/NavIcons";
import { approveDraft, rejectDraft } from "@/lib/coreClient";
import { useState } from "react";

export interface ApprovalDraftView {
    draft_id: string;
    action_kind: ApprovalActionKind;
    title: string;
    summary: string;
    expires_at?: string;
}

interface ApprovalCardProps {
    draft: ApprovalDraftView;
    onResolved: (draftId: string) => void;
}

export function ApprovalCard({ draft, onResolved }: ApprovalCardProps) {
    const { session, product, messages } = useApp();
    const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
    const [stamped, setStamped] = useState(false);
    const [error, setError] = useState<string | null>(null);

    if (!session) return null;

    const act = async (kind: "approve" | "reject") => {
        setBusy(kind);
        setError(null);
        try {
            const opts = { token: session.token, product };
            if (kind === "approve") {
                await approveDraft(opts, draft.draft_id);
                // the human's seal lands on the draft — hold the stamp a beat
                setStamped(true);
                setTimeout(() => onResolved(draft.draft_id), 1100);
                return;
            }
            await rejectDraft(opts, draft.draft_id);
            onResolved(draft.draft_id);
        } catch (e) {
            const raw = e instanceof Error ? e.message : "";
            setError(
                raw.includes("executor_failed")
                    ? messages.executorFailed
                    : raw.includes("not_pending")
                      ? messages.draftNotPending
                      : raw || "failed",
            );
        } finally {
            setBusy(null);
        }
    };

    return (
        <div className="shinrai-card relative border-l-4 border-l-[var(--accent)] p-4">
            {stamped && (
                <div
                    className="absolute top-3 right-3 text-[var(--accent)]"
                    role="status"
                    aria-label={messages.approve}
                >
                    <span className="approval-stamp inline-flex h-10 w-10 items-center justify-center rounded-full border-2 border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_8%,transparent)]">
                        <NavIconApprovals className="h-5 w-5" />
                    </span>
                </div>
            )}
            <div className="mb-1 text-xs uppercase tracking-wide text-[var(--color-muted)]">
                {draft.action_kind}
            </div>
            <h3 className="font-display text-base font-semibold">{draft.title}</h3>
            {draft.summary.length > 240 ? (
                <details className="mt-2">
                    <summary className="cursor-pointer text-sm text-[var(--color-muted)]">
                        {messages.viewDetails}
                    </summary>
                    <p className="mt-2 text-sm whitespace-pre-wrap">{draft.summary}</p>
                </details>
            ) : (
                <p className="mt-2 text-sm whitespace-pre-wrap">{draft.summary}</p>
            )}
            {draft.expires_at && (
                <p className="mt-2 text-xs text-[var(--color-muted)]">{draft.expires_at}</p>
            )}
            {error && <p className="mt-2 text-sm text-[var(--color-danger)]">{error}</p>}
            <div className="mt-4 flex gap-2">
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-primary"
                    disabled={busy !== null}
                    aria-label={messages.approve}
                    onClick={() => void act("approve")}
                >
                    {messages.approve}
                </button>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost"
                    disabled={busy !== null}
                    onClick={() => void act("reject")}
                >
                    {messages.reject}
                </button>
            </div>
        </div>
    );
}
