/**
 * events_protocol.test.mts — unit tests for the typed event-bus contract
 *   (projects/shinrai/events/protocol.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The protocol module is type-only EXCEPT for three runtime exports, which are
 * the entire runtime surface under test:
 *   · const SHINRAI_EVENT_TYPES  — the exhaustive runtime mirror of the union's
 *                                  `type` literals (append-only).
 *   · class MalformedShinraiEvent — the fail-closed error thrown on any bad frame.
 *   · function assertShinraiEvent — the emitter-side wire-safety guard: validates
 *                                   `type` ∈ SHINRAI_EVENT_TYPES + the minimal
 *                                   required fields per member, throwing
 *                                   MalformedShinraiEvent on anything bad so a
 *                                   malformed frame can NEVER reach the FE.
 *
 * Coverage goals: every SWITCH branch of assertShinraiEvent (all members +
 * default), the envelope-level checks (non-object, unknown type, seq/ts when
 * present), each required-field error path per member, the nested array
 * validators (agent_plan steps, agent_sources citations incl. evidence_type
 * enum), boundary inputs (NaN/Infinity for numbers, empty arrays, empty
 * strings), and the asserted SHINRAI invariants below.
 *
 * SHINRAI invariants exercised:
 *   #1 MOAT — assertShinraiEvent NEVER inspects/requires the `token` field on an
 *      approval_draft (the signed token is DB-only / omitted from SSE), and the
 *      guard NEVER re-signs or mutates anything — it is a pure assertion.
 *   #5 FAIL-CLOSED — every malformed / unknown / wrong-typed frame THROWS
 *      MalformedShinraiEvent; nothing is silently accepted.
 *   bilingual JA/EN — JA + EN string payloads pass validation byte-intact.
 *
 * HERMETIC: the module has NO I/O (type-only + two const arrays + one pure
 * guard). No network/db/fs/subprocess/clock. Fully deterministic.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
    assertShinraiEvent,
    MalformedShinraiEvent,
    SHINRAI_EVENT_TYPES,
} from "../../../events/protocol.ts";
import type { ShinraiEvent, ShinraiEventType } from "../../../events/protocol.ts";

// ── helpers ──────────────────────────────────────────────────────────────────

/** Assert that calling the guard with `ev` throws MalformedShinraiEvent (and,
 *  optionally, that the message contains `frag`). Returns the caught error. */
function expectMalformed(ev: unknown, frag?: string): MalformedShinraiEvent {
    let caught: unknown;
    try {
        assertShinraiEvent(ev);
    } catch (e) {
        caught = e;
    }
    assert.ok(
        caught instanceof MalformedShinraiEvent,
        `expected MalformedShinraiEvent, got: ${String(caught)}`,
    );
    const err = caught as MalformedShinraiEvent;
    assert.equal(err.name, "MalformedShinraiEvent");
    if (frag !== undefined) {
        assert.ok(
            err.message.includes(frag),
            `message ${JSON.stringify(err.message)} should contain ${JSON.stringify(frag)}`,
        );
    }
    return err;
}

/** Assert the guard accepts `ev` (does not throw). */
function expectOk(ev: unknown): void {
    assert.doesNotThrow(() => assertShinraiEvent(ev));
}

