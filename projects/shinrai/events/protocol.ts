/**
 * protocol.ts — THE SHINRAI typed event bus (信頼).
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is the ONE serializer contract shared by every layer:
 *   hermes agent runtime  →  BE SSE emitter  →  Next.js FE.
 * The SSE emitter is the ONLY place a `ShinraiEvent` is turned into a wire
 * frame; the FE imports these types (`@core-events`) and never re-parses an
 * answer string. AG-UI-aligned member naming; odysseus SSE vocabulary for the
 * honest-transparency frames (DESIGN-V2 §1.5).
 *
 * ── WIRE-COMPAT INVARIANT (mirrors the moat union doctrine) ──────────────
 * The union is APPEND-ONLY. New members and new OPTIONAL fields may be added;
 * existing members and required fields MUST NEVER change shape or be removed —
 * an older FE must keep decoding a newer BE's stream (it ignores unknown
 * members) and a newer FE must keep decoding an older BE's stream. Treat every
 * member below as frozen the moment it ships. Members flagged `ADDITIVE` are
 * the SHINRAI-core/odysseus extensions layered on the base AG-UI set; the same
 * append-only rule binds them.
 *
 * The bus carries RAW content. The persona / language (EN⟂JA) / hybrid-grounding
 * policy lives upstream in the agent runtime and Core directives — never here.
 *
 * No runtime deps: type-only + two const arrays + one assert guard. The single
 * import is the moat `ApprovalActionKind` (re-exported), so the approval frames
 * reference the SAME frozen 10-member union the HMAC signer mints against.
 */
import type { ApprovalActionKind } from "../moat/hmac/agentApprovals.types.ts";

/** Re-export so FE/BE can `import { ApprovalActionKind } from "@core-events"`. */
export type { ApprovalActionKind };

// ───────────────────────────── shared sub-types ─────────────────────────────

/** A persona key (tenant×product agent identity), e.g. "inbox" | "calendar" |
 *  "knowledge" | "grading" | "exams" | "orchestrator". An opaque stable token;
 *  the FE maps it to a localized label (the bus never carries display text). */
export type PersonaKey = string;

/** Status of one step in an `agent_plan` (the docked live plan window). */
export type PlanStepStatus = "pending" | "active" | "done" | "skipped" | "failed";

/** One step of a cross-domain plan (gather→produce→act). */
export interface PlanStep {
    /** Stable id; `agent_plan_step` updates target it. */
    id: string;
    /** Raw step label (language already resolved upstream). */
    label: string;
    /** The persona that owns this step (for per-step attribution). */
    persona: PersonaKey;
    status: PlanStepStatus;
}

/** Per-citation verification verdict from the second-pass judge (§6.6). */
export type CitationVerification = "supported" | "partial" | "unsupported";

/**
 * AnswerCitation — the TRUST differentiator (DESIGN-V2 §6.3). Resolved entirely
 * BE-side by the citation ladder; the FE deep-links from it and highlights the
 * quoted excerpt in the stored original (pdf.js text layer) — it NEVER re-parses
 * the answer string.
 */
export interface AnswerCitation {
    /** The `[n]` marker the genius cited in the answer. 1-based, contiguous. */
    ref: number;
    /** Source document id (ns-scoped). */
    document_id: string;
    /** Human title for the Sources panel (BE-derived; raw, language upstream). */
    title: string;
    /** The elected chunk (or table region) backing this marker. */
    chunk_id: string;
    /** Ordinal of the chunk within its document. */
    chunk_index: number;
    /** 1-based displayed-page span. */
    page_start: number;
    page_end: number;
    /** Character span within the document text (for phrase anchoring). */
    char_start: number;
    char_end: number;
    /** Whether the evidence is a prose chunk or a table region. */
    evidence_type: "chunk" | "table";
    /** Index of the table within the document when evidence_type === "table". */
    table_index?: number;
    /** Chunk excerpt the genius cited; FE highlights this quote in the source PDF. */
    quote: string;
    /** Optional pre-resolved verdict; a later `citation_verification` may refine. */
    verification?: CitationVerification;
}

// ───────────────────────────── base envelope ────────────────────────────────

/**
 * Every frame is a `{ type, seq?, ts? }` envelope. The EMITTER stamps `seq`
 * (monotone per run, for ordering/idempotency) and `ts` (ISO-8601). They are
 * optional on the producer side (hermes/Core may emit pre-stamp) and present
 * on the wire after the emitter runs.
 */
export interface ShinraiEventBase {
    type: string;
    /** Monotone sequence number within a run; the emitter assigns it. */
    seq?: number;
    /** ISO-8601 emit timestamp; the emitter assigns it. */
    ts?: string;
}

// ─────────────────────────────── lifecycle ──────────────────────────────────

/** EMIT: runtime, once per turn. FE: opens a fresh assistant turn + trace. */
export interface RunStartedEvent extends ShinraiEventBase {
    type: "run_started";
    run_id: string;
    /** The persona that will answer (orchestrator may hand over later). */
    persona?: PersonaKey;
}

/** Token accounting for one finished run, when the runtime reports it. */
export interface RunUsage {
    /** Prompt tokens, summed over the run's model steps. */
    input_tokens: number;
    /** Tokens the model wrote, summed over the run's model steps. */
    output_tokens: number;
}

/** How full the model's context window is after a run, and what was trimmed to keep it inside. */
export interface RunContext {
    /** The conversation as the model last saw it, plus what it then wrote. */
    used_tokens: number;
    /** The model's context window. */
    window_tokens: number;
    /** Model steps the run took (a tool call and its answer are two). */
    steps?: number;
    /** Earlier exchanges of the conversation left out because they did not fit. */
    history_dropped?: number;
    /** Tool results shortened to their head and tail because they were too long. */
    results_pruned?: number;
}

