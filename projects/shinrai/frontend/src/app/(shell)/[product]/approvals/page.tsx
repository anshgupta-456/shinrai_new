"use client";

/**
 * Approvals — pending queue + the resolved AUDIT TRAIL (P9: the moat's
 * decision history is a product surface, not just a table).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { PageCommandCenter } from "@/components/agent/PageCommandCenter";
import { ApprovalCard } from "@/components/approvals/ApprovalCard";
import { EmptyState } from "@/components/ui/EmptyState";
import { NavIconApprovals } from "@/components/ui/NavIcons";
import { PageHeader } from "@/components/ui/PageHeader";
import { useApp } from "@/lib/app-context";
import { listApprovals, type ApprovalRow } from "@/lib/coreClient";
import type { ApprovalActionKind } from "@core-events";
import { useCallback, useEffect, useRef, useState } from "react";

type Tab = "pending" | "approved" | "rejected";
type ApprovalCounts = Record<Tab, number>;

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
    const [counts, setCounts] = useState<ApprovalCounts>({
        pending: 0,
        approved: 0,
        rejected: 0,
    });
    const [loading, setLoading] = useState(false);
    const cardRefs = useRef<(HTMLElement | null)[]>([]);
    const education = product === "education";
    const factory = product === "factory";

    const loadCounts = useCallback(async () => {
        if (!session) return;
        try {
            const [pending, approved, rejected] = await Promise.all([
                listApprovals({ token: session.token, product }, "pending"),
                listApprovals({ token: session.token, product }, "approved"),
                listApprovals({ token: session.token, product }, "rejected"),
            ]);
            setCounts({
                pending: pending.length,
                approved: approved.length,
                rejected: rejected.length,
            });
        } catch {
            setCounts({ pending: 0, approved: 0, rejected: 0 });
        }
    }, [session, product]);

    const reload = useCallback(async () => {
        if (!session) return;
        setLoading(true);
        try {
            setRows(await listApprovals({ token: session.token, product }, tab));
        } catch {
            setRows([]);
        } finally {
            setLoading(false);
        }
    }, [session, product, tab]);

    useEffect(() => {
        void reload();
    }, [reload]);

    useEffect(() => {
        void loadCounts();
    }, [loadCounts]);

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
    const currentCount = counts[tab];
    const pendingValue = messages.approvalsCommandPendingValue.replace(
        "{count}",
        String(counts.pending),
    );
    const auditValue = messages.approvalsCommandAuditValue
        .replace("{approved}", String(counts.approved))
        .replace("{rejected}", String(counts.rejected));

    return (
        <div className="flex h-full min-h-0 flex-col">
            <PageHeader
                title={messages.pendingApprovals}
                variant={factory ? "compact" : "default"}
                subtitle={
                    factory
                        ? undefined
                        : education
                        ? messages.approvalsEducationSubtitle
                        : messages.approvalsCorporateSubtitle
                }
            />
            <div className="page-cockpit-scroll min-h-0 flex-1">
                <div className="mx-auto flex w-full max-w-6xl flex-col gap-4">
                    {!factory && (
                        <PageCommandCenter
                            title={messages.approvalsCommandCenter}
                            items={[
                                {
                                    label: messages.approvalsCommandPending,
                                    value: pendingValue,
                                    detail:
                                        counts.pending > 0
                                            ? messages.approvalsCommandPendingDetailActive
                                            : education
                                              ? messages.approvalsEducationEmptyHint
                                              : messages.approvalsCorporateEmptyHint,
                                    state: counts.pending > 0 ? "attention" : "ready",
                                },
                                {
                                    label: messages.approvalsCommandMoat,
                                    value: messages.approvalsCommandMoatValue,
                                    detail: messages.approvalsCommandMoatDetail,
                                    state: "ready",
                                },
                                {
                                    label: messages.approvalsCommandAudit,
                                    value: auditValue,
                                    detail: messages.approvalsCommandAuditDetail,
                                    state: counts.rejected > 0 ? "waiting" : "ready",
                                },
                            ]}
                        />
                    )}

                    <section
                        className={
                            factory
                                ? "grid min-h-0 gap-4"
                                : "grid min-h-0 gap-4 lg:grid-cols-[minmax(0,1fr)_320px]"
                        }
                    >
                        <div className="min-w-0">
                            <div
                                className="approvals-tabs mb-4"
                                role="tablist"
                                aria-label={messages.approvals}
                            >
                                {tabs.map((t) => (
                                    <button
                                        key={t.key}
                                        type="button"
                                        role="tab"
                                        aria-selected={tab === t.key}
                                        className={`approvals-tab ${tab === t.key ? "approvals-tab-active" : ""}`}
                                        onClick={() => setTab(t.key)}
                                    >
                                        <span>{t.label}</span>
                                        <span className="ml-2 rounded-full border border-[var(--line)] px-1.5 py-0.5 text-[0.68rem] text-[var(--color-muted)]">
                                            {counts[t.key]}
                                        </span>
                                    </button>
                                ))}
                            </div>

                            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm text-[var(--color-muted)]">
                                <p>
                                    {messages.approvalsCurrentQueue
                                        .replace("{tab}", tabs.find((t) => t.key === tab)?.label ?? tab)
                                        .replace("{count}", String(currentCount))}
                                </p>
                                {loading && <p role="status">{messages.approvalsLoading}</p>}
                            </div>

                            {rows.length === 0 ? (
                                <EmptyState
                                    icon={<NavIconApprovals className="h-7 w-7" />}
                                    title={messages.noApprovals}
                                    description={
                                        factory
                                            ? undefined
                                            : education
                                            ? messages.approvalsEducationEmptyHint
                                            : messages.approvalsCorporateEmptyHint
                                    }
                                />
                            ) : tab === "pending" ? (
                                <div className="space-y-4">
                                    {rows.map((d, i) => {
                                        let advisory: {
                                            consistency?: string;
                                            recheck_scores?: number[];
                                        } = {};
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
                                                        action_kind:
                                                            d.action_kind as ApprovalActionKind,
                                                        title: d.title,
                                                        summary: d.summary,
                                                        expires_at: d.expires_at,
                                                    }}
                                                    onResolved={() => {
                                                        void reload();
                                                        void loadCounts();
                                                    }}
                                                />
                                            </div>
                                        );
                                    })}
                                </div>
                            ) : (
                                <ul className="stagger-in space-y-3">
                                    {rows.map((d) => (
                                        <li
                                            key={d.draft_id}
                                            className="approvals-audit-item shinrai-card"
                                        >
                                            <div className="approvals-audit-header">
                                                <span className="approvals-audit-kind">
                                                    {d.action_kind}
                                                </span>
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

                        {!factory && (
                            <aside className="shinrai-card h-fit p-4 md:p-5">
                                <h2 className="text-sm font-semibold">
                                    {messages.approvalsTrustRailTitle}
                                </h2>
                                <p className="mt-2 text-sm leading-relaxed text-[var(--color-muted)]">
                                    {education
                                        ? messages.approvalsTrustRailEducation
                                        : messages.approvalsTrustRailCorporate}
                                </p>
                                <dl className="mt-4 space-y-3">
                                    <TrustPoint
                                        label={messages.approvalsTrustPointScope}
                                        detail={
                                            education
                                                ? messages.approvalsTrustPointEducationScopeDetail
                                                : messages.approvalsTrustPointCorporateScopeDetail
                                        }
                                    />
                                    <TrustPoint
                                        label={messages.approvalsTrustPointExecution}
                                        detail={messages.approvalsTrustPointExecutionDetail}
                                    />
                                    <TrustPoint
                                        label={messages.approvalsTrustPointAudit}
                                        detail={messages.approvalsTrustPointAuditDetail}
                                    />
                                </dl>
                            </aside>
                        )}
                    </section>
                </div>
            </div>
        </div>
    );
}

function TrustPoint({ label, detail }: { label: string; detail: string }) {
    return (
        <div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-3">
            <dt className="text-xs font-medium uppercase tracking-wide text-[var(--color-muted)]">
                {label}
            </dt>
            <dd className="mt-1 text-sm leading-snug text-[var(--fg)]">{detail}</dd>
        </div>
    );
}
