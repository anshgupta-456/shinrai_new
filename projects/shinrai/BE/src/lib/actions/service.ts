/**
 * actions/service.ts — THE SHARED ACTION SERVICE (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * One service, every surface. Assistant, Home, Email, Brain and any future Task
 * Center call THESE functions — none of them re-implements dedup, ordering or
 * lifecycle rules, which is what keeps the workspace consistent as surfaces grow.
 *
 * WHAT LIVES HERE
 *  - extraction orchestration (registry → builder → optional reasoning → store)
 *  - deduplication + merge (a human decision always beats re-extraction)
 *  - lifecycle transitions, validated against ACTION_TRANSITIONS and audited
 *  - deterministic ordering, filtering and search
 *
 * WHAT DOES NOT LIVE HERE
 *  - anything that sends, schedules, approves or writes to an external system.
 *    Accepting an Action records intent. Execution remains the moat's job
 *    (mint → human approve → executor), untouched by this milestone.
 */
import { openNs } from "../nsDb.ts";
import type { Product } from "../product.ts";
import type { ActionEventRow, ActionRow } from "../../types/shinraiDb.d.ts";
import { buildActions } from "./builder.ts";
import { needsReasoning } from "./extract.ts";
import { collectAll, type CollectFailure } from "./registry.ts";
import { reasonActions } from "./reasoning.ts";
import {
    ACTION_TRANSITIONS,
    type Action,
    type ActionPriority,
    type ActionStatus,
    type ActionType,
    type ExtractContext,
} from "./types.ts";
import type { ConnectorId } from "../connectors/types.ts";

/** Bound the model even when reasoning is enabled — latency is a product feature. */
const MAX_REASONING_CALLS = 3;

const PRIORITY_RANK: Record<ActionPriority, number> = { urgent: 0, high: 1, normal: 2, low: 3 };
const STATUS_RANK: Record<ActionStatus, number> = {
    suggested: 0,
    accepted: 1,
    scheduled: 2,
    completed: 3,
    dismissed: 4,
};

/* ── row ⇄ domain ────────────────────────────────────────────────────────── */

function safeJson<T>(raw: string, fallback: T): T {
    try {
        const v = JSON.parse(raw);
        return (v ?? fallback) as T;
    } catch {
        return fallback;
    }
}

export function rowToAction(row: ActionRow): Action {
    return {
        id: row.id,
        title: row.title,
        description: row.description,
        action_type: row.action_type as ActionType,
        source: row.source,
        source_connector: row.source_connector as ConnectorId,
        source_reference: safeJson(row.source_reference, { kind: "unknown", id: row.id }),
        owner: row.owner,
        assignee: row.assignee,
        priority: row.priority as ActionPriority,
        deadline: row.deadline,
        created_at: row.created_at,
        updated_at: row.updated_at,
        status: row.status as ActionStatus,
        confidence: row.confidence,
        evidence: safeJson(row.evidence, []),
        reasoning: row.reasoning,
        suggested_by: row.suggested_by === "llm" ? "llm" : "deterministic",
        accepted_by: row.accepted_by,
        completed_at: row.completed_at,
    };
}

function actionToRow(a: Action, tenant: string, product: Product): ActionRow {
    return {
        tenant_id: tenant,
        product,
        id: a.id,
        title: a.title,
        description: a.description,
        action_type: a.action_type,
        source: a.source,
        source_connector: a.source_connector,
        source_reference: JSON.stringify(a.source_reference),
        owner: a.owner,
        assignee: a.assignee,
        priority: a.priority,
        deadline: a.deadline,
        created_at: a.created_at,
        updated_at: a.updated_at,
        status: a.status,
        confidence: a.confidence,
        evidence: JSON.stringify(a.evidence),
        reasoning: a.reasoning,
        suggested_by: a.suggested_by,
        accepted_by: a.accepted_by,
        completed_at: a.completed_at,
    };
}

/* ── deduplication ───────────────────────────────────────────────────────── */

/**
 * Collapse Actions that describe the same work. Identity is the stable
 * `actionKey` (connector + source object + type), so the same thread re-extracted
 * an hour later merges rather than duplicating.
 *
 * When two candidates collide, the HIGHER-CONFIDENCE one wins its scalar fields —
 * a deterministic Action always beats an inferred one for the same work — and the
 * evidence of both is unioned, because more proof is strictly better.
 */