/** EMIT: runtime, once on clean completion. FE: closes the turn, stops spinner;
 *  with `usage` / `context` (optional, runtime-reported) it also shows the
 *  answer's token line and updates the composer's context meter. */
export interface RunFinishedEvent extends ShinraiEventBase {
    type: "run_finished";
    run_id: string;
    usage?: RunUsage;
    context?: RunContext;
}

/** EMIT: runtime/Core on a fatal turn error. FE: renders an inline error +
 *  "Try again". `code` is machine-readable for retry/telemetry; `message` is
 *  human (raw; localized upstream). FAIL-CLOSED — a run_error ends the turn. */
export interface RunErrorEvent extends ShinraiEventBase {
    type: "run_error";
    run_id?: string;
    code: string;
    message: string;
}

// ───────────────────────────── streaming text ───────────────────────────────

/** EMIT: runtime per output token. FE: appends to the live answer body. ADDITIVE
 *  note: token streaming — no message_id needed; one assistant turn per run. */
export interface TextDeltaEvent extends ShinraiEventBase {
    type: "text_delta";
    delta: string;
}

/** EMIT: runtime when the assistant turn finalizes. FE: replaces the streamed
 *  body with the canonical `content` (the store-of-record for the turn). */
export interface MessageEvent extends ShinraiEventBase {
    type: "message";
    role: "assistant";
    content: string;
    persona?: PersonaKey;
}

// ──────────────────────────────── thinking ──────────────────────────────────

/** EMIT: runtime, scrubbed CoT deltas (think_scrubber-cleaned). FE: streams into
 *  the collapsible thinking strip — NEVER into the answer body. */
export interface ThinkingDeltaEvent extends ShinraiEventBase {
    type: "thinking_delta";
    delta: string;
}

/** EMIT: runtime when a thinking phase closes. FE: collapses to
 *  "Thought for Ns · Done" using `duration_ms`. ADDITIVE (odysseus pattern). */
export interface ThinkingSummaryEvent extends ShinraiEventBase {
    type: "thinking_summary";
    duration_ms: number;
    /** Optional one-line gist (raw). */
    summary?: string;
}

// ───────────────────────────────── tools ────────────────────────────────────

/** EMIT: runtime when a tool starts. FE: opens a tool row in the agent-thread
 *  trace (name + the "why" rationale + live wave). */
export interface ToolCallStartEvent extends ShinraiEventBase {
    type: "tool_call_start";
    /** Stable id correlating start/progress/done. */
    tool_id: string;
    name: string;
    /** Why the agent chose this tool (raw). */
    why?: string;
    persona?: PersonaKey;
}

/** EMIT: runtime mid-tool. FE: updates the open tool row (note + optional pct).
 *  ADDITIVE (odysseus honest-transparency frame). */
export interface ToolProgressEvent extends ShinraiEventBase {
    type: "tool_progress";
    tool_id: string;
    name: string;
    /** Free-text progress note (raw). */
    note?: string;
    /** 0..100 completion, when knowable. */
    pct?: number;
}

/** EMIT: runtime when a tool returns. FE: marks the row ✓/✗, shows elapsed +
 *  collapsible summary. `ok=false` is a tool failure (not a fatal run error). */
export interface ToolCallDoneEvent extends ShinraiEventBase {
    type: "tool_call_done";
    tool_id: string;
    name: string;
    ok: boolean;
    elapsed_ms: number;
    /** Result gist (raw); expandable in the trace. */
    summary?: string;
}

// ───────────────────────────── agent mesh (core) ────────────────────────────
// The SHINRAI-core innovation. The orchestrator swaps persona+scope on ONE
// shared loop; these frames make the mesh VISIBLE. All ADDITIVE — built on OUR
// bus (hermes needs no patch).

/** EMIT: orchestrator when routing a turn to another persona. FE: renders a
 *  handover chip in the trace ("Inbox → Calendar: needs the meeting time"). */
export interface AgentHandoverEvent extends ShinraiEventBase {
    type: "agent_handover";
    from_persona: PersonaKey;
    to_persona: PersonaKey;
    /** Why the handover happened (raw). */
    reason: string;
}

/** EMIT: orchestrator at plan time (pure heuristic, pre-genius). FE: renders the
 *  docked live PLAN window (gather→produce→act, per-step persona attribution). */
export interface AgentPlanEvent extends ShinraiEventBase {
    type: "agent_plan";
    steps: PlanStep[];
}

/** EMIT: orchestrator as a plan step advances. FE: flips that step's status in
 *  the live plan window WITHOUT re-sending the whole plan. */
export interface AgentPlanStepEvent extends ShinraiEventBase {
    type: "agent_plan_step";
    id: string;
    status: PlanStepStatus;
}

// ─────────────────────────── sources / TRUST (§6) ───────────────────────────

/** EMIT: BE grounding, once per turn, after the citation ladder resolves. FE:
 *  renders the Sources panel + makes each `[n]` pill deep-link (page PNG + bbox
 *  overlay). The cited numbers in the answer MUST match `citations[].ref`. */
export interface AgentSourcesEvent extends ShinraiEventBase {
    type: "agent_sources";
    citations: AnswerCitation[];
    /** Optional aggregate trust score (0..1) over all cited claims. */
    trust_score?: number;
}

/** EMIT: BE verifier (default-ON second-pass judge), per citation. FE: stamps
 *  the citation's supported/partial/unsupported badge + may update trust. */
