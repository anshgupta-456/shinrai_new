"use client";

import { CitationFlyIn } from "@/components/sources/CitationFlyIn";
import { CitationSourceStrip } from "@/components/sources/CitationSourceStrip";
import { citationsShown } from "@/lib/citations/citedRefs";
import type { AnswerCitation, ApprovalActionKind, CitationVerification, PlanStep } from "@core-events";
import { ApprovalCard, type ApprovalDraftView } from "@/components/approvals/ApprovalCard";
import { HandoverBanner, PlanWindow } from "@/components/trace/PlanWindow";
import { Markdown } from "@/components/trace/Markdown";
import { MemoriesChip, ToolCallRows, TurnNotices } from "@/components/trace/TraceChips";
import { useApp } from "@/lib/app-context";
import { personaLabel } from "@/lib/i18n";
import { answerClarify } from "@/lib/coreClient";
import { formatTokens, type RunStats } from "@/lib/runStats";
import type { TrajectoryState } from "@core-trajectory";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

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
    /** Client-only: when the assistant turn began streaming (for thinking duration). */
    thinkingStartedAt?: number;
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
    /** What the runtime measured for this answer (tokens, context use), when it reports it. */
    runStats?: RunStats;
    /** What the run did, step by step: built from the live frames, or read back from the stored turn. */
    trajectory?: TrajectoryState;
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
    /** Edit a user turn in place — resend truncates everything after it. */
    onEditUserTurn?: (turnId: string, newContent: string) => void;
    interactionDisabled?: boolean;
}

/** Fail-soft shape for turns hydrated from SSE/DB — never crash render on a partial row. */
function normalizeTurn(turn: TraceTurn, index: number): TraceTurn {
    const id = turn.id?.trim() ? turn.id : `turn_${index}`;
    return {
        ...turn,
        id,
        content: typeof turn.content === "string" ? turn.content : String(turn.content ?? ""),
        drafts: Array.isArray(turn.drafts) ? turn.drafts : [],
        citations: Array.isArray(turn.citations) ? turn.citations : [],
        verifications: turn.verifications && typeof turn.verifications === "object" ? turn.verifications : {},
        planSteps: Array.isArray(turn.planSteps) ? turn.planSteps : [],
    };
}