export function dedupeActions(actions: Action[]): Action[] {
    const byId = new Map<string, Action>();
    for (const a of actions) {
        const existing = byId.get(a.id);
        if (!existing) {
            byId.set(a.id, a);
            continue;
        }
        const winner = a.confidence > existing.confidence ? a : existing;
        const loser = winner === a ? existing : a;
        const seen = new Set(winner.evidence.map((e) => `${e.kind}:${e.ref}:${e.quote ?? ""}`));
        const merged = [...winner.evidence];
        for (const e of loser.evidence) {
            const key = `${e.kind}:${e.ref}:${e.quote ?? ""}`;
            if (!seen.has(key)) {
                seen.add(key);
                merged.push(e);
            }
        }
        byId.set(a.id, {
            ...winner,
            evidence: merged,
            // Keep the earliest sighting — "waiting since" must not reset.
            created_at: existing.created_at < a.created_at ? existing.created_at : a.created_at,
            // A stated deadline beats no deadline, whichever side carried it.
            deadline: winner.deadline ?? loser.deadline,
        });
    }
    return [...byId.values()];
}

/* ── ordering, filtering, search ─────────────────────────────────────────── */

export interface ActionQuery {
    status?: ActionStatus | ActionStatus[];
    connector?: ConnectorId;
    action_type?: ActionType;
    priority?: ActionPriority;
    /** Scope to ONE source object (a thread, an event, a PR) — powers the reader pane. */
    source_id?: string;
    /** Case-insensitive substring over title, description and reasoning. */
    q?: string;
    /** Only Actions with a deadline at or before this ISO time. */
    due_before?: string;
    limit?: number;
}

/**
 * The canonical order every surface shows: open work first, then by priority,
 * then by soonest stated deadline, then newest. Defined ONCE so Home and Email
 * cannot disagree about what "most important" means.
 */
export function compareActions(a: Action, b: Action): number {
    const s = STATUS_RANK[a.status] - STATUS_RANK[b.status];
    if (s !== 0) return s;
    const p = PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority];
    if (p !== 0) return p;
    if (a.deadline !== b.deadline) {
        if (a.deadline === null) return 1; // undated work sorts after dated work
        if (b.deadline === null) return -1;
        return a.deadline < b.deadline ? -1 : 1;
    }
    return a.created_at < b.created_at ? 1 : -1;
}

export function filterActions(actions: Action[], query: ActionQuery): Action[] {
    const statuses =
        query.status === undefined
            ? null
            : new Set(Array.isArray(query.status) ? query.status : [query.status]);
    const needle = query.q?.trim().toLowerCase();

    return actions.filter((a) => {
        if (statuses && !statuses.has(a.status)) return false;
        if (query.connector && a.source_connector !== query.connector) return false;
        if (query.action_type && a.action_type !== query.action_type) return false;
        if (query.priority && a.priority !== query.priority) return false;
        if (query.source_id && a.source_reference.id !== query.source_id) return false;
        if (query.due_before) {
            if (a.deadline === null || a.deadline > query.due_before) return false;
        }
        if (needle) {
            const hay = `${a.title}\n${a.description}\n${a.reasoning}`.toLowerCase();
            if (!hay.includes(needle)) return false;
        }
        return true;
    });
}

/** Read + filter + order. The one read path for every surface. */
export function listActions(
    tenant: string,
    product: Product,
    query: ActionQuery = {},
): Action[] {
    const rows = openNs(tenant, product).listActions(1000);
    const actions = rows.map(rowToAction);
    const filtered = filterActions(actions, query);
    filtered.sort(compareActions);
    return filtered.slice(0, Math.min(Math.max(query.limit ?? 100, 1), 500));
}

export function getAction(tenant: string, product: Product, id: string): Action | null {
    const row = openNs(tenant, product).getAction(id);
    return row ? rowToAction(row) : null;
}

export function getActionHistory(
    tenant: string,
    product: Product,
    id: string,
): ActionEventRow[] {
    return openNs(tenant, product).listActionEvents(id);
}

/* ── lifecycle ───────────────────────────────────────────────────────────── */

