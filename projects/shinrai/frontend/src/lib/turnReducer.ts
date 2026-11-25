/**
 * turnReducer.ts — the SSE event switch as a pure function (P8·7 slice 1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The assistant page applies every ShinraiEvent to the streaming turn through
 * here; keeping it pure makes the event coverage reviewable and testable.
 */
import type { TraceTurn, ToolRow } from "@/components/trace/AgentThread";
import { parseApprovalDraft } from "@/components/trace/AgentThread";
import type { AnswerCitation, CitationVerification, PlanStep } from "@core-events";
import { parseRunStats } from "@/lib/runStats";
import { newTrajectory, trajectoryReduce } from "@core-trajectory";

export type AnyEvent = Record<string, unknown>;

/** Apply one event to the streaming assistant turn (pure — returns a new turn). */
export function reduceTurnEvent(turn: TraceTurn, ev: AnyEvent): TraceTurn {
    const next = reduceTurnFields(turn, ev);
    // The same frame also extends the turn's trajectory. Core builds one from these frames with the same function
    // and stores it with the answer, so the Trajectory view shows the same rows live and after a reload.
    const before = turn.trajectory ?? newTrajectory();
    const stamped = typeof ev.ts === "string" ? Date.parse(ev.ts) : Number.NaN;
    // Every frame Core emits carries its time. One that does not is placed at the last known moment of the run,
    // and skipped when the run has no moment yet (the reducer ignores a frame with no time).
    const at = Number.isFinite(stamped) ? stamped : before.t.started > 0 ? before.t.started + before.t.ms : Number.NaN;
    const trajectory = trajectoryReduce(before, ev, at);
    return trajectory === before ? next : { ...next, trajectory };
}

/** Everything a frame changes in the turn other than its trajectory. */
function reduceTurnFields(turn: TraceTurn, ev: AnyEvent): TraceTurn {
    const type = ev.type;
    switch (type) {
        case "text_delta":
            return typeof ev.delta === "string"
                ? { ...turn, content: turn.content + ev.delta }
                : turn;
        case "thinking_summary":
            return typeof ev.duration_ms === "number"
                ? { ...turn, thinkingMs: ev.duration_ms }
                : turn;
        case "thinking_delta":
            return typeof ev.delta === "string"
                ? { ...turn, thinking: (turn.thinking ?? "") + ev.delta }
                : turn;
        case "message":
            return typeof ev.content === "string"
                ? {
                      ...turn,
                      // Hermes may emit run.completed with output="" after streaming
                      // text_delta frames — never wipe accumulated answer text.
                      content: ev.content.length > 0 ? ev.content : turn.content,
                      persona: typeof ev.persona === "string" ? ev.persona : turn.persona,
                  }
                : turn;
        case "agent_sources":
            return Array.isArray(ev.citations)
                ? { ...turn, citations: ev.citations as AnswerCitation[] }
                : turn;
        case "citation_verification": {
            if (typeof ev.ref !== "number" || typeof ev.status !== "string") return turn;
            const next: TraceTurn = {
                ...turn,
                verifications: {
                    ...turn.verifications,
                    [ev.ref]: ev.status as CitationVerification,
                },
            };
            if (typeof ev.trust_score === "number") {
                next.trustScores = { ...turn.trustScores, [ev.ref]: ev.trust_score };
            }
            return next;
        }
        case "approval_draft": {
            const draft = parseApprovalDraft(ev);
            return draft ? { ...turn, drafts: [...turn.drafts, draft] } : turn;
        }
        case "agent_handover":
            return {
                ...turn,
                handover: {
                    from: String(ev.from_persona ?? ev.from ?? ""),
                    to: String(ev.to_persona ?? ev.to ?? ""),
                    reason: typeof ev.reason === "string" ? ev.reason : undefined,
                },
                persona: String(ev.to_persona ?? ev.to ?? turn.persona),
            };
        case "agent_plan":
            return Array.isArray(ev.steps)
                ? { ...turn, planSteps: ev.steps as PlanStep[] }
                : turn;
        case "agent_plan_step":
            return {
                ...turn,
                planSteps: (turn.planSteps ?? []).map((s) =>
                    s.id === ev.id ? { ...s, status: ev.status as PlanStep["status"] } : s,
                ),
            };
        case "tool_call_start": {
            if (typeof ev.tool_id !== "string") return turn;
            const row: ToolRow = {
                tool_id: ev.tool_id,
                name: String(ev.name ?? ""),
                state: "running",
            };
            return { ...turn, tools: [...(turn.tools ?? []), row] };
        }
        case "tool_progress":
            return {
                ...turn,
                tools: (turn.tools ?? []).map((t) =>
                    t.tool_id === ev.tool_id
                        ? { ...t, note: typeof ev.note === "string" ? ev.note : t.note }
                        : t,
                ),
            };
        case "tool_call_done":
            return {
                ...turn,
                tools: (turn.tools ?? []).map((t) =>
                    t.tool_id === ev.tool_id
                        ? {
                              ...t,
                              state: ev.ok === false ? "failed" : "done",
                              elapsed_ms:
                                  typeof ev.elapsed_ms === "number" ? ev.elapsed_ms : undefined,
                              note: typeof ev.summary === "string" ? ev.summary : t.note,
                          }
                        : t,
                ),
            };
        case "clarify_request":
            return typeof ev.clarify_id === "string" &&
                typeof ev.question === "string" &&
                typeof ev.run_id === "string"
                ? {
                      ...turn,
                      clarify: {
                          run_id: ev.run_id,
                          clarify_id: ev.clarify_id,
                          question: ev.question,
                          choices: Array.isArray(ev.choices)
                              ? (ev.choices as string[])
                              : undefined,
                      },
                  }
                : turn;
        case "memories_used":
            return typeof ev.count === "number"
                ? {
                      ...turn,
                      memories: {
                          count: ev.count,
                          items: Array.isArray(ev.items)
                              ? (ev.items as { kind: string; preview: string }[])
                              : undefined,
                      },
                  }
                : turn;
        case "model_fallback":
            return { ...turn, notices: [...(turn.notices ?? []), "model_fallback"] };
        case "compacted":
            return { ...turn, notices: [...(turn.notices ?? []), "compacted"] };
        case "budget_exceeded":
            return { ...turn, notices: [...(turn.notices ?? []), "budget_exceeded"] };
        case "run_error":
            return {
                ...turn,
                error: typeof ev.message === "string" ? ev.message : "run error",
                streaming: false,
            };
        case "run_finished": {
            // The runtime's token usage and context reading ride the closing frame when it reports them.
            const runStats = parseRunStats(ev);
            return runStats ? { ...turn, streaming: false, runStats } : { ...turn, streaming: false };
        }
        default:
            return turn;
    }
}