/** A minimal valid frame for every member type — the canonical happy-path set. */
const VALID: Record<ShinraiEventType, Record<string, unknown>> = {
    run_started: { type: "run_started", run_id: "r1" },
    run_finished: { type: "run_finished", run_id: "r1" },
    run_error: { type: "run_error", code: "E_X", message: "boom" },
    text_delta: { type: "text_delta", delta: "tok" },
    message: { type: "message", role: "assistant", content: "hi" },
    thinking_delta: { type: "thinking_delta", delta: "...thinking" },
    thinking_summary: { type: "thinking_summary", duration_ms: 1200 },
    tool_call_start: { type: "tool_call_start", tool_id: "t1", name: "search" },
    tool_progress: { type: "tool_progress", tool_id: "t1", name: "search" },
    tool_call_done: { type: "tool_call_done", tool_id: "t1", name: "search", ok: true, elapsed_ms: 42 },
    agent_handover: { type: "agent_handover", from_persona: "inbox", to_persona: "calendar", reason: "needs time" },
    agent_plan: { type: "agent_plan", steps: [{ id: "s1", label: "gather", persona: "inbox", status: "pending" }] },
    agent_plan_step: { type: "agent_plan_step", id: "s1", status: "active" },
    agent_sources: {
        type: "agent_sources",
        citations: [{ ref: 1, document_id: "doc1", chunk_id: "c1", evidence_type: "chunk" }],
    },
    citation_verification: { type: "citation_verification", ref: 1, status: "supported" },
    approval_draft: {
        type: "approval_draft",
        draft_id: "d1",
        action_kind: "email.send",
        title: "Send email",
        summary: "to client",
        expires_at: "2026-06-14T00:00:00.000Z",
    },
    approval_resolved: { type: "approval_resolved", draft_id: "d1", outcome: "approved" },
    memories_used: { type: "memories_used", count: 3 },
    model_fallback: { type: "model_fallback", from: "genius", to: "fallback", reason: "timeout" },
    compacted: { type: "compacted", tokens_before: 1000, tokens_after: 500 },
    budget_exceeded: { type: "budget_exceeded", limit: 8192 },
    ui_control: { type: "ui_control", action: "refetch" },
    clarify_request: { type: "clarify_request", run_id: "r1", clarify_id: "cl1", question: "which?" },
    // Meeting live captions. `segment_id` is load-bearing: without it the FE
    // stacks a growing utterance as separate caption lines.
    caption_partial: {
        type: "caption_partial",
        meeting_id: "m1",
        segment_id: "seg_1",
        text: "I think we should",
        start_time: 0,
        end_time: 2,
    },
    caption_final: {
        type: "caption_final",
        meeting_id: "m1",
        segment_id: "seg_1",
        text: "I think we should change the architecture.",
        start_time: 0,
        end_time: 5,
    },
    caption_status: { type: "caption_status", meeting_id: "m1", status: "degraded" },
    workspace_created: { type: "workspace_created", workspace_id: "ws1" },
    workspace_opened: { type: "workspace_opened", workspace_id: "ws1" },
    workspace_closed: { type: "workspace_closed", workspace_id: "ws1" },
    workspace_paused: { type: "workspace_paused", workspace_id: "ws1" },
    workspace_resumed: { type: "workspace_resumed", workspace_id: "ws1" },
    workspace_destroyed: { type: "workspace_destroyed", workspace_id: "ws1" },
    workspace_failed: { type: "workspace_failed", workspace_id: "ws1" },
    project_created: { type: "project_created", workspace_id: "ws1" },
    project_updated: { type: "project_updated", workspace_id: "ws1" },
    project_archived: { type: "project_archived", workspace_id: "ws1" },
    project_restored: { type: "project_restored", workspace_id: "ws1" },
    project_deleted: { type: "project_deleted", workspace_id: "ws1" },
    artifact_attached: { type: "artifact_attached", workspace_id: "ws1" },
    artifact_detached: { type: "artifact_detached", workspace_id: "ws1" },
    relationship_created: { type: "relationship_created", workspace_id: "ws1" },
    relationship_removed: { type: "relationship_removed", workspace_id: "ws1" },
    agent_created: { type: "agent_created", workspace_id: "ws1" },
    agent_started: { type: "agent_started", workspace_id: "ws1" },
    agent_paused: { type: "agent_paused", workspace_id: "ws1" },
    agent_resumed: { type: "agent_resumed", workspace_id: "ws1" },
    agent_checkpointed: { type: "agent_checkpointed", workspace_id: "ws1" },
    agent_restored: { type: "agent_restored", workspace_id: "ws1" },
    agent_cancelled: { type: "agent_cancelled", workspace_id: "ws1" },
    agent_completed: { type: "agent_completed", workspace_id: "ws1" },
    agent_failed: { type: "agent_failed", workspace_id: "ws1" },
    agent_destroyed: { type: "agent_destroyed", workspace_id: "ws1" },
    task_created: { type: "task_created", workspace_id: "ws1" },
    task_started: { type: "task_started", workspace_id: "ws1" },
    task_waiting: { type: "task_waiting", workspace_id: "ws1" },
    task_retry: { type: "task_retry", workspace_id: "ws1" },
    task_paused: { type: "task_paused", workspace_id: "ws1" },
    task_resumed: { type: "task_resumed", workspace_id: "ws1" },
    task_completed: { type: "task_completed", workspace_id: "ws1" },
    task_cancelled: { type: "task_cancelled", workspace_id: "ws1" },
    task_failed: { type: "task_failed", workspace_id: "ws1" },
    recipe_validated: { type: "recipe_validated", workspace_id: "ws1" },
    recipe_started: { type: "recipe_started", workspace_id: "ws1" },
    recipe_progress: { type: "recipe_progress", workspace_id: "ws1" },
    recipe_completed: { type: "recipe_completed", workspace_id: "ws1" },
    recipe_failed: { type: "recipe_failed", workspace_id: "ws1" },
    recipe_cancelled: { type: "recipe_cancelled", workspace_id: "ws1" },
    tool_invocation_authorized: { type: "tool_invocation_authorized", workspace_id: "ws1" },
    tool_invocation_started: { type: "tool_invocation_started", workspace_id: "ws1" },
    tool_invocation_progress: { type: "tool_invocation_progress", workspace_id: "ws1" },
    tool_invocation_completed: { type: "tool_invocation_completed", workspace_id: "ws1" },
    tool_invocation_failed: { type: "tool_invocation_failed", workspace_id: "ws1" },
    tool_invocation_cancelled: { type: "tool_invocation_cancelled", workspace_id: "ws1" },
    pipeline_started: { type: "pipeline_started", workspace_id: "ws1" },
    pipeline_progress: { type: "pipeline_progress", workspace_id: "ws1" },
    pipeline_stage: { type: "pipeline_stage", workspace_id: "ws1" },
    pipeline_completed: { type: "pipeline_completed", workspace_id: "ws1" },
    pipeline_failed: { type: "pipeline_failed", workspace_id: "ws1" },
    pipeline_cancelled: { type: "pipeline_cancelled", workspace_id: "ws1" },
    coordinator_created: { type: "coordinator_created", workspace_id: "ws1" },
    coordinator_started: { type: "coordinator_started", workspace_id: "ws1" },
    worker_assigned: { type: "worker_assigned", workspace_id: "ws1" },
    worker_unassigned: { type: "worker_unassigned", workspace_id: "ws1" },
    coordination_started: { type: "coordination_started", workspace_id: "ws1" },
    coordination_completed: { type: "coordination_completed", workspace_id: "ws1" },
    coordination_failed: { type: "coordination_failed", workspace_id: "ws1" },
    coordination_cancelled: { type: "coordination_cancelled", workspace_id: "ws1" },
};

// ─────────────────────────── SHINRAI_EVENT_TYPES ────────────────────────────

test("SHINRAI_EVENT_TYPES — is the exhaustive, deduped, frozen-shaped mirror", () => {
    // 87 documented members: 23 core + 3 meeting caption frames + 61 workspace
    // runtime frames (WR-1…WR-8), merged from the two lineages that added them.
    assert.equal(SHINRAI_EVENT_TYPES.length, 87);
    // No duplicates.
    assert.equal(new Set(SHINRAI_EVENT_TYPES).size, SHINRAI_EVENT_TYPES.length);
    // Every entry is a non-empty string literal.
    for (const t of SHINRAI_EVENT_TYPES) {
        assert.equal(typeof t, "string");
        assert.ok(t.length > 0);
    }
    // The VALID table covers exactly the union — same membership set both ways.
    const fromConst = new Set<string>(SHINRAI_EVENT_TYPES);
    const fromTable = new Set<string>(Object.keys(VALID));
    assert.deepEqual([...fromConst].sort(), [...fromTable].sort());
});