export function AgentThread({
    turns,
    activeSource,
    onCitationClick,
    onDraftResolved,
    onRetry,
    onEditUserTurn,
    interactionDisabled = false,
}: AgentThreadProps) {
    const { locale, messages } = useApp();
    const [editingTurnId, setEditingTurnId] = useState<string | null>(null);

    const anyStreaming = turns.some((t) => t.streaming);

    const flyInCitation = useMemo(() => {
        if (!activeSource) return null;
        const turn = turns.find((t) => t.id === activeSource.turnId);
        if (!turn) return null;
        const citation = turn.citations.find((c) => c.ref === activeSource.ref);
        if (!citation) return null;
        return {
            turn,
            citation,
            verification: turn.verifications[citation.ref],
            trustScore: turn.trustScores?.[citation.ref],
        };
    }, [activeSource, turns]);

    return (
        <div className="flex flex-col gap-6">
            <span className="sr-only" role="status" aria-live="polite">
                {anyStreaming ? messages.streamingStatus : ""}
            </span>
            {turns.map((turn, index) => {
                const safe = normalizeTurn(turn, index);
                const activeRef =
                    activeSource?.turnId === safe.id ? activeSource.ref : null;

                return (
                <article key={`${safe.id}-${index}`} className="group/turn space-y-3">
                    {safe.handover && (
                        <HandoverBanner
                            from={safe.handover.from}
                            to={safe.handover.to}
                            reason={safe.handover.reason}
                        />
                    )}
                    {safe.planSteps.length > 0 && <PlanWindow steps={safe.planSteps} />}
                    {safe.role === "assistant" && safe.tools && safe.tools.length > 0 && (
                        <details className="shinrai-card mb-2 overflow-hidden">
                            <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-[var(--color-muted)] marker:content-none [&::-webkit-details-marker]:hidden">
                                {messages.agentTools} ({safe.tools.length})
                            </summary>
                            <div className="border-t border-[var(--line)] px-3 py-2">
                                <ToolCallRows tools={safe.tools} />
                            </div>
                        </details>
                    )}
                    {safe.role === "user" ? (
                        <>
                            <div className="rounded-xl px-4 py-3.5 chat-bubble-user">
                                {editingTurnId === safe.id ? (
                                    <UserTurnEditor
                                        initial={safe.content}
                                        cancelLabel={messages.cancelEdit}
                                        sendLabel={messages.send}
                                        disabled={interactionDisabled || anyStreaming}
                                        onCancel={() => setEditingTurnId(null)}
                                        onSubmit={(text) => {
                                            setEditingTurnId(null);
                                            onEditUserTurn?.(safe.id, text);
                                        }}
                                    />
                                ) : (
                                    <div className="prose-user whitespace-pre-wrap">{safe.content}</div>
                                )}
                            </div>
                            {editingTurnId !== safe.id &&
                                !interactionDisabled &&
                                !anyStreaming && (
                                    <div className="flex justify-end gap-0.5 opacity-0 transition-opacity duration-150 group-hover/turn:opacity-100">
                                        <BubbleIconButton
                                            label={messages.copyAnswer}
                                            onClick={() => void navigator.clipboard.writeText(safe.content)}
                                        >
                                            <IconCopy />
                                        </BubbleIconButton>
                                        {onEditUserTurn && (
                                            <BubbleIconButton
                                                label={messages.editMessage}
                                                title={messages.editResendHint}
                                                onClick={() => setEditingTurnId(safe.id)}
                                            >
                                                <IconEdit />
                                            </BubbleIconButton>
                                        )}
                                    </div>
                                )}
                        </>
                    ) : (
                    <div className="rounded-xl px-4 py-3.5 chat-bubble-assistant shinrai-card">
                        {safe.persona && (
                            <p className="mb-2 text-xs font-medium text-[var(--color-muted)]">
                                {personaLabel(locale, safe.persona)}
                            </p>
                        )}
                        <div className={`prose-assistant ${safe.streaming ? "stream-caret" : ""}`}>
                            {safe.content ? (
                                <Markdown
                                    content={safe.content}
                                    citations={safe.citations}
                                    verifications={safe.verifications}
                                    trustScores={safe.trustScores}
                                    activeRef={activeRef}
                                    onCitationClick={(ref) => onCitationClick(safe.id, ref)}
                                />
                            ) : safe.streaming ? null : (
                                <p className="text-sm text-[var(--color-muted)]">{messages.emptyAnswer}</p>
                            )}
                        </div>
                        {!safe.streaming && safe.content && (
                            <div className="mt-2 flex gap-1 opacity-0 transition-opacity duration-150 group-hover/turn:opacity-100">
                                <button
                                    type="button"
                                    aria-label={messages.copyAnswer}
                                    title={messages.copyAnswer}
                                    className="rounded px-1.5 py-0.5 text-xs text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)] hover:text-[var(--fg)]"
                                    onClick={() => void navigator.clipboard.writeText(safe.content)}
                                >
                                    ⧉ {messages.copyAnswer}
                                </button>
                                {onRetry && (
                                    <button
                                        type="button"
                                        aria-label={messages.retryAnswer}
                                        title={messages.retryAnswer}
                                        className="rounded px-1.5 py-0.5 text-xs text-[var(--color-muted)] hover:bg-[color-mix(in_srgb,var(--line)_50%,transparent)] hover:text-[var(--fg)]"
                                        onClick={() => onRetry(safe.id)}
                                    >
                                        ↻ {messages.retryAnswer}
                                    </button>
                                )}
                            </div>
                        )}
                        {safe.memories && <MemoriesChip memories={safe.memories} />}
                        {safe.notices && safe.notices.length > 0 && <TurnNotices notices={safe.notices} />}
                        {safe.streaming && !safe.content && (
                            <p className="thinking-shimmer text-xs text-[var(--color-muted)]">
                                {messages.thinkingNow}
                            </p>
                        )}
                        {!safe.streaming && (typeof safe.thinkingMs === "number" || safe.thinking) && (
                            <p className="thought-duration">
                                <ClockGlyph />
                                {typeof safe.thinkingMs === "number" ? (
                                    <ThoughtDurationLabel seconds={(safe.thinkingMs / 1000).toFixed(0)} template={messages.thoughtFor} />
                                ) : (
                                    messages.thought
                                )}
                            </p>
                        )}
                        {!safe.streaming && safe.runStats?.usage && (
                            <p className="thought-duration run-tokens tabular">
                                <TokensGlyph />
                                {messages.runTokens
                                    .replace("{in}", formatTokens(safe.runStats.usage.inputTokens))
                                    .replace("{out}", formatTokens(safe.runStats.usage.outputTokens))}
                                {(safe.runStats.context?.steps ?? 0) > 1 &&
                                    ` · ${messages.runSteps.replace("{n}", String(safe.runStats.context?.steps))}`}
                            </p>
                        )}
                        {safe.error && (
                            <div className="turn-error" role="alert">
                                <span className="turn-error__message">{safe.error}</span>
                                {onRetry && (
                                    <button
                                        type="button"
                                        className="turn-error__retry"
                                        aria-label={messages.retryAnswer}
                                        onClick={() => onRetry(safe.id)}
                                    >
                                        ↻ {messages.retryAnswer}
                                    </button>
                                )}
                            </div>
                        )}
                    </div>
                    )}
                    {safe.role === "assistant" && !safe.streaming && citationsShown(safe.content, safe.citations, safe.verifications).length > 0 && (
                        <CitationSourceStrip
                            citations={citationsShown(safe.content, safe.citations, safe.verifications)}
                            activeRef={activeRef}
                            verifications={safe.verifications}
                            trustScores={safe.trustScores}
                            onSelect={(ref) => onCitationClick(safe.id, ref)}
                        />
                    )}
                    {safe.clarify && (
                        <ClarifyCard turnId={safe.id} clarify={safe.clarify} />
                    )}
                    {safe.drafts.map((d) => (
                        <ApprovalCard
                            key={d.draft_id}
                            draft={d}
                            onResolved={(draftId) => onDraftResolved(safe.id, draftId)}
                        />
                    ))}
                </article>
                );
            })}
            {flyInCitation && (
                <CitationFlyIn
                    citation={flyInCitation.citation}
                    verification={flyInCitation.verification}
                    trustScore={flyInCitation.trustScore}
                    onClose={() => onCitationClick(flyInCitation.turn.id, flyInCitation.citation.ref)}
                />
            )}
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


function ClockGlyph() {
    return (
        <svg
            className="thought-duration__icon"
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden
        >
            <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.75" />
            <path d="M12 7v5l3 2" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
        </svg>
    );
}

/** Small stacked-bars mark for the answer's token line. */
function TokensGlyph() {
    return (
        <svg className="thought-duration__icon" width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden>
            <path d="M5 19V11M12 19V5M19 19v-5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
    );
}

/** Renders thoughtFor with the seconds in tabular-nums without breaking EN/JA templates. */
function ThoughtDurationLabel({ template, seconds }: { template: string; seconds: string }) {
    const parts = template.split("{s}");
    if (parts.length === 1) return <>{template}</>;
    return (
        <>
            {parts[0]}
            <span className="tabular">{seconds}</span>
            {parts.slice(1).join("{s}")}
        </>
    );
}

function BubbleIconButton({
    label,
    title,
    onClick,
    children,
}: {
    label: string;
    title?: string;
    onClick: () => void;
    children: ReactNode;
}) {
    return (
        <button
            type="button"
            aria-label={label}
            title={title ?? label}
            className="rounded-md p-1.5 text-[var(--color-muted)] transition-colors hover:bg-[color-mix(in_srgb,var(--line)_45%,transparent)] hover:text-[var(--fg)]"
            onClick={onClick}
        >
            {children}
        </button>
    );
}

function IconCopy() {
    return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
            <rect x="9" y="9" width="11" height="11" rx="2" stroke="currentColor" strokeWidth="1.75" />
            <path
                d="M6 15H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v1"
                stroke="currentColor"
                strokeWidth="1.75"
            />
        </svg>
    );
}

function IconEdit() {
    return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
            <path
                d="M4 20h4l10.5-10.5a2.1 2.1 0 0 0-3-3L5 17v3Z"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinejoin="round"
            />
            <path d="M13.5 6.5l3 3" stroke="currentColor" strokeWidth="1.75" />
        </svg>
    );
}