/** Drop back-to-back empty assistant rows (eval/runtime retries can persist twice). */
export function dedupePersistedAssistantTurns<
    T extends { role: string; content?: string | null; seq?: number; persona?: string | null },
>(rows: T[]): T[] {
    // Generic so the caller keeps every field it passed in — narrowing the rows
    // here silently dropped the persisted citations on the way to hydration.
    const out: T[] = [];
    for (const row of rows) {
        const prev = out[out.length - 1];
        if (
            prev?.role === "assistant" &&
            row.role === "assistant" &&
            !(prev.content ?? "").trim() &&
            !(row.content ?? "").trim()
        ) {
            continue;
        }
        out.push(row);
    }
    return out;
}

/** Attach a resume turn without stacking a second empty assistant shell. */
export function mergeResumeTurn(
    prev: TraceTurn[],
    runId: string,
    createResume: (id: string, persona?: string) => TraceTurn,
    persona?: string,
): TraceTurn[] {
    const rid = `resume_${runId}`;
    if (prev.some((t) => t.id === rid)) return prev;

    const last = prev[prev.length - 1];
    const resume = createResume(rid, persona);

    if (last?.role === "assistant") {
        const empty = !(last.content ?? "").trim();
        if (empty || last.streaming) {
            return [
                ...prev.slice(0, -1),
                {
                    ...resume,
                    ...last,
                    id: rid,
                    streaming: true,
                    content: (last.content ?? "").trim() ? last.content : resume.content,
                    citations:
                        (last.citations?.length ?? 0) > 0
                            ? last.citations
                            : (resume.citations ?? []),
                    verifications: { ...(resume.verifications ?? {}), ...(last.verifications ?? {}) },
                    trustScores: { ...(resume.trustScores ?? {}), ...(last.trustScores ?? {}) },
                    clarify: last.clarify ?? resume.clarify,
                    tools: (last.tools?.length ?? 0) > 0 ? last.tools : (resume.tools ?? []),
                },
            ];
        }
        // Completed assistant + stale active-run marker — don't duplicate the bubble.
        return prev;
    }
    return [...prev, resume];
}

/** ui_control side-channel (toast/refetch/navigate) — not turn state. */
export function uiControlOf(ev: AnyEvent): { action: string; target?: string } | null {
    if (ev.type !== "ui_control" || typeof ev.action !== "string") return null;
    return { action: ev.action, target: typeof ev.target === "string" ? ev.target : undefined };
}
