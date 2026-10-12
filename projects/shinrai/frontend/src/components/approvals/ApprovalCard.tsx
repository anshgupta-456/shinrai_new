"use client";

import type { ApprovalActionKind } from "@core-events";
import { ApprovalDetail, type GradeCorrectionItem } from "@/components/approvals/ApprovalDetail";
import { HankoSeal } from "@/components/brand/HankoSeal";
import { useApp } from "@/lib/app-context";
import type { Messages } from "@/lib/i18n";
import { productPath } from "@/lib/product-routes";
import { approveDraft, rejectDraft } from "@/lib/coreClient";
import Link from "next/link";
import { useState, type ReactNode } from "react";

export interface ApprovalDraftView {
    draft_id: string;
    action_kind: ApprovalActionKind;
    title: string;
    summary: string;
    expires_at?: string;
    /** The server-verified signed body — what the human is actually approving. */
    body?: Record<string, string>;
    /** Server could not verify the body; the card says so instead of showing nothing. */
    body_unavailable?: boolean;
    /** Advisory verdicts (evidence verification, self-consistency). Display only. */
    meta?: string;
}

interface ApprovalCardProps {
    draft: ApprovalDraftView;
    onResolved: (draftId: string) => void;
    /** Grading: Core remints from the teacher's table (E-005). */
    onApplyGradeCorrections?: (items: GradeCorrectionItem[]) => void | Promise<void>;
    /** Where the surface has a page agent that can act on teacher corrections
     *  (exams). Omitted elsewhere so no dead button is shown. */
    onCorrections?: (prompt: string) => void;
}

const ACTION_KIND_LABELS: Record<ApprovalActionKind, { en: string; ja: string }> = {
    email_send_new_draft: { en: "New email", ja: "新規メール" },
    email_send_reply_draft: { en: "Email reply", ja: "メール返信" },
    calendar_create_event: { en: "New event", ja: "予定の作成" },
    calendar_update_event: { en: "Update event", ja: "予定の変更" },
    task_create: { en: "New task", ja: "タスク作成" },
    task_update: { en: "Update task", ja: "タスク更新" },
    meeting_minutes_writeback: { en: "Meeting minutes", ja: "議事録" },
    vault_put: { en: "Vault save", ja: "保管" },
    grading_commit: { en: "Commit grade", ja: "採点確定" },
    exam_publish: { en: "Publish exam", ja: "試験公開" },
};

type ApprovalErrorView =
    | { kind: "text"; message: string }
    | { kind: "no_email"; message: string };

const BODY_TRUNCATE = 140;

function extractErrorBody(raw: string): string {
    const match = /^(?:approve|reject)\s+\d+:\s*/i.exec(raw);
    return (match ? raw.slice(match[0].length) : raw).trim();
}

function parseApprovalErrorPayload(raw: string): { error?: string; reason?: string } | null {
    const body = extractErrorBody(raw);
    if (!body.startsWith("{")) return null;
    try {
        const parsed = JSON.parse(body) as { error?: string; reason?: string };
        if (typeof parsed !== "object" || parsed === null) return null;
        return parsed;
    } catch {
        return null;
    }
}

/** Map BE JSON reason codes to calm copy — never surface raw HTML/long bodies. */
function resolveApprovalError(raw: string, messages: Messages): ApprovalErrorView {
    if (raw.includes("not_pending")) {
        return { kind: "text", message: messages.draftNotPending };
    }

    const payload = parseApprovalErrorPayload(raw);
    if (payload) {
        if (payload.error === "executor_failed") {
            return { kind: "text", message: messages.executorFailed };
        }
        if (payload.error === "executor_unavailable") {
            return { kind: "text", message: messages.approvalExecutorUnavailable };
        }
        if (
            payload.reason === "no_email_account" ||
            (payload.error === "executor_precondition" && payload.reason === "no_email_account")
        ) {
            return { kind: "no_email", message: messages.approvalNoEmailAccount };
        }
    }

    const scan = extractErrorBody(raw).slice(0, BODY_TRUNCATE);
    if (scan.includes("executor_failed")) {
        return { kind: "text", message: messages.executorFailed };
    }
    if (scan.includes("executor_unavailable")) {
        return { kind: "text", message: messages.approvalExecutorUnavailable };
    }
    if (scan.includes("no_email_account")) {
        return { kind: "no_email", message: messages.approvalNoEmailAccount };
    }

    return { kind: "text", message: messages.approvalGenericFailed };
}