export class InvalidTransitionError extends Error {
    constructor(from: ActionStatus, to: ActionStatus) {
        super(`illegal transition ${from} → ${to}`);
        this.name = "InvalidTransitionError";
    }
}

/**
 * Move an Action through its lifecycle. Validated against ACTION_TRANSITIONS and
 * always audited. This RECORDS INTENT — it never executes anything. Accepting
 * "Approve the PO" does not approve the PO; it says a human intends to.
 */
export function transitionAction(
    tenant: string,
    product: Product,
    id: string,
    to: ActionStatus,
    actor: string,
    opts: { note?: string; nowIso?: string } = {},
): Action {
    const h = openNs(tenant, product);
    const current = h.getAction(id);
    if (!current) throw new Error("action_not_found");

    const from = current.status as ActionStatus;
    if (from === to) return rowToAction(current); // idempotent, no spurious audit row
    if (!ACTION_TRANSITIONS[from]?.includes(to)) throw new InvalidTransitionError(from, to);

    const at = opts.nowIso ?? new Date().toISOString();
    const updated = h.setActionStatus({
        id,
        to_status: to,
        actor,
        at,
        ...(opts.note !== undefined ? { note: opts.note } : {}),
        // Attribution is set on first acceptance and then preserved.
        accepted_by: to === "accepted" || to === "scheduled" ? (current.accepted_by ?? actor) : undefined,
        completed_at: to === "completed" ? at : undefined,
    });
    if (!updated) throw new Error("action_not_found");
    return rowToAction(updated);
}

/* ── extraction orchestration ────────────────────────────────────────────── */

export interface ExtractResult {
    actions: Action[];
    /** Connectors that failed. Present so the UI can explain an absence. */
    failures: CollectFailure[];
    stats: {
        candidates: number;
        deterministic: number;
        llm: number;
        reasoning_calls: number;
        persisted: number;
    };
}

/**
 * Run the full pipeline for one namespace and persist the result.
 *
 * Deterministic first, always: every candidate goes through the shared builder.
 * The model is consulted ONLY for candidates whose text is compositional AND
 * that produced no deterministic Action — so a passage we already understood is
 * never re-litigated by inference, and the call budget is hard-capped.
 */
export async function extractActions(
    tenant: string,
    product: Product,
    opts: { nowIso?: string; limit?: number; allowLlm?: boolean } = {},
): Promise<ExtractResult> {
    const ctx: ExtractContext = {
        tenant,
        product,
        nowIso: opts.nowIso ?? new Date().toISOString(),
        ...(opts.limit !== undefined ? { limit: opts.limit } : {}),
        allowLlm: opts.allowLlm === true,
    };

    const { candidates, failures } = await collectAll(ctx);
    const deterministic = buildActions(candidates, ctx);
    const deterministicIds = new Set(deterministic.map((a) => a.id));

    const inferred: Action[] = [];
    let reasoningCalls = 0;
    if (ctx.allowLlm) {
        for (const c of candidates) {
            if (reasoningCalls >= MAX_REASONING_CALLS) break;
            if (!needsReasoning(c.text)) continue;
            // Already understood deterministically for this object → nothing to add.
            if ([...deterministicIds].some((id) => id.includes(c.source_reference.id))) continue;
            reasoningCalls += 1;
            try {
                inferred.push(...(await reasonActions(c, ctx)));
            } catch {
                // Isolated: inference is an enrichment, never a dependency.
            }
        }
    }

    const merged = dedupeActions([...deterministic, ...inferred]);

    const h = openNs(tenant, product);
    let persisted = 0;
    for (const a of merged) {
        try {
            h.upsertAction(actionToRow(a, tenant, product));
            persisted += 1;
        } catch (err) {
            // One bad row must not lose the rest of the extraction.
            // eslint-disable-next-line no-console
            console.warn("[actions] persist failed (isolated):", err);
        }
    }

    // Return the STORED view so callers see merged lifecycle state (an Action the
    // user already accepted comes back accepted, not reset to suggested).
    const stored = listActions(tenant, product, { limit: 500 });
    return {
        actions: stored,
        failures,
        stats: {
            candidates: candidates.length,
            deterministic: deterministic.length,
            llm: inferred.length,
            reasoning_calls: reasoningCalls,
            persisted,
        },
    };
}
