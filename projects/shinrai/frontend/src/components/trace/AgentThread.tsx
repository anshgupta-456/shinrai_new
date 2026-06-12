"use client";

import { CitationEvidencePanel } from "@/components/sources/CitationEvidencePanel";
import type { AnswerCitation, ApprovalActionKind, CitationVerification, PlanStep } from "@core-events";
import { ApprovalCard, type ApprovalDraftView } from "@/components/approvals/ApprovalCard";
import { HandoverBanner, PlanWindow } from "@/components/trace/PlanWindow";
import { Markdown } from "@/components/trace/Markdown";
import { MemoriesChip, ToolCallRows, TurnNotices } from "@/components/trace/TraceChips";
import { useApp } from "@/lib/app-context";
import { personaLabel } from "@/lib/i18n";
import { answerClarify } from "@/lib/coreClient";
import { useMemo, useState } from "react";

export interface ToolRow {
    tool_id: string;
    name: string;
    state: "running" | "done" | "failed";
    note?: string;
    elapsed_ms?: number;
}

export interface TraceTurn {
    id: string;
    role: "user" | "assistant";
    content: string;
    persona?: string;
    /** Reasoning text is accumulated for state but NEVER rendered raw (stored
     *  labelled in the BE; founder UX directive 2026-06-11). */
    thinking?: string;
    thinkingMs?: number;
    drafts: ApprovalDraftView[];
    citations: AnswerCitation[];
    verifications: Record<number, CitationVerification>;
    /** Per-citation trust score (0..1) from citation_verification frames. */
    trustScores?: Record<number, number>;
    handover?: { from: string; to: string; reason?: string };
    planSteps: PlanStep[];
    tools?: ToolRow[];
    memories?: { count: number; items?: { kind: string; preview: string }[] };
    /** Honest-disclosure notices: model_fallback | compacted | budget_exceeded. */
    notices?: string[];
    streaming?: boolean;
    error?: string;
    /** P9·2: pending mid-run question from the agent (clarify tool). */
    clarify?: {
        run_id: string;
        clarify_id: string;
        question: string;
        choices?: string[];
        answered?: string;
    };
}

interface AgentThreadProps {
    turns: TraceTurn[];
    activeSource: { turnId: string; ref: number } | null;
    onCitationClick: (turnId: string, ref: number) => void;
    onDraftResolved: (turnId: string, draftId: string) => void;
    /** Re-run the user ask that produced this assistant turn (Gemini Retry). */
    onRetry?: (turnId: string) => void;
}

export function AgentThread({
    turns,
    activeSource,
    onCitationClick,
    onDraftResolved,
    onRetry,
}: AgentThreadProps) {
    const { locale, messages } = useApp();

    const anyStreaming = turns.some((t) => t.streaming);
    return (
        <div className="flex flex-col gap-6">
            <span className="sr-only" role="status" aria-live="polite">
                {anyStreaming ? messages.streamingStatus : ""}
            </span>
            {turns.map((turn) => {
                const activeRef =
                    activeSource?.turnId === turn.id ? activeSource.ref : null;
                const selectedCitation =
                    activeRef !== null
                        ? turn.citations.find((c) => c.ref === activeRef)
                        : undefined;

                return (
                <article key={turn.id} className="group/turn space-y-3">
                    {turn.handover && (
                        <HandoverBanner
                            from={turn.handover.from}
                            to={turn.handover.to}
                            reason={turn.handover.reason}
                        />
                    )}
                    {turn.planSteps.length > 0 && <PlanWindow steps={turn.planSteps} />}
                    {turn.role === "assistant" && turn.tools && turn.tools.length > 0 && (
                        <details className="shinrai-card mb-2 overflow-hidden">
                            <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-[var(--color-muted)] marker:content-none [&::-webkit-details-marker]:hidden">
                                {messages.agentTools} ({turn.tools.length})
                            </summary>
                            <div className="border-t border-[var(--line)] px-3 py-2">
                                <ToolCallRows tools={turn.tools} />
                            </div>
                        </details>
                    )}
                    <div
                        className={`rounded-xl px-4 py-3.5 ${
                            turn.role === "user"
                                ? "chat-bubble-user"
                                : "chat-bubble-assistant shinrai-card"
                        }`}
                    >
                        {turn.role === "assistant" && turn.persona && (
                            <p className="mb-2 text-xs font-medium text-[var(--color-muted)]">
                                {personaLabel(locale, turn.persona)}
                            </p>
                        )}
                        {turn.role === "assistant" ? (
                            <div className="prose-assistant">
                                <Markdown
                                    content={turn.content}
                                    citations={turn.citations}
                                    activeRef={activeRef}
                                    onCitationClick={(ref) => onCitationClick(turn.id, ref)}
                                />
                            </div>
                        ) : (
                            <div className="prose-user">{turn.content}</div>
                        )}
                        {turn.role === "assistant" && !turn.streaming && turn.content && (
                            <div className="mt-2 flex gap-1 opacity-0 transition-opacity duration-150 group-hover/turn:opacity-100">
                                <button
                                    type="button"
                                    aria-label={messages.copyAnswer}
                                    title={messages.copyAnswer}
                                    className="rounded px-1.5 py-0.5 text-xs text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)] hover:text-[var(--fg)]"
                                    onClick={() => void navigator.clipboard.writeText(turn.content)}
                                >
                                    ⧉ {messages.copyAnswer}
                                </button>
                                {onRetry && (
                                    <button
                                        type="button"
                                        aria-label={messages.retryAnswer}
                                        title={messages.retryAnswer}
                                        className="rounded px-1.5 py-0.5 text-xs text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)] hover:text-[var(--fg)]"
                                        onClick={() => onRetry(turn.id)}
                                    >
                                        ↻ {messages.retryAnswer}
                                    </button>
                                )}
                            </div>
                        )}
                        {turn.memories && <MemoriesChip memories={turn.memories} />}
                        {turn.notices && turn.notices.length > 0 && <TurnNotices notices={turn.notices} />}
                        {turn.role === "assistant" && turn.streaming && !turn.content && (
                            <p className="thinking-shimmer text-xs text-[var(--color-muted)]">
                                {messages.thinkingNow}
                            </p>
                        )}
                        {turn.role === "assistant" && !turn.streaming && (turn.thinking || turn.thinkingMs) && (
                            <p className="text-xs text-[var(--color-muted)]">
                                {typeof turn.thinkingMs === "number"
                                    ? messages.thoughtFor.replace("{s}", (turn.thinkingMs / 1000).toFixed(0))
                                    : messages.thought}
                            </p>
                        )}
                        {turn.streaming && (
                            <span className="mt-2 inline-block h-4 w-1 animate-pulse bg-[var(--accent)]" />
                        )}
                        {turn.error && (
                            <p className="mt-2 text-sm text-[var(--color-danger)]">{turn.error}</p>
                        )}
                    </div>
                    {turn.role === "assistant" && selectedCitation && (
                        <CitationEvidencePanel
                            citation={selectedCitation}
                            verification={turn.verifications[selectedCitation.ref]}
                            trustScore={turn.trustScores?.[selectedCitation.ref]}
                            onClose={() => onCitationClick(turn.id, selectedCitation.ref)}
                        />
                    )}
                    {turn.clarify && (
                        <ClarifyCard turnId={turn.id} clarify={turn.clarify} />
                    )}
                    {turn.drafts.map((d) => (
                        <ApprovalCard
                            key={d.draft_id}
                            draft={d}
                            onResolved={(draftId) => onDraftResolved(turn.id, draftId)}
                        />
                    ))}
                </article>
                );
            })}
        </div>
    );
}