export interface CitationVerificationEvent extends ShinraiEventBase {
    type: "citation_verification";
    ref: number;
    status: CitationVerification;
    /** Per-citation confidence (0..1). */
    trust_score?: number;
}

// ──────────────────────────── the MOAT surface ──────────────────────────────
// The HMAC approve-then-send gate. Core copies the genius-signed token
// BYTE-INTACT — it is NEVER re-signed here (sacred invariant #1). The token's
// signature is the only authorization.

/** EMIT: a SHINRAI write tool (mint-only handler) → Core proxy. FE: renders the
 *  approval card (the ONLY execution path; visually dominant over ask_user). */
export interface ApprovalDraftEvent extends ShinraiEventBase {
    type: "approval_draft";
    draft_id: string;
    /** One of the frozen 10 — references the moat union directly. */
    action_kind: ApprovalActionKind;
    /** Card title (raw). */
    title: string;
    /** Card summary (raw). */
    summary: string;
    /** The genius-signed HMAC token — OMITTED from SSE (DB-only); present
     *  only in internal frames / test harnesses. */
    token?: string;
    /** ISO-8601 expiry (mirrors the token's expires_at). */
    expires_at: string;
}

/** EMIT: Core after `POST /agent/approve` lands (or the draft rejects/expires).
 *  FE: clears the card from the pending queue + reflects the outcome.
 *  STATUS (audit 2026-06-12): RESERVED — no emitter yet; resolution currently
 *  travels via the POST response + approvals refetch. Kept for wire-compat
 *  (append-only union); wire an SSE emitter before relying on it. */
export interface ApprovalResolvedEvent extends ShinraiEventBase {
    type: "approval_resolved";
    draft_id: string;
    outcome: "approved" | "rejected" | "expired";
}

// ────────────────── memory / context transparency (odysseus) ────────────────
// Honest-transparency frames — the user SEES what context shaped the answer.
// All ADDITIVE.

/** EMIT: runtime when recalled memory is injected (as UNTRUSTED, §1.3). FE:
 *  shows a "used N memories" chip with optional previews. */
export interface MemoriesUsedEvent extends ShinraiEventBase {
    type: "memories_used";
    count: number;
    items?: Array<{ kind: string; preview: string }>;
}

/** EMIT: runtime/transport when the model endpoint degrades/falls back (e.g.
 *  primary → fallback endpoint; NO TIERS — DECISIONS-2026-06-10 #6). FE:
 *  shows a subtle "answered with <to>" note. */
export interface ModelFallbackEvent extends ShinraiEventBase {
    type: "model_fallback";
    from: string;
    to: string;
    reason: string;
}

/** EMIT: context engine when the prompt was compacted. FE: shows a "compacted
 *  N→M tokens" transparency note. */
export interface CompactedEvent extends ShinraiEventBase {
    type: "compacted";
    tokens_before: number;
    tokens_after: number;
}

/** EMIT: runtime when a budget ceiling was hit. FE: surfaces it honestly (the
 *  answer may be truncated). */
export interface BudgetExceededEvent extends ShinraiEventBase {
    type: "budget_exceeded";
    limit: number;
}

// ──────────────────────────────── UI control ────────────────────────────────

/** EMIT: BE after a tool effect lands (agent acts → cockpit updates). FE:
 *  refetches a cockpit, navigates, or toasts. `target`/`payload` are
 *  action-specific (e.g. refetch the calendar; navigate to a file). */
/** P9·2: the agent asks a structured mid-run question (the clarify tool).
 *  The run BLOCKS (fail-soft timeout) until POST /agent/clarify answers it. */
export interface ClarifyRequestEvent extends ShinraiEventBase {
    type: "clarify_request";
    run_id: string;
    clarify_id: string;
    question: string;
    /** ≤4 options; absent → free-text answer expected */
    choices?: string[];
}

/** STATUS (audit 2026-06-12): RESERVED — the FE consumes this (uiControlOf in
 *  the assistant page) but no BE path emits it yet. Kept for wire-compat
 *  (append-only union). */
export interface UiControlEvent extends ShinraiEventBase {
    type: "ui_control";
    action: "refetch" | "navigate" | "toast";
    /** Cockpit/route/resource the action applies to. */
    target?: string;
    /** Free-form action payload. */
    payload?: Record<string, unknown>;
}

// ───────────────────────── workspace runtime (WR-1) ─────────────────────────
// ADDITIVE — Workspace Lifecycle events. FE ignores unknown; older BE won't emit.

/** Base fields shared by WR-1 workspace_* frames. */
export interface WorkspaceEventBase extends ShinraiEventBase {
    /** Opaque workspace id (ns-scoped). */
    workspace_id: string;
    /** Stable event id for consumer idempotency. */
    event_id?: string;
}

/** EMIT: after durable workspace create. */
export interface WorkspaceCreatedEvent extends WorkspaceEventBase {
    type: "workspace_created";
}

/** EMIT: open succeeds (session attached). */
export interface WorkspaceOpenedEvent extends WorkspaceEventBase {
    type: "workspace_opened";
    session_id?: string;
}

/** EMIT: close completes. */
export interface WorkspaceClosedEvent extends WorkspaceEventBase {
    type: "workspace_closed";
}

/** EMIT: suspend completes. */
export interface WorkspacePausedEvent extends WorkspaceEventBase {
    type: "workspace_paused";
}

/** EMIT: restore/resume completes. */
export interface WorkspaceResumedEvent extends WorkspaceEventBase {
    type: "workspace_resumed";
    session_id?: string;
}

