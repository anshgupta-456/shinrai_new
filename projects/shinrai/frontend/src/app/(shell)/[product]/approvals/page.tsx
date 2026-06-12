"use client";

/**
 * Approvals — pending queue + the resolved AUDIT TRAIL (P9: the moat's
 * decision history is a product surface, not just a table).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { EmptyState } from "@/components/ui/EmptyState";
import { NavIconApprovals } from "@/components/ui/NavIcons";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { listApprovals, type ApprovalRow } from "@/lib/coreClient";
import type { ApprovalActionKind } from "@core-events";
import { useCallback, useEffect, useState } from "react";

type Tab = "pending" | "approved" | "rejected";

export default function ApprovalsPage() {
    const { session, product, messages, locale } = useApp();
    const [tab, setTab] = useState<Tab>("pending");
    const [rows, setRows] = useState<ApprovalRow[]>([]);

    const reload = useCallback(async () => {
        if (!session) return;
        try {
            setRows(await listApprovals({ token: session.token, product }, tab));
        } catch {
            setRows([]);
        }
    }, [session, product, tab]);

    useEffect(() => {
        void reload();
    }, [reload]);

    const tabs: { key: Tab; label: string }[] = [
        { key: "pending", label: messages.approvalsTabPending },
        { key: "approved", label: messages.approvalsTabApproved },
        { key: "rejected", label: messages.approvalsTabRejected },
    ];

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader title={messages.pendingApprovals} subtitle={messages.approvalsSubtitle} />
            <div className="min-h-0 flex-1 overflow-y-auto">
            <div className="mx-auto max-w-2xl p-6">
                <div className="mb-6 flex gap-1 rounded-lg border border-[var(--line)] bg-[var(--glass-bg)] p-1 text-sm">
                    {tabs.map((t) => (
                        <button
                            key={t.key}
                            type="button"
                            className={`flex-1 rounded-md px-3 py-1.5 transition ${
                                tab === t.key
                                    ? "bg-[var(--accent)] font-medium text-white"
                                    : "hover:bg-[color-mix(in_srgb,var(--line)_40%,transparent)]"
                            }`}
                            onClick={() => setTab(t.key)}
                        >
                            {t.label}
                        </button>
                    ))}
                </div>
                {rows.length === 0 ? (
                    <EmptyState
                        icon={<NavIconApprovals className="h-7 w-7" />}
                        title={messages.noApprovals}
                        description={messages.approvalsEmptyHint}
                    />
                ) : tab === "pending" ? (
                    <div className="space-y-4">
                        {rows.map((d) => {
                            let advisory: { consistency?: string; recheck_scores?: number[] } = {};
                            try {
                                advisory = JSON.parse(d.meta || "{}");
                            } catch {
                                /* display-only */
                            }
                            return (
                                <div key={d.draft_id}>
                                    {advisory.consistency === "disagree" && (
                                        <p className="mb-1 inline-flex items-center gap-1 rounded-full bg-[color-mix(in_srgb,var(--color-gold)_18%,transparent)] px-2 py-0.5 text-xs font-medium text-[var(--color-gold)]">
                                            ⚠ {messages.consistencyReview}
                                            {Array.isArray(advisory.recheck_scores) &&
                                                ` (${messages.consistencyRecheck}: ${advisory.recheck_scores.join("/")})`}
                                        </p>
                                    )}
                                    <ApprovalCard
                                        draft={{
                                            draft_id: d.draft_id,
                                            action_kind: d.action_kind as ApprovalActionKind,
                                            title: d.title,
                                            summary: d.summary,
                                            expires_at: d.expires_at,
                                        }}
                                        onResolved={() => void reload()}
                                    />
                                </div>
                            );
                        })}
                    </div>
                ) : (
                    <ul className="stagger-in space-y-3">
                        {rows.map((d) => (
                            <li key={d.draft_id} className="shinrai-card p-4 text-sm">
                                <div className="mb-1 flex items-center gap-2">
                                    <span className="text-xs tracking-wide text-[var(--color-muted)] uppercase">
                                        {d.action_kind}
                                    </span>
                                    <span
                                        className={`ml-auto rounded-full px-2 py-0.5 text-xs ${
                                            tab === "approved"
                                                ? "bg-[color-mix(in_srgb,var(--color-success)_12%,transparent)] text-[var(--color-success)]"
                                                : "bg-[color-mix(in_srgb,var(--color-danger)_12%,transparent)] text-[var(--color-danger)]"
                                        }`}
                                    >
                                        {tab === "approved"
                                            ? messages.approvalsTabApproved
                                            : messages.approvalsTabRejected}
                                    </span>
                                </div>
                                <p className="font-medium">{d.title}</p>
                                <p className="mt-1 text-[var(--color-muted)]">{d.summary}</p>
                                {d.created_at && (
                                    <p className="tabular mt-2 text-xs text-[var(--color-muted)]">
                                        {new Date(d.created_at).toLocaleString(
                                            locale === "ja" ? "ja-JP" : "en-US",
                                        )}
                                    </p>
                                )}
                            </li>
                        ))}
                    </ul>
                )}
            </div>
            </div>
        </div>
    );
}