function UserTurnEditor({
    initial,
    cancelLabel,
    sendLabel,
    disabled,
    onCancel,
    onSubmit,
}: {
    initial: string;
    cancelLabel: string;
    sendLabel: string;
    disabled?: boolean;
    onCancel: () => void;
    onSubmit: (text: string) => void;
}) {
    const [text, setText] = useState(initial);
    const taRef = useRef<HTMLTextAreaElement>(null);

    useEffect(() => {
        const el = taRef.current;
        if (!el) return;
        el.style.height = "auto";
        el.style.height = `${Math.min(el.scrollHeight, 280)}px`;
    }, [text]);

    useEffect(() => {
        taRef.current?.focus();
        const len = taRef.current?.value.length ?? 0;
        taRef.current?.setSelectionRange(len, len);
    }, []);

    return (
        <div className="space-y-2">
            <textarea
                ref={taRef}
                value={text}
                disabled={disabled}
                rows={1}
                className="w-full resize-none bg-transparent text-[length:inherit] leading-relaxed text-[var(--fg)] outline-none"
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                    if (e.key === "Escape") {
                        e.preventDefault();
                        onCancel();
                    }
                    if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        const trimmed = text.trim();
                        if (trimmed && !disabled) onSubmit(trimmed);
                    }
                }}
            />
            <div className="flex justify-end gap-1">
                <button
                    type="button"
                    className="rounded-md px-2 py-1 text-xs text-[var(--color-muted)] hover:text-[var(--fg)]"
                    disabled={disabled}
                    onClick={onCancel}
                >
                    {cancelLabel}
                </button>
                <button
                    type="button"
                    className="rounded-md bg-[var(--accent)] px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
                    disabled={disabled || !text.trim()}
                    onClick={() => {
                        const trimmed = text.trim();
                        if (trimmed) onSubmit(trimmed);
                    }}
                >
                    {sendLabel}
                </button>
            </div>
        </div>
    );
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
        <div className="shinrai-card clarify-card mt-2 border-[var(--color-gold)] bg-[var(--surface)] p-3 text-sm text-[var(--fg)]">
            <p className="mb-2 font-medium text-[var(--fg)]">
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
                            className="min-w-0 flex-1 rounded-lg border border-[var(--line)] bg-[var(--surface)] px-2 py-1 text-xs text-[var(--fg)]"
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