/** EMIT: destroy completes (soft tombstone). */
export interface WorkspaceDestroyedEvent extends WorkspaceEventBase {
    type: "workspace_destroyed";
}

/** EMIT: lifecycle failure. */
export interface WorkspaceFailedEvent extends WorkspaceEventBase {
    type: "workspace_failed";
    reason?: string;
}

// ───────────────────────── workspace projects (WR-2) ────────────────────────
// ADDITIVE — Projects + Workspace Graph metadata events.

export interface ProjectCreatedEvent extends WorkspaceEventBase {
    type: "project_created";
    project_id?: string;
}

export interface ProjectUpdatedEvent extends WorkspaceEventBase {
    type: "project_updated";
    project_id?: string;
}

export interface ProjectArchivedEvent extends WorkspaceEventBase {
    type: "project_archived";
    project_id?: string;
}

export interface ProjectRestoredEvent extends WorkspaceEventBase {
    type: "project_restored";
    project_id?: string;
}

export interface ProjectDeletedEvent extends WorkspaceEventBase {
    type: "project_deleted";
    project_id?: string;
}

export interface ArtifactAttachedEvent extends WorkspaceEventBase {
    type: "artifact_attached";
    project_id?: string;
    artifact_ref_id?: string;
}

export interface ArtifactDetachedEvent extends WorkspaceEventBase {
    type: "artifact_detached";
    project_id?: string;
    artifact_ref_id?: string;
}

export interface RelationshipCreatedEvent extends WorkspaceEventBase {
    type: "relationship_created";
    project_id?: string;
    relationship_id?: string;
}

export interface RelationshipRemovedEvent extends WorkspaceEventBase {
    type: "relationship_removed";
    project_id?: string;
    relationship_id?: string;
}

// ───────────────────────── persistent agents (WR-3) ─────────────────────────
// ADDITIVE — orchestration-only agent lifecycle events.

export interface AgentCreatedEvent extends WorkspaceEventBase {
    type: "agent_created";
    agent_id?: string;
}

export interface AgentStartedEvent extends WorkspaceEventBase {
    type: "agent_started";
    agent_id?: string;
    session_id?: string;
}

export interface AgentPausedEvent extends WorkspaceEventBase {
    type: "agent_paused";
    agent_id?: string;
}

export interface AgentResumedEvent extends WorkspaceEventBase {
    type: "agent_resumed";
    agent_id?: string;
    session_id?: string;
}

export interface AgentCheckpointedEvent extends WorkspaceEventBase {
    type: "agent_checkpointed";
    agent_id?: string;
    checkpoint_id?: string;
}

export interface AgentRestoredEvent extends WorkspaceEventBase {
    type: "agent_restored";
    agent_id?: string;
}

export interface AgentCancelledEvent extends WorkspaceEventBase {
    type: "agent_cancelled";
    agent_id?: string;
}

export interface AgentCompletedEvent extends WorkspaceEventBase {
    type: "agent_completed";
    agent_id?: string;
}

export interface AgentFailedEvent extends WorkspaceEventBase {
    type: "agent_failed";
    agent_id?: string;
    reason?: string;
}

export interface AgentDestroyedEvent extends WorkspaceEventBase {
    type: "agent_destroyed";
    agent_id?: string;
}

// ───────────────────────── workspace scheduler (WR-4) ───────────────────────
// ADDITIVE — orchestration task queue events (never inference).

export interface TaskCreatedEvent extends WorkspaceEventBase {
    type: "task_created";
    task_id?: string;
}

export interface TaskStartedEvent extends WorkspaceEventBase {
    type: "task_started";
    task_id?: string;
}

export interface TaskWaitingEvent extends WorkspaceEventBase {
    type: "task_waiting";
    task_id?: string;
    reason?: string;
}

export interface TaskRetryEvent extends WorkspaceEventBase {
    type: "task_retry";
    task_id?: string;
    retry_count?: number;
    reason?: string;
}

export interface TaskPausedEvent extends WorkspaceEventBase {
    type: "task_paused";
    task_id?: string;
}

export interface TaskResumedEvent extends WorkspaceEventBase {
    type: "task_resumed";
    task_id?: string;
}

export interface TaskCompletedEvent extends WorkspaceEventBase {
    type: "task_completed";
    task_id?: string;
}

export interface TaskCancelledEvent extends WorkspaceEventBase {
    type: "task_cancelled";
    task_id?: string;
}

export interface TaskFailedEvent extends WorkspaceEventBase {
    type: "task_failed";
    task_id?: string;
    reason?: string;
}

// ───────────────────────── recipe runtime (WR-5) ────────────────────────────
// ADDITIVE — deterministic SIL recipe execution events (no multi-agent).

export interface RecipeValidatedEvent extends WorkspaceEventBase {
    type: "recipe_validated";
    run_id?: string;
    recipe_id?: string;
}

export interface RecipeStartedEvent extends WorkspaceEventBase {
    type: "recipe_started";
    run_id?: string;
    recipe_id?: string;
}

export interface RecipeProgressEvent extends WorkspaceEventBase {
    type: "recipe_progress";
    run_id?: string;
    phase?: string;
}

export interface RecipeCompletedEvent extends WorkspaceEventBase {
    type: "recipe_completed";
    run_id?: string;
    recipe_id?: string;
    sil_run_id?: string;
}

export interface RecipeFailedEvent extends WorkspaceEventBase {
    type: "recipe_failed";
    run_id?: string;
    reason?: string;
}