test("SHINRAI_EVENT_TYPES — contains the load-bearing moat + TRUST + mesh members", () => {
    for (const required of [
        "approval_draft",
        "approval_resolved",
        "agent_sources",
        "citation_verification",
        "agent_handover",
        "clarify_request",
        "run_error",
    ]) {
        assert.ok(SHINRAI_EVENT_TYPES.includes(required as ShinraiEventType), `missing ${required}`);
    }
});

// ─────────────────────────── MalformedShinraiEvent ──────────────────────────

test("MalformedShinraiEvent — is an Error subclass with the right name + message", () => {
    const e = new MalformedShinraiEvent("nope");
    assert.ok(e instanceof Error);
    assert.ok(e instanceof MalformedShinraiEvent);
    assert.equal(e.name, "MalformedShinraiEvent");
    assert.equal(e.message, "nope");
    // Has a stack (real Error semantics).
    assert.equal(typeof e.stack, "string");
});

// ───────────────── assertShinraiEvent — happy paths (every member) ───────────

test("assertShinraiEvent — accepts a minimal valid frame for EVERY union member", () => {
    for (const t of SHINRAI_EVENT_TYPES) {
        expectOk(VALID[t]);
    }
});

test("assertShinraiEvent — accepts optional seq/ts when well-typed", () => {
    expectOk({ ...VALID.run_started, seq: 0, ts: "2026-06-14T00:00:00.000Z" });
    expectOk({ ...VALID.message, seq: 12345 });
    expectOk({ ...VALID.run_finished, ts: "" }); // empty string is still a string
    // seq may be negative-or-zero finite; the guard only requires finite number.
    expectOk({ ...VALID.text_delta, seq: -1 });
});

test("assertShinraiEvent — accepts extra/unknown fields (forward wire-compat)", () => {
    // An older guard must keep decoding a newer BE's frame that carries fields
    // it does not know about. Unknown keys are ignored, not rejected.
    expectOk({ ...VALID.message, future_field: { nested: true }, another: 7 });
    expectOk({ ...VALID.run_started, persona: "orchestrator", trailing: [1, 2, 3] });
});

// ───────────────── assertShinraiEvent — envelope-level fail-closed ───────────

test("assertShinraiEvent — rejects non-object inputs (fail-closed)", () => {
    expectMalformed(null, "non-null object");
    expectMalformed(undefined, "non-null object");
    expectMalformed(42, "non-null object");
    expectMalformed("run_started", "non-null object");
    expectMalformed(true, "non-null object");
    // Arrays are objects but explicitly excluded by isObj.
    expectMalformed([{ type: "run_started", run_id: "r1" }], "non-null object");
    expectMalformed([], "non-null object");
});

test("assertShinraiEvent — rejects unknown / missing / wrong-typed discriminant", () => {
    expectMalformed({}, "unknown event type");
    expectMalformed({ type: "not_a_real_event" }, "unknown event type");
    expectMalformed({ type: "" }, "unknown event type");
    expectMalformed({ type: 7 }, "unknown event type");
    expectMalformed({ type: null }, "unknown event type");
    // Case sensitivity: the discriminant is exact.
    expectMalformed({ type: "RUN_STARTED", run_id: "r1" }, "unknown event type");
    // Prototype-pollution-ish key is not a member.
    expectMalformed({ type: "__proto__" }, "unknown event type");
});

test("assertShinraiEvent — rejects malformed seq when present (NaN/Infinity/string)", () => {
    expectMalformed({ ...VALID.run_started, seq: Number.NaN }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: Number.POSITIVE_INFINITY }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: -Number.POSITIVE_INFINITY }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: "1" }, '"seq"');
    // The error is namespaced by the (valid) type literal.
    expectMalformed({ ...VALID.run_started, seq: Number.NaN }, "run_started:");
});

test("assertShinraiEvent — rejects malformed ts when present (non-string)", () => {
    expectMalformed({ ...VALID.run_finished, ts: 123 }, '"ts"');
    expectMalformed({ ...VALID.run_finished, ts: {} }, '"ts"');
    expectMalformed({ ...VALID.run_finished, ts: null }, '"ts"');
});

// ─────────── assertShinraiEvent — per-member required-field fail paths ───────

test("run_started / run_finished — require string run_id", () => {
    expectMalformed({ type: "run_started" }, '"run_id"');
    expectMalformed({ type: "run_started", run_id: 1 }, '"run_id"');
    expectMalformed({ type: "run_finished" }, '"run_id"');
    expectMalformed({ type: "run_finished", run_id: null }, '"run_id"');
});

test("run_error — requires string code + message; run_id is OPTIONAL", () => {
    expectMalformed({ type: "run_error", message: "x" }, '"code"');
    expectMalformed({ type: "run_error", code: "E", message: 1 }, '"message"');
    // run_id optional → valid without it.
    expectOk({ type: "run_error", code: "E_FATAL", message: "fatal" });
    expectOk({ type: "run_error", code: "E_FATAL", message: "fatal", run_id: "r1" });
});

test("text_delta / thinking_delta — require string delta", () => {
    expectMalformed({ type: "text_delta" }, '"delta"');
    expectMalformed({ type: "text_delta", delta: 0 }, '"delta"');
    expectMalformed({ type: "thinking_delta" }, '"delta"');
    expectMalformed({ type: "thinking_delta", delta: [] }, '"delta"');
    // Empty-string delta is a valid string (boundary).
    expectOk({ type: "text_delta", delta: "" });
});

test("message — requires role+content strings AND role === 'assistant'", () => {
    expectMalformed({ type: "message", content: "hi" }, '"role"');
    expectMalformed({ type: "message", role: "assistant" }, '"content"');
    expectMalformed({ type: "message", role: 1, content: "hi" }, '"role"');
    // role is a string but not "assistant" → explicit branch.
    expectMalformed({ type: "message", role: "user", content: "hi" }, 'must be "assistant"');
    expectMalformed({ type: "message", role: "system", content: "hi" }, 'must be "assistant"');
});