export function useEmptyTurn(id: string, role: TraceTurn["role"], content: string): TraceTurn {
    return useMemo(
        () => ({
            id,
            role,
            content,
            drafts: [],
            citations: [],
            verifications: {},
            planSteps: [],
        }),
        [id, role, content],
    );
}

export function parseApprovalDraft(raw: Record<string, unknown>): ApprovalDraftView | null {
    const draft_id = raw.draft_id;
    const action_kind = raw.action_kind;
    const title = raw.title;
    const summary = raw.summary;
    if (
        typeof draft_id !== "string" ||
        typeof action_kind !== "string" ||
        typeof title !== "string" ||
        typeof summary !== "string"
    ) {
        return null;
    }
    return {
        draft_id,
        action_kind: action_kind as ApprovalActionKind,
        title,
        summary,
        expires_at: typeof raw.expires_at === "string" ? raw.expires_at : undefined,
    };
}


/** P9·2 — the agent's mid-run question as tappable chips (+ free text). */
function ClarifyCard({ turnId, clarify }: { turnId: string; clarify: NonNullable<TraceTurn["clarify"]> }) {
    const { session, product, messages } = useApp();
    const [text, setText] = useState("");
    const [answered, setAnswered] = useState<string | null>(clarify.answered ?? null);
    const [busy, setBusy] = useState(false);
    void turnId;

    if (!session) return null;
    const send = async (response: string) => {
        if (busy || answered || !response.trim()) return;
        setBusy(true);
        try {
            await answerClarify(
                { token: session.token, product },
                clarify.run_id,
                clarify.clarify_id,
                response,
            );
            setAnswered(response);
        } catch {
            /* the run times out fail-soft; chip stays for retry */
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="shinrai-card stagger-in mt-2 border-[var(--color-gold)] p-3 text-sm">
            <p className="mb-2 font-medium">
                <span className="mr-1">❓</span>
                {clarify.question}
            </p>
            {answered ? (
                <p className="text-xs text-[var(--color-success)]">
                    ✓ {messages.clarifyAnswered}: {answered}
                </p>
            ) : (
                <>
                    {clarify.choices && clarify.choices.length > 0 && (
                        <div className="mb-2 flex flex-wrap gap-1.5">
                            {clarify.choices.map((c) => (
                                <button
                                    key={c}
                                    type="button"
                                    className="shinrai-btn shinrai-btn-ghost text-xs"
                                    disabled={busy}
                                    onClick={() => void send(c)}
                                >
                                    {c}
                                </button>
                            ))}
                        </div>
                    )}
                    <form
                        className="flex gap-1.5"
                        onSubmit={(e) => {
                            e.preventDefault();
                            void send(text);
                        }}
                    >
                        <input
                            name="clarify-answer"
                            className="min-w-0 flex-1 rounded-lg border border-[var(--line)] bg-transparent px-2 py-1 text-xs"
                            placeholder={messages.clarifyOther}
                            value={text}
                            onChange={(e) => setText(e.target.value)}
                            disabled={busy}
                        />
                        <button
                            type="submit"
                            className="shinrai-btn shinrai-btn-primary px-2 py-1 text-xs"
                            disabled={busy || !text.trim()}
                        >
                            {messages.send}
                        </button>
                    </form>
                </>
            )}
        </div>
    );
}