export interface RecipeCancelledEvent extends WorkspaceEventBase {
    type: "recipe_cancelled";
    run_id?: string;
}

// ───────────────────────── tool runtime (WR-6) ──────────────────────────────
// ADDITIVE — deterministic ToolPort-delegated tool invocations (no multi-agent).

export interface ToolInvocationAuthorizedEvent extends WorkspaceEventBase {
    type: "tool_invocation_authorized";
    invocation_id?: string;
    tool_ref?: string;
}

export interface ToolInvocationStartedEvent extends WorkspaceEventBase {
    type: "tool_invocation_started";
    invocation_id?: string;
    tool_ref?: string;
}

export interface ToolInvocationProgressEvent extends WorkspaceEventBase {
    type: "tool_invocation_progress";
    invocation_id?: string;
    phase?: string;
    pct?: number;
}

export interface ToolInvocationCompletedEvent extends WorkspaceEventBase {
    type: "tool_invocation_completed";
    invocation_id?: string;
    tool_ref?: string;
    sil_run_id?: string;
}

export interface ToolInvocationFailedEvent extends WorkspaceEventBase {
    type: "tool_invocation_failed";
    invocation_id?: string;
    reason?: string;
}

export interface ToolInvocationCancelledEvent extends WorkspaceEventBase {
    type: "tool_invocation_cancelled";
    invocation_id?: string;
}

// ─────────────────────── execution pipeline (WR-7) ──────────────────────────
// ADDITIVE — Scheduler → Recipe → Tool → ToolPort → SIL chain (no multi-agent).

export interface PipelineStartedEvent extends WorkspaceEventBase {
    type: "pipeline_started";
    pipeline_id?: string;
    task_id?: string;
}

export interface PipelineProgressEvent extends WorkspaceEventBase {
    type: "pipeline_progress";
    pipeline_id?: string;
    stage?: string;
    pct?: number;
}

export interface PipelineStageEvent extends WorkspaceEventBase {
    type: "pipeline_stage";
    pipeline_id?: string;
    stage?: string;
}

export interface PipelineCompletedEvent extends WorkspaceEventBase {
    type: "pipeline_completed";
    pipeline_id?: string;
    task_id?: string;
    sil_run_id?: string;
}

export interface PipelineFailedEvent extends WorkspaceEventBase {
    type: "pipeline_failed";
    pipeline_id?: string;
    reason?: string;
}

export interface PipelineCancelledEvent extends WorkspaceEventBase {
    type: "pipeline_cancelled";
    pipeline_id?: string;
}

// ──────────────────── multi-agent coordination (WR-8) ───────────────────────
// ADDITIVE — deterministic coordinator orchestration (no LLM planner / swarm).

export interface CoordinatorCreatedEvent extends WorkspaceEventBase {
    type: "coordinator_created";
    coordinator_id?: string;
}

export interface CoordinatorStartedEvent extends WorkspaceEventBase {
    type: "coordinator_started";
    coordinator_id?: string;
    session_id?: string;
}

export interface WorkerAssignedEvent extends WorkspaceEventBase {
    type: "worker_assigned";
    coordinator_id?: string;
    agent_id?: string;
    session_id?: string;
}

export interface WorkerUnassignedEvent extends WorkspaceEventBase {
    type: "worker_unassigned";
    coordinator_id?: string;
    agent_id?: string;
    session_id?: string;
}

export interface CoordinationStartedEvent extends WorkspaceEventBase {
    type: "coordination_started";
    coordinator_id?: string;
    session_id?: string;
}

export interface CoordinationCompletedEvent extends WorkspaceEventBase {
    type: "coordination_completed";
    coordinator_id?: string;
}

export interface CoordinationFailedEvent extends WorkspaceEventBase {
    type: "coordination_failed";
    coordinator_id?: string;
    reason?: string;
}

export interface CoordinationCancelledEvent extends WorkspaceEventBase {
    type: "coordination_cancelled";
    coordinator_id?: string;
}

// ──────────────────────────── the discriminated union ───────────────────────

/**
 * ShinraiEvent — the wire union. Discriminated on `type`. APPEND-ONLY.
 */
// ─────────────────────────── meeting live captions ──────────────────────────

/**
 * EMIT: Core, repeatedly per speech segment while a meeting is being captioned.
 * FE: renders ONE caption line per `segment_id`, replacing its text in place.
 *
 * The whole point of `segment_id` is that a growing utterance is one caption, not
 * three: "I think we should" → "I think we should change" → the final sentence all
 * carry the same id, and the FE must update rather than append. A partial is
 * provisional by construction and NEVER becomes durable transcript or context.
 */
export interface CaptionPartialEvent extends ShinraiEventBase {
    type: "caption_partial";
    meeting_id: string;
    segment_id: string;
    text: string;
    /** Seconds from meeting start — absolute, so the UI can align to a recording. */
    start_time: number;
    end_time: number;
    /** Diarization label ("S1") when known. Absent means genuinely unknown — the
     *  FE shows "Speaker" rather than inventing an identity. */
    speaker?: string;
}

/**
 * EMIT: Core once a speech segment is closed (VAD end-of-speech or session close).
 * FE: freezes that caption line. Core: only a FINAL segment is persisted and only
 * final text ever reaches the transcript or the context index.
 */
export interface CaptionFinalEvent extends ShinraiEventBase {
    type: "caption_final";
    meeting_id: string;
    segment_id: string;
    text: string;
    start_time: number;
    end_time: number;
    speaker?: string;
    /** Engine that produced it ("spark" | "sidecar") — observability, not behaviour. */
    engine?: string;
}