test("thinking_summary — requires finite number duration_ms", () => {
    expectMalformed({ type: "thinking_summary" }, '"duration_ms"');
    expectMalformed({ type: "thinking_summary", duration_ms: "1000" }, '"duration_ms"');
    expectMalformed({ type: "thinking_summary", duration_ms: Number.NaN }, '"duration_ms"');
    expectMalformed({ type: "thinking_summary", duration_ms: Infinity }, '"duration_ms"');
    // Zero is a finite number (boundary).
    expectOk({ type: "thinking_summary", duration_ms: 0 });
});

test("tool_call_start / tool_progress — require string tool_id + name", () => {
    expectMalformed({ type: "tool_call_start", name: "x" }, '"tool_id"');
    expectMalformed({ type: "tool_call_start", tool_id: "t1" }, '"name"');
    expectMalformed({ type: "tool_progress", name: "x" }, '"tool_id"');
    expectMalformed({ type: "tool_progress", tool_id: "t1" }, '"name"');
});

test("tool_call_done — requires tool_id, name, boolean ok, finite elapsed_ms", () => {
    expectMalformed({ type: "tool_call_done", name: "x", ok: true, elapsed_ms: 1 }, '"tool_id"');
    expectMalformed({ type: "tool_call_done", tool_id: "t", ok: true, elapsed_ms: 1 }, '"name"');
    expectMalformed({ type: "tool_call_done", tool_id: "t", name: "x", elapsed_ms: 1 }, '"ok"');
    // ok must be a real boolean, not truthy.
    expectMalformed({ type: "tool_call_done", tool_id: "t", name: "x", ok: 1, elapsed_ms: 1 }, '"ok"');
    expectMalformed({ type: "tool_call_done", tool_id: "t", name: "x", ok: "true", elapsed_ms: 1 }, '"ok"');
    expectMalformed({ type: "tool_call_done", tool_id: "t", name: "x", ok: true }, '"elapsed_ms"');
    expectMalformed({ type: "tool_call_done", tool_id: "t", name: "x", ok: true, elapsed_ms: NaN }, '"elapsed_ms"');
    // ok=false is a valid tool failure (NOT a guard rejection).
    expectOk({ type: "tool_call_done", tool_id: "t", name: "x", ok: false, elapsed_ms: 0 });
});

test("agent_handover — requires from_persona, to_persona, reason strings", () => {
    expectMalformed({ type: "agent_handover", to_persona: "b", reason: "r" }, '"from_persona"');
    expectMalformed({ type: "agent_handover", from_persona: "a", reason: "r" }, '"to_persona"');
    expectMalformed({ type: "agent_handover", from_persona: "a", to_persona: "b" }, '"reason"');
});

// ─────────── assertShinraiEvent — nested array validators ────────────────────

test("agent_plan — steps must be an array of well-formed step objects", () => {
    expectMalformed({ type: "agent_plan" }, '"steps" must be an array');
    expectMalformed({ type: "agent_plan", steps: "nope" }, '"steps" must be an array');
    expectMalformed({ type: "agent_plan", steps: {} }, '"steps" must be an array');
    // Empty steps array is valid (the loop simply doesn't run).
    expectOk({ type: "agent_plan", steps: [] });
    // A non-object step element.
    expectMalformed({ type: "agent_plan", steps: ["s1"] }, "each step must be an object");
    expectMalformed({ type: "agent_plan", steps: [null] }, "each step must be an object");
    // Missing required step fields.
    expectMalformed({ type: "agent_plan", steps: [{ label: "l", persona: "p", status: "done" }] }, '"id"');
    expectMalformed({ type: "agent_plan", steps: [{ id: "s", persona: "p", status: "done" }] }, '"label"');
    expectMalformed({ type: "agent_plan", steps: [{ id: "s", label: "l", status: "done" }] }, '"persona"');
    expectMalformed({ type: "agent_plan", steps: [{ id: "s", label: "l", persona: "p" }] }, '"status"');
    // Multi-step: first valid, second invalid → still throws.
    expectMalformed(
        {
            type: "agent_plan",
            steps: [
                { id: "s1", label: "l", persona: "p", status: "done" },
                { id: "s2", label: "l", persona: "p", status: 99 },
            ],
        },
        '"status"',
    );
    // status is NOT enum-checked at runtime — any string passes (documented).
    expectOk({ type: "agent_plan", steps: [{ id: "s", label: "l", persona: "p", status: "anything" }] });
});

test("agent_plan_step — requires string id + status", () => {
    expectMalformed({ type: "agent_plan_step", status: "done" }, '"id"');
    expectMalformed({ type: "agent_plan_step", id: "s1" }, '"status"');
    expectMalformed({ type: "agent_plan_step", id: 1, status: "done" }, '"id"');
});

test("agent_sources — citations array of objects with ref/document_id/chunk_id/evidence_type", () => {
    expectMalformed({ type: "agent_sources" }, '"citations" must be an array');
    expectMalformed({ type: "agent_sources", citations: 1 }, '"citations" must be an array');
    // Empty citations array is valid.
    expectOk({ type: "agent_sources", citations: [] });
    // Non-object citation element.
    expectMalformed({ type: "agent_sources", citations: [42] }, "each citation must be an object");
    // Missing/wrong required citation fields.
    expectMalformed(
        { type: "agent_sources", citations: [{ document_id: "d", chunk_id: "c", evidence_type: "chunk" }] },
        '"ref"',
    );
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: 1, chunk_id: "c", evidence_type: "chunk" }] },
        '"document_id"',
    );
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: 1, document_id: "d", evidence_type: "chunk" }] },
        '"chunk_id"',
    );
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c" }] },
        '"evidence_type"',
    );
    // ref must be a finite number.
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: NaN, document_id: "d", chunk_id: "c", evidence_type: "chunk" }] },
        '"ref"',
    );
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: "1", document_id: "d", chunk_id: "c", evidence_type: "chunk" }] },
        '"ref"',
    );
});

test("agent_sources — evidence_type is a strict enum: chunk | table", () => {
    expectOk({ type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c", evidence_type: "table" }] });
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c", evidence_type: "image" }] },
        'must be "chunk" | "table"',
    );
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c", evidence_type: "Chunk" }] },
        'must be "chunk" | "table"',
    );
});