function approveButtonLabel(kind: ApprovalActionKind, locale: string, messages: Messages): string {
    // Email/calendar actually send. A grade or exam seal does not.
    if (kind === "grading_commit" || kind === "exam_publish") {
        return locale === "ja" ? "承認する" : "Approve";
    }
    return messages.approve;
}

function actionKindLabel(kind: ApprovalActionKind, locale: string): string {
    const row = ACTION_KIND_LABELS[kind];
    return locale === "ja" ? row.ja : row.en;
}

function formatExpiresRelative(expiresAt: string, locale: string): string {
    const ms = new Date(expiresAt).getTime() - Date.now();
    if (Number.isNaN(ms)) return expiresAt;
    if (ms <= 0) return locale === "ja" ? "期限切れ" : "Expired";
    const totalMinutes = Math.ceil(ms / 60_000);
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    if (hours >= 48) {
        const days = Math.ceil(hours / 24);
        return locale === "ja" ? `あと${days}日` : `expires in ${days}d`;
    }
    if (hours >= 1) {
        return locale === "ja" ? `あと${hours}時間` : `expires in ${hours}h`;
    }
    return locale === "ja" ? `あと${minutes}分` : `expires in ${minutes}m`;
}

function ActionKindIcon({ kind }: { kind: ApprovalActionKind }) {
    const common = { width: 14, height: 14, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.75, "aria-hidden": true as const };
    const icons: Record<ApprovalActionKind, ReactNode> = {
        email_send_new_draft: (
            <svg {...common}>
                <path d="M4 6h16v12H4z" strokeLinejoin="round" />
                <path d="m4 7 8 6 8-6" strokeLinecap="round" />
            </svg>
        ),
        email_send_reply_draft: (
            <svg {...common}>
                <path d="M4 6h16v10H4z" strokeLinejoin="round" />
                <path d="m4 7 8 5 8-5M9 16v4l3-2 3 2v-4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
        ),
        calendar_create_event: (
            <svg {...common}>
                <rect x="4" y="5" width="16" height="15" rx="2" />
                <path d="M8 3v4M16 3v4M4 10h16" strokeLinecap="round" />
            </svg>
        ),
        calendar_update_event: (
            <svg {...common}>
                <rect x="4" y="5" width="16" height="15" rx="2" />
                <path d="M8 3v4M16 3v4M4 10h16M12 13v4M10 15h4" strokeLinecap="round" />
            </svg>
        ),
        task_create: (
            <svg {...common}>
                <path d="M9 11l2 2 5-5M5 6h14v14H5z" strokeLinejoin="round" />
            </svg>
        ),
        task_update: (
            <svg {...common}>
                <path d="M5 6h14v14H5z" strokeLinejoin="round" />
                <path d="M9 12h6M9 16h4" strokeLinecap="round" />
            </svg>
        ),
        meeting_minutes_writeback: (
            <svg {...common}>
                <path d="M8 4h8v16H8z" strokeLinejoin="round" />
                <path d="M10 8h4M10 12h4M10 16h3" strokeLinecap="round" />
            </svg>
        ),
        vault_put: (
            <svg {...common}>
                <rect x="5" y="10" width="14" height="10" rx="1" />
                <path d="M8 10V8a4 4 0 0 1 8 0v2" strokeLinecap="round" />
            </svg>
        ),
        grading_commit: (
            <svg {...common}>
                <path d="M7 4h10v16l-5-3-5 3z" strokeLinejoin="round" />
                <path d="M9 9h6M9 13h4" strokeLinecap="round" />
            </svg>
        ),
        exam_publish: (
            <svg {...common}>
                <path d="M6 4h12v16H6z" strokeLinejoin="round" />
                <path d="M9 8h6M9 12h6M9 16h4" strokeLinecap="round" />
            </svg>
        ),
    };
    return <>{icons[kind]}</>;
}