/** EMIT: Core when captioning degrades (ASR saturated/unavailable). FE: shows
 *  "Captioning temporarily unavailable" WITHOUT ending the meeting (§44). */
export interface CaptionStatusEvent extends ShinraiEventBase {
    type: "caption_status";
    meeting_id: string;
    /** "live" once captions flow again; "degraded" when the engine is refusing. */
    status: "live" | "degraded";
    /** Machine-readable reason on degrade (e.g. "asr_unavailable"). */
    code?: string;
}

export type ShinraiEvent =
    // lifecycle
    | RunStartedEvent
    | RunFinishedEvent
    | RunErrorEvent
    // streaming text
    | TextDeltaEvent
    | MessageEvent
    // thinking
    | ThinkingDeltaEvent
    | ThinkingSummaryEvent
    // tools
    | ToolCallStartEvent
    | ToolProgressEvent
    | ToolCallDoneEvent
    // agent mesh
    | AgentHandoverEvent
    | AgentPlanEvent
    | AgentPlanStepEvent
    // sources / TRUST
    | AgentSourcesEvent
    | CitationVerificationEvent
    // moat
    | ApprovalDraftEvent
    | ApprovalResolvedEvent
    // memory / context transparency
    | MemoriesUsedEvent
    | ModelFallbackEvent
    | CompactedEvent
    | BudgetExceededEvent
    // ui control
    | UiControlEvent
    // agent mesh (P9·2)
    | ClarifyRequestEvent
    // meeting live captions
    | CaptionPartialEvent
    | CaptionFinalEvent
    | CaptionStatusEvent
    // workspace runtime (WR-1)
    | WorkspaceCreatedEvent
    | WorkspaceOpenedEvent
    | WorkspaceClosedEvent
    | WorkspacePausedEvent
    | WorkspaceResumedEvent
    | WorkspaceDestroyedEvent
    | WorkspaceFailedEvent
    // workspace projects / graph (WR-2)
    | ProjectCreatedEvent
    | ProjectUpdatedEvent
    | ProjectArchivedEvent
    | ProjectRestoredEvent
    | ProjectDeletedEvent
    | ArtifactAttachedEvent
    | ArtifactDetachedEvent
    | RelationshipCreatedEvent
    | RelationshipRemovedEvent
    // persistent agents (WR-3)
    | AgentCreatedEvent
    | AgentStartedEvent
    | AgentPausedEvent
    | AgentResumedEvent
    | AgentCheckpointedEvent
    | AgentRestoredEvent
    | AgentCancelledEvent
    | AgentCompletedEvent
    | AgentFailedEvent
    | AgentDestroyedEvent
    // workspace scheduler (WR-4)
    | TaskCreatedEvent
    | TaskStartedEvent
    | TaskWaitingEvent
    | TaskRetryEvent
    | TaskPausedEvent
    | TaskResumedEvent
    | TaskCompletedEvent
    | TaskCancelledEvent
    | TaskFailedEvent
    // recipe runtime (WR-5)
    | RecipeValidatedEvent
    | RecipeStartedEvent
    | RecipeProgressEvent
    | RecipeCompletedEvent
    | RecipeFailedEvent
    | RecipeCancelledEvent
    // tool runtime (WR-6)
    | ToolInvocationAuthorizedEvent
    | ToolInvocationStartedEvent
    | ToolInvocationProgressEvent
    | ToolInvocationCompletedEvent
    | ToolInvocationFailedEvent
    | ToolInvocationCancelledEvent
    // execution pipeline (WR-7)
    | PipelineStartedEvent
    | PipelineProgressEvent
    | PipelineStageEvent
    | PipelineCompletedEvent
    | PipelineFailedEvent
    | PipelineCancelledEvent
    // multi-agent coordination (WR-8)
    | CoordinatorCreatedEvent
    | CoordinatorStartedEvent
    | WorkerAssignedEvent
    | WorkerUnassignedEvent
    | CoordinationStartedEvent
    | CoordinationCompletedEvent
    | CoordinationFailedEvent
    | CoordinationCancelledEvent;

/** The `type` literal of every member — for narrowing helpers + validation. */
export type ShinraiEventType = ShinraiEvent["type"];

/**
 * SHINRAI_EVENT_TYPES — the exhaustive runtime mirror of the union's `type`
 * literals. APPEND-ONLY (keep in lockstep with the union). Used by
 * `assertShinraiEvent` and any FE allow-list. The `satisfies` clause makes the
 * compiler fail if a literal here is not a real member type.
 */
export const SHINRAI_EVENT_TYPES = [
    "run_started",
    "run_finished",
    "run_error",
    "text_delta",
    "message",
    "thinking_delta",
    "thinking_summary",
    "tool_call_start",
    "tool_progress",
    "tool_call_done",
    "agent_handover",
    "agent_plan",
    "agent_plan_step",
    "agent_sources",
    "citation_verification",
    "approval_draft",
    "approval_resolved",
    "memories_used",
    "model_fallback",
    "compacted",
    "budget_exceeded",
    "ui_control",
    "clarify_request",
    "caption_partial",
    "caption_final",
    "caption_status",
    "workspace_created",
    "workspace_opened",
    "workspace_closed",
    "workspace_paused",
    "workspace_resumed",
    "workspace_destroyed",
    "workspace_failed",
    "project_created",
    "project_updated",
    "project_archived",
    "project_restored",
    "project_deleted",
    "artifact_attached",
    "artifact_detached",
    "relationship_created",
    "relationship_removed",
    "agent_created",
    "agent_started",
    "agent_paused",
    "agent_resumed",
    "agent_checkpointed",
    "agent_restored",
    "agent_cancelled",
    "agent_completed",
    "agent_failed",
    "agent_destroyed",
    "task_created",
    "task_started",
    "task_waiting",
    "task_retry",
    "task_paused",
    "task_resumed",
    "task_completed",
    "task_cancelled",
    "task_failed",
    "recipe_validated",
    "recipe_started",
    "recipe_progress",
    "recipe_completed",
    "recipe_failed",
    "recipe_cancelled",
    "tool_invocation_authorized",
    "tool_invocation_started",
    "tool_invocation_progress",
    "tool_invocation_completed",
    "tool_invocation_failed",
    "tool_invocation_cancelled",
    "pipeline_started",
    "pipeline_progress",
    "pipeline_stage",
    "pipeline_completed",
    "pipeline_failed",
    "pipeline_cancelled",
    "coordinator_created",
    "coordinator_started",
    "worker_assigned",
    "worker_unassigned",
    "coordination_started",
    "coordination_completed",
    "coordination_failed",
    "coordination_cancelled",
] as const satisfies readonly ShinraiEventType[];