test("agent_sources — TRUST: bbox/page-span are NOT required (graceful degrade)", () => {
    // bbox=null and absent page spans must NOT fail the guard — a citation
    // degrades bbox → page-only → file-only and is never gated on bbox.
    expectOk({
        type: "agent_sources",
        citations: [
            { ref: 1, document_id: "d", chunk_id: "c", evidence_type: "chunk", bbox: null },
            { ref: 2, document_id: "d", chunk_id: "c2", evidence_type: "table", table_index: 0, bbox: [0, 0, 10, 10] },
        ],
        trust_score: 0.91,
    });
});

test("citation_verification — requires finite number ref + string status", () => {
    expectMalformed({ type: "citation_verification", status: "supported" }, '"ref"');
    expectMalformed({ type: "citation_verification", ref: 1 }, '"status"');
    expectMalformed({ type: "citation_verification", ref: "1", status: "supported" }, '"ref"');
    expectMalformed({ type: "citation_verification", ref: Infinity, status: "partial" }, '"ref"');
    // status string is not enum-checked at runtime (documented) — any string ok.
    expectOk({ type: "citation_verification", ref: 0, status: "unsupported" });
    expectOk({ type: "citation_verification", ref: 5, status: "whatever" });
});

// ─────────── assertShinraiEvent — the MOAT surface (invariant #1) ────────────

test("approval_draft — requires draft_id, action_kind, title, summary, expires_at", () => {
    const base = VALID.approval_draft;
    expectMalformed({ ...base, draft_id: undefined }, '"draft_id"');
    expectMalformed({ ...base, action_kind: undefined }, '"action_kind"');
    expectMalformed({ ...base, title: undefined }, '"title"');
    expectMalformed({ ...base, summary: undefined }, '"summary"');
    expectMalformed({ ...base, expires_at: undefined }, '"expires_at"');
    // Wrong types.
    expectMalformed({ ...base, action_kind: 1 }, '"action_kind"');
    expectMalformed({ ...base, expires_at: 0 }, '"expires_at"');
});

test("approval_draft — MOAT #1: the signed token is NOT required and NEVER inspected", () => {
    // SSE omits the token entirely (DB-only). A valid draft has no token field.
    const { token: _omit, ...withoutToken } = { ...VALID.approval_draft, token: "x" } as Record<string, unknown>;
    void _omit;
    expectOk(withoutToken);
    // Even a present token of ANY shape is ignored by the guard (it neither
    // requires it nor validates it — the signature, not the guard, is the
    // authorization; the guard never re-signs or mutates).
    expectOk({ ...VALID.approval_draft, token: 12345 });
    expectOk({ ...VALID.approval_draft, token: null });
    expectOk({ ...VALID.approval_draft, token: { sig: "anything" } });
});

test("approval_draft — guard is PURE: does not mutate the input frame (no re-sign)", () => {
    const frame = { ...VALID.approval_draft, token: "frozen-token" } as Record<string, unknown>;
    const before = JSON.stringify(frame);
    assertShinraiEvent(frame);
    assert.equal(JSON.stringify(frame), before, "guard must not mutate the frame");
    assert.equal(frame.token, "frozen-token", "token must remain byte-intact");
});

test("approval_draft — accepts the frozen-union action_kind literals (sample)", () => {
    for (const kind of ["email.send", "calendar.create", "files.write"]) {
        expectOk({ ...VALID.approval_draft, action_kind: kind });
    }
});

test("approval_resolved — requires draft_id + outcome strings (RESERVED member still validates)", () => {
    expectMalformed({ type: "approval_resolved", outcome: "approved" }, '"draft_id"');
    expectMalformed({ type: "approval_resolved", draft_id: "d1" }, '"outcome"');
    // outcome is not enum-checked at runtime (any string ok) — documented.
    expectOk({ type: "approval_resolved", draft_id: "d1", outcome: "rejected" });
    expectOk({ type: "approval_resolved", draft_id: "d1", outcome: "expired" });
});

// ─────────── assertShinraiEvent — context-transparency members ───────────────

test("memories_used — requires finite number count", () => {
    expectMalformed({ type: "memories_used" }, '"count"');
    expectMalformed({ type: "memories_used", count: "3" }, '"count"');
    expectMalformed({ type: "memories_used", count: NaN }, '"count"');
    expectOk({ type: "memories_used", count: 0 });
    expectOk({ type: "memories_used", count: 5, items: [{ kind: "episodic", preview: "..." }] });
});

test("model_fallback — requires from, to, reason strings", () => {
    expectMalformed({ type: "model_fallback", to: "b", reason: "r" }, '"from"');
    expectMalformed({ type: "model_fallback", from: "a", reason: "r" }, '"to"');
    expectMalformed({ type: "model_fallback", from: "a", to: "b" }, '"reason"');
});

test("compacted — requires finite tokens_before + tokens_after", () => {
    expectMalformed({ type: "compacted", tokens_after: 1 }, '"tokens_before"');
    expectMalformed({ type: "compacted", tokens_before: 1 }, '"tokens_after"');
    expectMalformed({ type: "compacted", tokens_before: Infinity, tokens_after: 1 }, '"tokens_before"');
    expectOk({ type: "compacted", tokens_before: 0, tokens_after: 0 });
});

test("budget_exceeded — requires finite limit", () => {
    expectMalformed({ type: "budget_exceeded" }, '"limit"');
    expectMalformed({ type: "budget_exceeded", limit: "8192" }, '"limit"');
    expectMalformed({ type: "budget_exceeded", limit: NaN }, '"limit"');
    expectOk({ type: "budget_exceeded", limit: 0 });
});

test("ui_control — requires string action (target/payload optional, RESERVED member)", () => {
    expectMalformed({ type: "ui_control" }, '"action"');
    expectMalformed({ type: "ui_control", action: 1 }, '"action"');
    expectOk({ type: "ui_control", action: "navigate", target: "/files/1", payload: { id: 1 } });
    // action is not enum-checked at runtime (any string passes).
    expectOk({ type: "ui_control", action: "anything" });
});

