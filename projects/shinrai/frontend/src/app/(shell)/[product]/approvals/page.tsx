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
import { useCallback, useEffect, useRef, useState } from "react";

type Tab = "pending" | "approved" | "rejected";

function isTypingTarget(el: Element | null): boolean {
    if (!el) return false;
    const tag = el.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
    return (el as HTMLElement).isContentEditable;
}

export default function ApprovalsPage() {
    const { session, product, messages, locale } = useApp();
    const [tab, setTab] = useState<Tab>("pending");
    const [rows, setRows] = useState<ApprovalRow[]>([]);
    const cardRefs = useRef<(HTMLElement | null)[]>([]);
    const education = product === "education";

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

    useEffect(() => {
        if (tab !== "pending") return;
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
            if (isTypingTarget(document.activeElement)) return;
            const cards = cardRefs.current.filter(Boolean) as HTMLElement[];
            const active = document.activeElement;
            const idx = cards.findIndex((c) => c.contains(active));
            if (idx < 0) return;
            e.preventDefault();
            const next =
                e.key === "ArrowDown"
                    ? Math.min(cards.length - 1, idx + 1)
                    : Math.max(0, idx - 1);
            cards[next]
                ?.querySelector<HTMLElement>(".approval-approve-btn")
                ?.focus();
            cards[next]?.scrollIntoView({ block: "nearest" });
        };
        window.addEventListener("keydown", onKeyDown);
        return () => window.removeEventListener("keydown", onKeyDown);
    }, [tab, rows.length]);

    const tabs: { key: Tab; label: string }[] = [
        { key: "pending", label: messages.approvalsTabPending },
        { key: "approved", label: messages.approvalsTabApproved },
        { key: "rejected", label: messages.approvalsTabRejected },
    ];

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.pendingApprovals}
                subtitle={
                    education
                        ? messages.approvalsEducationSubtitle
                        : messages.approvalsCorporateSubtitle
                }
            />
            <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="mx-auto max-w-2xl p-6">
                    <div className="approvals-tabs mb-6" role="tablist" aria-label={messages.approvals}>
                        {tabs.map((t) => (
                            <button
                                key={t.key}
                                type="button"
                                role="tab"
                                aria-selected={tab === t.key}
                                className={`approvals-tab ${tab === t.key ? "approvals-tab-active" : ""}`}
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
                            description={
                                education
                                    ? messages.approvalsEducationEmptyHint
                                    : messages.approvalsCorporateEmptyHint
                            }
                        />
                    ) : tab === "pending" ? (
                        <div className="space-y-4">
                            {rows.map((d, i) => {
                                let advisory: { consistency?: string; recheck_scores?: number[] } = {};
                                try {
                                    advisory = JSON.parse(d.meta || "{}");
                                } catch {
                                    /* display-only */
                                }
                                return (
                                    <div
                                        key={d.draft_id}
                                        ref={(el) => {
                                            cardRefs.current[i] = el;
                                        }}
                                    >
                                        {advisory.consistency === "disagree" && (
                                            <p className="approvals-consistency-badge">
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
                                <li key={d.draft_id} className="approvals-audit-item shinrai-card">
                                    <div className="approvals-audit-header">
                                        <span className="approvals-audit-kind">{d.action_kind}</span>
                                        <span
                                            className={`approvals-status-chip ${
                                                tab === "approved"
                                                    ? "approvals-status-chip--approved"
                                                    : "approvals-status-chip--rejected"
                                            }`}
                                        >
                                            {tab === "approved"
                                                ? messages.approvalsTabApproved
                                                : messages.approvalsTabRejected}
                                        </span>
                                    </div>
                                    <p className="approvals-audit-title">{d.title}</p>
                                    <p className="approvals-audit-summary">{d.summary}</p>
                                    {d.created_at && (
                                        <p className="approvals-audit-date">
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