export function ApprovalCard({ draft, onResolved, onApplyGradeCorrections, onCorrections }: ApprovalCardProps) {
    const { session, product, messages, locale } = useApp();
    const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
    const [stamped, setStamped] = useState(false);
    const [error, setError] = useState<ApprovalErrorView | null>(null);

    if (!session) return null;

    const expired = !!draft.expires_at && new Date(draft.expires_at).getTime() <= Date.now();
    const sealingLabel = locale === "ja" ? "印鑑を押しています…" : "Sealing…";

    const act = async (kind: "approve" | "reject") => {
        setBusy(kind);
        setError(null);
        try {
            const opts = { token: session.token, product };
            if (kind === "approve") {
                await approveDraft(opts, draft.draft_id);
                setStamped(true);
                window.dispatchEvent(
                    new CustomEvent("shinrai:action-committed", {
                        detail: { action_kind: draft.action_kind },
                    }),
                );
                window.setTimeout(() => {
                    onResolved(draft.draft_id);
                    setBusy(null);
                }, 1100);
                return;
            }
            await rejectDraft(opts, draft.draft_id);
            onResolved(draft.draft_id);
            setBusy(null);
        } catch (e) {
            const raw = e instanceof Error ? e.message : "";
            setError(resolveApprovalError(raw, messages));
            setBusy(null);
        }
    };

    return (
        <article className="approval-card shinrai-card">
            {stamped && (
                <div
                    className="approval-stamp-mount"
                    role="status"
                    aria-live="polite"
                    aria-label={messages.approvalApprovedStatus}
                >
                    <HankoSeal size={40} stamped className="approval-stamp" />
                </div>
            )}
            <div className="approval-card-header">
                <span className="approval-action-kind">
                    <ActionKindIcon kind={draft.action_kind} />
                    {actionKindLabel(draft.action_kind, locale)}
                </span>
                {draft.expires_at && (
                    <time className="approval-expires" dateTime={draft.expires_at}>
                        {formatExpiresRelative(draft.expires_at, locale)}
                    </time>
                )}
            </div>
            <h3 className="approval-card-title font-display">{draft.title}</h3>
            <div className="approval-card-summary">
                {draft.summary.length > 240 ? (
                    <details>
                        <summary>{messages.viewDetails}</summary>
                        <p className="mt-2 whitespace-pre-wrap">{draft.summary}</p>
                    </details>
                ) : (
                    <p className="whitespace-pre-wrap">{draft.summary}</p>
                )}
            </div>
            <ApprovalDetail
                actionKind={draft.action_kind}
                body={draft.body}
                bodyUnavailable={draft.body_unavailable}
                expired={expired}
                meta={draft.meta}
                locale={locale}
                onApplyGradeCorrections={onApplyGradeCorrections}
                onCorrections={onCorrections}
            />
            {error && (
                <div className="approval-error" role="alert">
                    <p>{error.message}</p>
                    {error.kind === "no_email" && (
                        <Link
                            href={productPath(product, "email")}
                            className="approval-error-link"
                        >
                            {messages.approvalConnectEmailLink} →
                        </Link>
                    )}
                </div>
            )}
            <div className="approval-card-actions">
                <button
                    type="button"
                    className="approval-approve-btn shinrai-btn shinrai-btn-primary"
                    disabled={busy !== null || stamped || expired}
                    aria-label={approveButtonLabel(draft.action_kind, locale, messages)}
                    title={expired ? (locale === "ja" ? "期限切れのため承認できません" : "Expired — cannot be approved") : undefined}
                    aria-busy={busy === "approve"}
                    data-shinrai-moat="approve"
                    onClick={() => void act("approve")}
                >
                    {busy === "approve" ? (
                        <>
                            <span className="shinrai-spinner shrink-0" aria-hidden />
                            {sealingLabel}
                        </>
                    ) : (
                        <>
                            <HankoSeal size={16} />
                            {approveButtonLabel(draft.action_kind, locale, messages)}
                        </>
                    )}
                </button>
                <button
                    type="button"
                    className="shinrai-btn shinrai-btn-ghost"
                    disabled={busy !== null || stamped}
                    aria-label={messages.reject}
                    aria-busy={busy === "reject"}
                    onClick={() => void act("reject")}
                >
                    {busy === "reject" ? (
                        <>
                            <span className="shinrai-spinner shrink-0" aria-hidden />
                            {messages.reject}
                        </>
                    ) : (
                        messages.reject
                    )}
                </button>
            </div>
        </article>
    );
}