test("clarify_request — requires run_id, clarify_id, question strings (choices optional)", () => {
    expectMalformed({ type: "clarify_request", clarify_id: "c", question: "q" }, '"run_id"');
    expectMalformed({ type: "clarify_request", run_id: "r", question: "q" }, '"clarify_id"');
    expectMalformed({ type: "clarify_request", run_id: "r", clarify_id: "c" }, '"question"');
    expectOk({ type: "clarify_request", run_id: "r", clarify_id: "c", question: "q", choices: ["a", "b"] });
});

// ─────────── invariants: bilingual + fail-closed (cross-cutting) ─────────────

test("bilingual JA/EN — string payloads pass validation byte-intact (both languages)", () => {
    const ja = "本日の会議の議事録を作成してください。何卒よろしくお願いいたします。";
    const en = "Please draft the minutes for today's meeting. Best regards.";
    expectOk({ type: "message", role: "assistant", content: ja });
    expectOk({ type: "message", role: "assistant", content: en });
    expectOk({ type: "run_error", code: "E_JP", message: "エラーが発生しました" });
    expectOk({ type: "approval_draft", draft_id: "d", action_kind: "email.send", title: "メール送信", summary: "顧客宛", expires_at: "2026-06-14T00:00:00.000Z" });
    // Mixed-language clarify question.
    expectOk({ type: "clarify_request", run_id: "r", clarify_id: "c", question: "Which 会議室? / どの room?" });
});

test("FAIL-CLOSED #5 — the guard throws (never returns false) on every malformed branch", () => {
    // A run of malformed frames: each must THROW, none silently accepted.
    const bad: unknown[] = [
        null,
        {},
        { type: "ghost" },
        { type: "run_started" },
        { type: "message", role: "user", content: "x" },
        { type: "tool_call_done", tool_id: "t", name: "n", ok: "yes", elapsed_ms: 1 },
        { type: "agent_plan", steps: [{ id: "s" }] },
        { type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c", evidence_type: "bogus" }] },
        { type: "approval_draft", draft_id: "d", action_kind: "email.send", title: "t", summary: "s" }, // no expires_at
    ];
    for (const ev of bad) {
        expectMalformed(ev);
    }
});

test("assertShinraiEvent — returns undefined (void) on success, not a value", () => {
    const ret = assertShinraiEvent(VALID.run_started);
    assert.equal(ret, undefined);
});

test("assertShinraiEvent — the SAME object reference can be re-validated (idempotent, no state)", () => {
    const frame = { ...VALID.message };
    expectOk(frame);
    expectOk(frame);
    expectOk(frame);
    // No hidden state: a fresh malformed call after good calls still throws.
    expectMalformed({ type: "message", role: "user", content: "x" });
});

// ═══════════════════════ ADVERSARIAL COVERAGE ADDITIONS ═══════════════════════
// Gap-fill pass: untested isObj edge cases, prototype-pollution as a payload key,
// boxed-primitive rejection (typeof traps), seq/ts boundary completeness, the
// empty-string role branch, nested-validator non-object element variants, frozen
// & null-prototype inputs (purity hardening), control-char / long-string
// byte-intact (the tenant log-injection gotcha), exhaustive per-member coverage
// of EVERY VALID member's missing-discriminant-only frame, and a real
// throw-site instanceof Error proof.

// ── isObj edge cases (the envelope gate) ─────────────────────────────────────

test("isObj gate — rejects functions and boxed/wrapper objects that are not plain frames", () => {
    // A function is typeof "function", not "object" → not a frame.
    expectMalformed(function f() {}, "non-null object");
    expectMalformed(() => {}, "non-null object");
    // Symbol / bigint primitives.
    expectMalformed(Symbol("run_started") as unknown, "non-null object");
    expectMalformed(10n as unknown, "non-null object");
    // A boxed String object has typeof "object" and IS accepted by isObj, but
    // it has no own "type" key → discriminant is undefined → unknown type.
    expectMalformed(new String("run_started") as unknown, "unknown event type");
    // A Number/Boolean wrapper likewise: object, no "type" key.
    expectMalformed(new Number(1) as unknown, "unknown event type");
    expectMalformed(new Boolean(true) as unknown, "unknown event type");
});

test("isObj gate — a typed array / Map / Set is rejected or has no discriminant", () => {
    // Typed arrays are NOT Array.isArray → pass isObj, but carry no "type".
    expectMalformed(new Uint8Array([1, 2, 3]) as unknown, "unknown event type");
    // Map/Set are objects, no own "type" key.
    expectMalformed(new Map() as unknown, "unknown event type");
    expectMalformed(new Set() as unknown, "unknown event type");
    // A Date: object, no "type" key.
    expectMalformed(new Date() as unknown, "unknown event type");
});

test("isObj gate — a null-prototype object with a valid frame still validates", () => {
    // Object.create(null) has no prototype chain; isObj must still accept it and
    // the bracket-access discriminant read must work (no Object.prototype needed).
    const frame = Object.assign(Object.create(null), VALID.run_started);
    expectOk(frame);
    // And a malformed null-prototype frame still throws (the guard does not rely
    // on inherited methods).
    expectMalformed(Object.assign(Object.create(null), { type: "run_started" }), '"run_id"');
});

// ── prototype-pollution as a PAYLOAD key (not just discriminant) ─────────────

test("prototype-pollution — __proto__ / constructor / prototype as own keys do not poison the guard", () => {
    // Carrying these as ordinary own keys on a valid frame must be ignored, not
    // throw, and must NOT mutate Object.prototype.
    const polluted = JSON.parse(
        '{"type":"message","role":"assistant","content":"hi","__proto__":{"polluted":true},"constructor":{"x":1}}',
    );
    expectOk(polluted);
    // Global prototype is untouched.
    assert.equal(({} as Record<string, unknown>)["polluted"], undefined);
    // Object-literal __proto__ key (sets prototype) — frame is still a frame.
    expectOk({ ["__proto__"]: { polluted2: true }, type: "run_started", run_id: "r1" });
    assert.equal(({} as Record<string, unknown>)["polluted2"], undefined);
});

// ── boxed-primitive rejection on required fields (typeof traps) ──────────────

test("reqStr — a boxed String object is NOT a string primitive (rejected)", () => {
    // new String("r1") is typeof "object", so reqStr must reject it.
    expectMalformed({ type: "run_started", run_id: new String("r1") as unknown }, '"run_id"');
    expectMalformed({ type: "text_delta", delta: new String("x") as unknown }, '"delta"');
});

test("reqNum — a boxed Number object is NOT a number primitive (rejected)", () => {
    expectMalformed({ type: "thinking_summary", duration_ms: new Number(1) as unknown }, '"duration_ms"');
    expectMalformed({ type: "budget_exceeded", limit: new Number(0) as unknown }, '"limit"');
});

test("reqBool — a boxed Boolean object is NOT a boolean primitive (rejected)", () => {
    expectMalformed(
        { type: "tool_call_done", tool_id: "t", name: "n", ok: new Boolean(true) as unknown, elapsed_ms: 1 },
        '"ok"',
    );
});

// ── seq / ts boundary completeness ───────────────────────────────────────────

test("seq — null/boolean/object/bigint are rejected; -0 and MAX_VALUE accepted", () => {
    // null !== undefined, so the seq branch runs; null is not a number → throw.
    expectMalformed({ ...VALID.run_started, seq: null }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: true }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: {} }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: [] }, '"seq"');
    expectMalformed({ ...VALID.run_started, seq: 1n as unknown }, '"seq"');
    // Finite boundaries: negative zero and the largest finite double.
    expectOk({ ...VALID.run_started, seq: -0 });
    expectOk({ ...VALID.run_started, seq: Number.MAX_VALUE });
    expectOk({ ...VALID.run_started, seq: Number.MIN_SAFE_INTEGER });
});

