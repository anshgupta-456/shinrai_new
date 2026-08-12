/**
 * actions/types.ts — THE UNIFIED ACTION MODEL (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * WHY THIS EXISTS
 * SHINRAI already understands information: connectors normalize Gmail/Calendar/
 * GitHub into `NormalizedSignal`, and the Briefing counts those signals. What no
 * layer expressed was WORK — "approve the PO by Friday, because Rahul asked in
 * message 3". This module defines that shared noun. Assistant, Home, Brain,
 * Email, Approvals and any future Task Center consume THIS type; none of them
 * ever learns what a Gmail thread or a GitHub PR is.
 *
 * WHERE IT SITS (one layer, not a second pipeline)
 *   Connectors → NormalizedSignal → [ActionExtractor.collect] → ActionCandidate
 *              → [deterministic extract] → (optional LLM) → Action → surfaces
 * The connector framework's fail-safe boundary (connectors/registry.ts) is
 * mirrored here by actions/registry.ts, so one dead connector yields zero
 * Actions from that source and cannot touch any other source or surface.
 *
 * INVARIANTS
 *  - EVERY Action carries non-empty `evidence`. An Action that cannot say what it
 *    came from is not shown — this is enforced in code, not asked for in a prompt.
 *  - EVERY Action carries `reasoning`: a short human sentence naming the signal
 *    that produced it ("sender asked a direct question", "deadline stated in the
 *    message"). No opaque recommendations, ever.
 *  - Actions are SUGGESTIONS. Nothing in this layer sends, schedules, approves or
 *    writes to any external system. Lifecycle transitions are recorded intent.
 *  - `extractor: "deterministic"` is the default and preferred provenance. The
 *    model is invoked only where genuine reasoning is required, and its output is
 *    citation-verified before it becomes an Action.
 *  - ns separation: every persisted Action is keyed by (tenant_id, product), the
 *    same primitive every other store uses. `product` never comes from a body.
 */
import type { ConnectorId } from "../connectors/types.ts";

/**
 * What kind of work this is. Deliberately small and stable: surfaces switch on
 * these, so adding a connector must NOT require adding a type. A new connector
 * maps its work onto the existing verbs (a Jira ticket assigned to you is
 * `complete_task`; a Slack thread awaiting you is `reply`).
 */
export type ActionType =
    | "reply"
    | "review"
    | "approve"
    | "schedule"
    | "attend"
    | "follow_up"
    | "complete_task"
    | "read";

/**
 * Lifecycle. `suggested` is the only state this layer may create; every other
 * state requires a human act, which is what keeps "human review before
 * automation" structural rather than aspirational.
 */
export type ActionStatus = "suggested" | "accepted" | "scheduled" | "completed" | "dismissed";

/** Legal transitions. Anything absent here is rejected by the service. */
export const ACTION_TRANSITIONS: Record<ActionStatus, ActionStatus[]> = {
    suggested: ["accepted", "dismissed", "scheduled", "completed"],
    accepted: ["scheduled", "completed", "dismissed"],
    scheduled: ["accepted", "completed", "dismissed"],
    // Terminal states. Re-opening is deliberately not a transition: an Action is
    // a record of what was decided, and re-extraction creates a fresh suggestion.
    completed: [],
    dismissed: [],
};

export type ActionPriority = "urgent" | "high" | "normal" | "low";

/** Who produced this Action. Provenance is a first-class field, not a comment. */
export type ActionExtractorKind = "deterministic" | "llm";

/**
 * A pointer back into the source system. This is the object the UI turns into
 * "open the email / the event / the PR". It is deliberately NOT a URL alone:
 * on-prem deployments and future connectors may have no browsable URL.
 */
export interface SourceReference {
    /** Connector-native object kind: "email_thread", "calendar_event", "pull_request", … */
    kind: string;
    /** Connector-native id (thread id, event id, PR node id). */
    id: string;
    /** Deep link when the source provides one. Display only. */
    url?: string;
}

/**
 * One piece of proof. `quote` is a VERBATIM span from the source — never a
 * paraphrase — so "why did SHINRAI create this Action?" is answerable without
 * trusting the model at all.
 */
export interface ActionEvidence {
    /** What is being cited: "message", "event", "issue", "comment". */
    kind: string;
    /** Id of the cited object (message_id, event_id, …). */
    ref: string;
    /** Verbatim supporting span, capped. Optional for whole-object evidence. */
    quote?: string;
    url?: string;
}