// ───────────────────────── the emitter-side guard ───────────────────────────

/** Set membership for O(1) `type` validation (no per-call array scan). */
const EVENT_TYPE_SET: ReadonlySet<string> = new Set(SHINRAI_EVENT_TYPES);

/** Thrown when a frame fails validation. Fail-closed: it never reaches the FE. */
export class MalformedShinraiEvent extends Error {
    constructor(message: string) {
        super(message);
        this.name = "MalformedShinraiEvent";
    }
}

function isObj(v: unknown): v is Record<string, unknown> {
    return v !== null && typeof v === "object" && !Array.isArray(v);
}
function reqStr(o: Record<string, unknown>, k: string, t: string): void {
    if (typeof o[k] !== "string") {
        throw new MalformedShinraiEvent(`${t}: "${k}" must be a string`);
    }
}
function reqNum(o: Record<string, unknown>, k: string, t: string): void {
    if (typeof o[k] !== "number" || !Number.isFinite(o[k] as number)) {
        throw new MalformedShinraiEvent(`${t}: "${k}" must be a finite number`);
    }
}
function reqBool(o: Record<string, unknown>, k: string, t: string): void {
    if (typeof o[k] !== "boolean") {
        throw new MalformedShinraiEvent(`${t}: "${k}" must be a boolean`);
    }
}

/**
 * assertShinraiEvent — the emitter-side guard. Validates `type` ∈
 * SHINRAI_EVENT_TYPES and the MINIMAL required fields per member, throwing
 * `MalformedShinraiEvent` on anything unknown/malformed so a bad frame can NEVER
 * be serialized to the FE (fail-closed). It checks the discriminant + the
 * load-bearing required fields of each member — NOT every optional field (the
 * type system owns the full shape; this is the runtime wire-safety net,
 * especially around the moat token + citation refs).
 */