test("ts — explicit undefined is allowed (treated as absent); boolean/array/number rejected", () => {
    // Setting ts: undefined explicitly must behave as absent (the `!== undefined`
    // guard short-circuits) → still valid.
    expectOk({ ...VALID.run_started, ts: undefined });
    expectOk({ ...VALID.run_started, seq: undefined });
    expectMalformed({ ...VALID.run_finished, ts: true }, '"ts"');
    expectMalformed({ ...VALID.run_finished, ts: [] }, '"ts"');
    expectMalformed({ ...VALID.run_finished, ts: 0 }, '"ts"');
});

// ── message: the empty-string role hits the "must be assistant" branch ───────

test("message — role is a non-assistant string of EVERY shape (empty/whitespace/cased)", () => {
    expectMalformed({ type: "message", role: "", content: "hi" }, 'must be "assistant"');
    expectMalformed({ type: "message", role: "Assistant", content: "hi" }, 'must be "assistant"');
    expectMalformed({ type: "message", role: "ASSISTANT", content: "hi" }, 'must be "assistant"');
    expectMalformed({ type: "message", role: " assistant", content: "hi" }, 'must be "assistant"');
    expectMalformed({ type: "message", role: "tool", content: "hi" }, 'must be "assistant"');
    // content empty string is a valid string (boundary).
    expectOk({ type: "message", role: "assistant", content: "" });
});

// ── nested validators: non-object element variants ───────────────────────────

test("agent_plan — array/number/boolean/undefined step elements are 'not an object'", () => {
    expectMalformed({ type: "agent_plan", steps: [[]] }, "each step must be an object");
    expectMalformed({ type: "agent_plan", steps: [123] }, "each step must be an object");
    expectMalformed({ type: "agent_plan", steps: [true] }, "each step must be an object");
    expectMalformed({ type: "agent_plan", steps: [undefined] }, "each step must be an object");
    // A step with a wrong-typed (non-string) field other than status.
    expectMalformed({ type: "agent_plan", steps: [{ id: 1, label: "l", persona: "p", status: "done" }] }, '"id"');
    expectMalformed({ type: "agent_plan", steps: [{ id: "s", label: {}, persona: "p", status: "done" }] }, '"label"');
});

test("agent_sources — array/null/undefined citation elements are 'not an object'", () => {
    expectMalformed({ type: "agent_sources", citations: [[]] }, "each citation must be an object");
    expectMalformed({ type: "agent_sources", citations: [null] }, "each citation must be an object");
    expectMalformed({ type: "agent_sources", citations: [undefined] }, "each citation must be an object");
    // evidence_type empty string is not in the enum.
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c", evidence_type: "" }] },
        'must be "chunk" | "table"',
    );
    // ref Infinity / -Infinity rejected (finite-number requirement).
    expectMalformed(
        { type: "agent_sources", citations: [{ ref: -Infinity, document_id: "d", chunk_id: "c", evidence_type: "chunk" }] },
        '"ref"',
    );
    // ref = -0 and ref = 0 are finite numbers (accepted).
    expectOk({ type: "agent_sources", citations: [{ ref: -0, document_id: "d", chunk_id: "c", evidence_type: "chunk" }] });
    // A LATER citation in the array being non-object still throws (loop covers all).
    expectMalformed(
        {
            type: "agent_sources",
            citations: [
                { ref: 1, document_id: "d", chunk_id: "c", evidence_type: "chunk" },
                42,
            ],
        },
        "each citation must be an object",
    );
});

test("citation_verification — ref negative finite is accepted; ref=NaN distinct from missing", () => {
    expectOk({ type: "citation_verification", ref: -3, status: "partial" });
    expectMalformed({ type: "citation_verification", ref: Number.NaN, status: "partial" }, '"ref"');
    // status empty string is still a string → accepted (not enum-checked).
    expectOk({ type: "citation_verification", ref: 1, status: "" });
});

// ── purity hardening: a FROZEN frame validates (guard truly never writes) ─────