/** The shared noun. Every surface consumes this and only this. */
export interface Action {
    id: string;
    title: string;
    description: string;
    action_type: ActionType;
    /** Human-readable source label ("Gmail", "GitHub"). Display only. */
    source: string;
    source_connector: ConnectorId;
    source_reference: SourceReference;
    /** The namespace's own mailbox/login — who this Action belongs to. */
    owner: string;
    /** Who should do it. Usually the owner; a delegated ask names someone else. */
    assignee: string;
    priority: ActionPriority;
    /** ISO-8601, or null when the source stated no deadline. NEVER invented. */
    deadline: string | null;
    created_at: string;
    updated_at: string;
    status: ActionStatus;
    /** 0..1. Deterministic extraction scores high; LLM inference scores lower. */
    confidence: number;
    /** Non-empty by contract — an Action without proof is never surfaced. */
    evidence: ActionEvidence[];
    /** One sentence: the concrete signal that produced this Action. */
    reasoning: string;
    /** Provenance of the extraction itself. */
    suggested_by: ActionExtractorKind;
    /** Set when a human accepts. null while merely suggested. */
    accepted_by: string | null;
    completed_at: string | null;
}

/**
 * A candidate emitted by a connector extractor: already-synced source content
 * plus its provenance. The shared extraction engine turns candidates into
 * Actions, so extraction rules live in ONE place and every connector benefits
 * from every improvement (the "do not duplicate action logic" requirement).
 */
export interface ActionCandidate {
    connector: ConnectorId;
    /** Display label for the connector ("Gmail"). */
    source: string;
    source_reference: SourceReference;
    /** Short label — becomes the Action title when no better one is derived. */
    title: string;
    /**
     * The text to extract from. MUST come from already-synchronized data — an
     * extractor may not make a fresh external call per candidate (performance
     * invariant). Empty text is legal: some candidates are structural only.
     */
    text: string;
    /** Anchor time (message sent, event start, PR updated). */
    at?: string;
    /** The mailbox/login this namespace belongs to. */
    owner: string;
    /** Who asked, when known. Used for assignee + "waiting on" phrasing. */
    counterpart?: string;
    /** Base evidence for anything extracted from this candidate. Never empty. */
    evidence: ActionEvidence[];
    /**
     * A structural hint from the connector when the SOURCE ITSELF already states
     * the work (a review-requested PR, an event you must attend). Deterministic
     * by definition — no text analysis needed, so no model call is ever justified.
     */
    structural?: {
        action_type: ActionType;
        reasoning: string;
        deadline?: string | null;
        priority?: ActionPriority;
    };
}

/** ns scope + the injected clock (keeps extraction pure and testable). */
export interface ExtractContext {
    tenant: string;
    product: string;
    /** ISO now. Injected so relative deadlines ("by Friday") are deterministic. */
    nowIso: string;
    /** Bound the work per connector. */
    limit?: number;
    /** Allow the reasoning layer. Default false — callers opt IN explicitly. */
    allowLlm?: boolean;
}

/**
 * The plug-in contract. A future connector adds one module implementing this and
 * one registry line; no Action consumer changes. `collect` reads ALREADY-SYNCED
 * data and must not throw — actions/registry.ts wraps it fail-safe regardless.
 */
export interface ActionExtractor {
    connector: ConnectorId;
    collect(ctx: ExtractContext): Promise<ActionCandidate[]>;
}

/** Cap for a verbatim evidence quote — bounded so a payload cannot blow up. */
export const QUOTE_CAP = 300;

/** Deterministic extraction is trusted far more than inference. Confidence floors. */
export const CONFIDENCE = {
    /** The source itself states the work (PR review requested, meeting invite). */
    structural: 0.99,
    /** An explicit phrase was matched verbatim ("please approve", "by Friday"). */
    explicit: 0.9,
    /** A weaker deterministic signal (unread + addressed to you). */
    heuristic: 0.75,
    /** Model-inferred and citation-verified. Deliberately below every rule above. */
    inferred: 0.55,
} as const;

/** Stable identity for dedup: same work from the same object is the same Action. */
export function actionKey(
    connector: ConnectorId,
    ref: SourceReference,
    type: ActionType,
): string {
    return `${connector}:${ref.kind}:${ref.id}:${type}`;
}