export function assertShinraiEvent(ev: unknown): asserts ev is ShinraiEvent {
    if (!isObj(ev)) {
        throw new MalformedShinraiEvent("event must be a non-null object");
    }
    const t = ev["type"];
    if (typeof t !== "string" || !EVENT_TYPE_SET.has(t)) {
        throw new MalformedShinraiEvent(`unknown event type: ${String(t)}`);
    }
    if (ev["seq"] !== undefined && (typeof ev["seq"] !== "number" || !Number.isFinite(ev["seq"]))) {
        throw new MalformedShinraiEvent(`${t}: "seq" must be a finite number when present`);
    }
    if (ev["ts"] !== undefined && typeof ev["ts"] !== "string") {
        throw new MalformedShinraiEvent(`${t}: "ts" must be a string when present`);
    }
    // `t` is validated ∈ SHINRAI_EVENT_TYPES above, so it IS a ShinraiEventType;
    // switching on the narrowed `kind` lets the `default` branch's `never`
    // assignment enforce exhaustiveness when the union grows.
    const kind: ShinraiEventType = t as ShinraiEventType;
    switch (kind) {
        case "run_started":
            reqStr(ev, "run_id", t);
            return;
        case "run_finished": {
            reqStr(ev, "run_id", t);
            // Optional, but never half-formed: the page divides by window_tokens.
            const usage = ev["usage"];
            if (usage !== undefined) {
                if (!isObj(usage)) throw new MalformedShinraiEvent(`${t}: "usage" must be an object when present`);
                reqNum(usage, "input_tokens", t);
                reqNum(usage, "output_tokens", t);
            }
            const context = ev["context"];
            if (context !== undefined) {
                if (!isObj(context)) throw new MalformedShinraiEvent(`${t}: "context" must be an object when present`);
                reqNum(context, "used_tokens", t);
                reqNum(context, "window_tokens", t);
            }
            return;
        }
        case "run_error":
            reqStr(ev, "code", t);
            reqStr(ev, "message", t);
            return;
        case "text_delta":
            reqStr(ev, "delta", t);
            return;
        case "message":
            reqStr(ev, "role", t);
            reqStr(ev, "content", t);
            if (ev["role"] !== "assistant") {
                throw new MalformedShinraiEvent(`${t}: "role" must be "assistant"`);
            }
            return;
        case "thinking_delta":
            reqStr(ev, "delta", t);
            return;
        case "thinking_summary":
            reqNum(ev, "duration_ms", t);
            return;
        case "tool_call_start":
            reqStr(ev, "tool_id", t);
            reqStr(ev, "name", t);
            return;
        case "tool_progress":
            reqStr(ev, "tool_id", t);
            reqStr(ev, "name", t);
            return;
        case "tool_call_done":
            reqStr(ev, "tool_id", t);
            reqStr(ev, "name", t);
            reqBool(ev, "ok", t);
            reqNum(ev, "elapsed_ms", t);
            return;
        case "agent_handover":
            reqStr(ev, "from_persona", t);
            reqStr(ev, "to_persona", t);
            reqStr(ev, "reason", t);
            return;
        case "agent_plan":
            if (!Array.isArray(ev["steps"])) {
                throw new MalformedShinraiEvent(`${t}: "steps" must be an array`);
            }
            for (const s of ev["steps"] as unknown[]) {
                if (!isObj(s)) {
                    throw new MalformedShinraiEvent(`${t}: each step must be an object`);
                }
                reqStr(s, "id", t);
                reqStr(s, "label", t);
                reqStr(s, "persona", t);
                reqStr(s, "status", t);
            }
            return;
        case "agent_plan_step":
            reqStr(ev, "id", t);
            reqStr(ev, "status", t);
            return;
        case "agent_sources":
            if (!Array.isArray(ev["citations"])) {
                throw new MalformedShinraiEvent(`${t}: "citations" must be an array`);
            }
            for (const c of ev["citations"] as unknown[]) {
                if (!isObj(c)) {
                    throw new MalformedShinraiEvent(`${t}: each citation must be an object`);
                }
                reqNum(c, "ref", t);
                reqStr(c, "document_id", t);
                reqStr(c, "chunk_id", t);
                reqStr(c, "evidence_type", t);
                if (c["evidence_type"] !== "chunk" && c["evidence_type"] !== "table") {
                    throw new MalformedShinraiEvent(`${t}: citation "evidence_type" must be "chunk" | "table"`);
                }
            }
            return;
        case "citation_verification":
            reqNum(ev, "ref", t);
            reqStr(ev, "status", t);
            return;
        case "approval_draft":
            reqStr(ev, "draft_id", t);
            reqStr(ev, "action_kind", t);
            reqStr(ev, "title", t);
            reqStr(ev, "summary", t);
            reqStr(ev, "expires_at", t);
            return;
        case "approval_resolved":
            reqStr(ev, "draft_id", t);
            reqStr(ev, "outcome", t);
            return;
        case "memories_used":
            reqNum(ev, "count", t);
            return;
        case "model_fallback":
            reqStr(ev, "from", t);
            reqStr(ev, "to", t);
            reqStr(ev, "reason", t);
            return;
        case "compacted":
            reqNum(ev, "tokens_before", t);
            reqNum(ev, "tokens_after", t);
            return;
        case "budget_exceeded":
            reqNum(ev, "limit", t);
            return;
        case "ui_control":
            reqStr(ev, "action", t);
            return;
        case "clarify_request":
            reqStr(ev, "run_id", t);
            reqStr(ev, "clarify_id", t);
            reqStr(ev, "question", t);
            return;
        // Captions: `segment_id` is the contract that makes a growing utterance ONE
        // caption line, so a frame without it is malformed and must never ship —
        // the FE would otherwise stack partials as separate captions.
        case "caption_partial":
        case "caption_final":
            reqStr(ev, "meeting_id", t);
            reqStr(ev, "segment_id", t);
            reqStr(ev, "text", t);
            reqNum(ev, "start_time", t);
            reqNum(ev, "end_time", t);
            return;
        case "caption_status":
            reqStr(ev, "meeting_id", t);
            reqStr(ev, "status", t);
            return;
        case "workspace_created":
        case "workspace_opened":
        case "workspace_closed":
        case "workspace_paused":
        case "workspace_resumed":
        case "workspace_destroyed":
        case "workspace_failed":
        case "project_created":
        case "project_updated":
        case "project_archived":
        case "project_restored":
        case "project_deleted":
        case "artifact_attached":
        case "artifact_detached":
        case "relationship_created":
        case "relationship_removed":
        case "agent_created":
        case "agent_started":
        case "agent_paused":
        case "agent_resumed":
        case "agent_checkpointed":
        case "agent_restored":
        case "agent_cancelled":
        case "agent_completed":
        case "agent_failed":
        case "agent_destroyed":
        case "task_created":
        case "task_started":
        case "task_waiting":
        case "task_retry":
        case "task_paused":
        case "task_resumed":
        case "task_completed":
        case "task_cancelled":
        case "task_failed":
        case "recipe_validated":
        case "recipe_started":
        case "recipe_progress":
        case "recipe_completed":
        case "recipe_failed":
        case "recipe_cancelled":
        case "tool_invocation_authorized":
        case "tool_invocation_started":
        case "tool_invocation_progress":
        case "tool_invocation_completed":
        case "tool_invocation_failed":
        case "tool_invocation_cancelled":
        case "pipeline_started":
        case "pipeline_progress":
        case "pipeline_stage":
        case "pipeline_completed":
        case "pipeline_failed":
        case "pipeline_cancelled":
        case "coordinator_created":
        case "coordinator_started":
        case "worker_assigned":
        case "worker_unassigned":
        case "coordination_started":
        case "coordination_completed":
        case "coordination_failed":
        case "coordination_cancelled":
            reqStr(ev, "workspace_id", t);
            return;
        default: {
            // Exhaustiveness: if a member is added to the union but not here,
            // this `never` assignment fails to compile — forcing the guard to
            // grow with the union (append-only safety).
            const _exhaustive: never = kind;
            throw new MalformedShinraiEvent(`unhandled event type: ${String(_exhaustive)}`);
        }
    }
}