test("guard purity — a deeply Object.frozen valid frame validates without throwing", () => {
    const frozen = Object.freeze({ ...VALID.approval_draft, token: Object.freeze({ sig: "x" }) });
    // If the guard attempted any write it would throw a TypeError in strict mode.
    expectOk(frozen);
    expectOk(Object.freeze({ ...VALID.agent_sources }));
    expectOk(Object.freeze({ type: "agent_plan", steps: Object.freeze([Object.freeze({ id: "s", label: "l", persona: "p", status: "done" })]) }));
});

test("guard purity — agent_sources/agent_plan inputs are not mutated by validation", () => {
    const sources = { type: "agent_sources", citations: [{ ref: 1, document_id: "d", chunk_id: "c", evidence_type: "chunk", bbox: null }], trust_score: 0.5 };
    const before = JSON.stringify(sources);
    assertShinraiEvent(sources);
    assert.equal(JSON.stringify(sources), before);
    const plan = { type: "agent_plan", steps: [{ id: "s", label: "l", persona: "p", status: "done" }] };
    const planBefore = JSON.stringify(plan);
    assertShinraiEvent(plan);
    assert.equal(JSON.stringify(plan), planBefore);
});

// ── byte-intact: control chars, NUL, long strings, emoji (no sanitization) ───

test("payloads pass byte-intact — control chars, NUL, long strings, emoji are NOT sanitized", () => {
    // The guard is a type/shape check, NOT a sanitizer. A control-char / NUL /
    // huge string must validate unchanged (the tenant content travels raw; the
    // bus carries RAW content per the module contract).
    const nasty = "line1\nline2\tcol\x00NULbell‮bidi";
    const msg = { type: "message", role: "assistant", content: nasty } as Record<string, unknown>;
    expectOk(msg);
    assert.equal(msg.content, nasty, "content must remain byte-intact (not sanitized)");
    // Very long string (no length cap in the guard).
    const long = "あ".repeat(100_000);
    expectOk({ type: "text_delta", delta: long });
    // Emoji + combining marks in a run_error message.
    expectOk({ type: "run_error", code: "E_😵", message: "失敗́しました 🔥" });
});

// ── exhaustive: EVERY member with ONLY the discriminant throws (no silent pass) ─

test("every member — a frame with ONLY a valid `type` and no required fields THROWS", () => {
    // Members whose ONLY required fields are envelope-level would pass; but every
    // member here has ≥1 required payload field EXCEPT none — so each must throw.
    // (This guards against a future member being added to the union/const without
    // a corresponding required-field check, which would silently pass here.)
    const membersWithRequiredFields = SHINRAI_EVENT_TYPES.filter(
        // every current member has at least one required payload field
        () => true,
    );
    for (const t of membersWithRequiredFields) {
        // type-only frame: must throw for every member (none is payload-free).
        expectMalformed({ type: t });
    }
});

// ── real throw-site error semantics ──────────────────────────────────────────

test("MalformedShinraiEvent — thrown by the guard is catchable as Error with a real stack", () => {
    let caught: unknown;
    try {
        assertShinraiEvent({ type: "nope" });
    } catch (e) {
        caught = e;
    }
    assert.ok(caught instanceof Error, "must be an Error");
    assert.ok(caught instanceof MalformedShinraiEvent, "must be the specific subclass");
    const err = caught as MalformedShinraiEvent;
    assert.equal(err.name, "MalformedShinraiEvent");
    assert.equal(typeof err.stack, "string");
    assert.ok((err.stack ?? "").includes("MalformedShinraiEvent"), "stack names the error class");
    // The message carries machine-actionable detail (the offending type).
    assert.ok(err.message.includes("nope"), "message echoes the bad discriminant");
});

// ── SHINRAI_EVENT_TYPES const-array immutability intent ──────────────────────

test("SHINRAI_EVENT_TYPES — preserves declaration order (append-only contract)", () => {
    // The append-only union doctrine: the first members are the lifecycle frames
    // and the moat/mesh members appear at their stable indices. Lock the order so
    // an accidental reorder (which breaks no test above) is caught.
    assert.equal(SHINRAI_EVENT_TYPES[0], "run_started");
    assert.equal(SHINRAI_EVENT_TYPES[1], "run_finished");
    assert.equal(SHINRAI_EVENT_TYPES[2], "run_error");
    // Members are pinned by index FROM THE START, never by offset from the end.
    // End-relative offsets fail on every legitimate append, which is the opposite
    // of the append-only contract this test exists to protect — they broke here
    // the moment the caption frames and the workspace frames landed together.
    assert.equal(SHINRAI_EVENT_TYPES[22], "clarify_request");
    assert.deepEqual(SHINRAI_EVENT_TYPES.slice(23, 26), [
        "caption_partial",
        "caption_final",
        "caption_status",
    ]);
    assert.equal(SHINRAI_EVENT_TYPES[51], "agent_destroyed");
    assert.equal(SHINRAI_EVENT_TYPES[60], "task_failed");
    assert.equal(SHINRAI_EVENT_TYPES[66], "recipe_cancelled");
    assert.equal(SHINRAI_EVENT_TYPES[72], "tool_invocation_cancelled");
    assert.equal(SHINRAI_EVENT_TYPES[78], "pipeline_cancelled");
    // Every member of the runtime const has a happy-path frame in VALID and
    // round-trips through the guard (cross-check const ↔ guard ↔ table).
    for (const t of SHINRAI_EVENT_TYPES) {
        assert.ok(t in VALID, `VALID missing a frame for ${t}`);
        expectOk(VALID[t]);
    }
});

// ── envelope checks run BEFORE the switch (order proof) ──────────────────────

test("envelope — seq/ts are validated even on an otherwise-valid member (pre-switch)", () => {
    // A bad seq on a fully-valid approval_draft must still throw the seq error,
    // proving the envelope gate runs before (and independent of) the member switch.
    expectMalformed({ ...VALID.approval_draft, seq: Number.NaN }, '"seq"');
    expectMalformed({ ...VALID.agent_sources, ts: 5 }, '"ts"');
    // And a bad discriminant short-circuits before any seq/ts inspection.
    const bad = expectMalformed({ type: "ghost", seq: Number.NaN });
    assert.ok(bad.message.includes("unknown event type"), "unknown-type wins over seq");
});
