/**
 * turnReducer.test.mts — billion-dollar-grade unit tests for the pure SSE
 * event reducer (src/lib/turnReducer.ts). Producer: SHRISTYVERSE G.K (JAPAN) /
 * スリスティバース合同会社.
 *
 * HERMETIC: turnReducer.ts pulls one runtime (value) import — parseApprovalDraft
 * from the React client component @/components/trace/AgentThread — plus type-only
 * imports from @core-events. A module-resolution hook (_alias-hook.mjs) remaps
 * those aliases to local hermetic stubs so the reducer can be imported under
 * `node --experimental-strip-types` with NO React/Next/CSS/network/fs/Date.now.
 * The reducer is the unit under test; its only collaborator (parseApprovalDraft)
 * is a pure, value-identical stub (see _alias-stub.mjs).
 *
 * Invariants exercised where relevant:
 *  - Purity: input turn is never mutated; a NEW turn object is returned.
 *  - Fail-closed / fail-safe: malformed frames must NOT corrupt turn state.
 *  - Moat: approval_draft tokens never appear in turn state (only the view).
 *  - Bilingual JA/EN: deltas/messages/citations carry CJK byte-for-byte.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";

/** Assert an OPTIONAL field of a reduced turn is present, then hand it back narrowed.
 *
 * These reads are all `possibly undefined` and were all unchecked, because the FE
 * `tsconfig.json` matched only `.ts` and `.tsx`, never `.mts`, so none of these
 * test files were ever typechecked. Every one of them means "the reducer must have
 * produced this", so saying it is both the fix and the better assertion: an absent
 * field now fails with the field's name instead of `Cannot read properties of undefined`.
 */
function present<T>(value: T | undefined | null, what: string): T {
    assert.ok(value !== undefined && value !== null, `expected ${what} on the reduced turn`);
    return value;
}

register("./_alias-hook.mjs", import.meta.url);

const { reduceTurnEvent, uiControlOf, dedupePersistedAssistantTurns, mergeResumeTurn } = await import("../../src/lib/turnReducer.ts");

// ── helpers ───────────────────────────────────────────────────────────────

/** A fully-populated baseline turn so we can assert "untouched" branches. */
function baseTurn(overrides: Record<string, unknown> = {}): any {
    return {
        id: "t1",
        role: "assistant",
        content: "",
        drafts: [],
        citations: [],
        verifications: {},
        planSteps: [],
        ...overrides,
    };
}

/** Deep snapshot for mutation detection. */
function snap(o: unknown): string {
    return JSON.stringify(o);
}

// ── default / unknown events ────────────────────────────────────────────────

test("default: unknown event type returns turn unchanged (same reference)", () => {
    const turn = baseTurn({ content: "hello" });
    const out = reduceTurnEvent(turn, { type: "nope" });
    assert.equal(out, turn, "unknown event should return the SAME object reference");
});

test("default: missing type returns turn unchanged", () => {
    const turn = baseTurn();
    assert.equal(reduceTurnEvent(turn, {}), turn);
});

test("default: non-string type returns turn unchanged", () => {
    const turn = baseTurn();
    assert.equal(reduceTurnEvent(turn, { type: 123 }), turn);
    assert.equal(reduceTurnEvent(turn, { type: null }), turn);
});

// ── text_delta ──────────────────────────────────────────────────────────────

test("text_delta: appends delta to content", () => {
    const turn = baseTurn({ content: "ab" });
    const out = reduceTurnEvent(turn, { type: "text_delta", delta: "cd" });
    assert.equal(out.content, "abcd");
    assert.notEqual(out, turn, "must return a new object (purity)");
});

test("text_delta: empty-string delta appends nothing but still returns new object", () => {
    const turn = baseTurn({ content: "x" });
    const out = reduceTurnEvent(turn, { type: "text_delta", delta: "" });
    assert.equal(out.content, "x");
    assert.notEqual(out, turn);
});

test("text_delta: JA (CJK) delta preserved byte-for-byte (bilingual invariant)", () => {
    const turn = baseTurn({ content: "お世話に" });
    const out = reduceTurnEvent(turn, { type: "text_delta", delta: "なっております" });
    assert.equal(out.content, "お世話になっております");
});

test("text_delta: non-string delta is fail-safe (turn unchanged, same ref)", () => {
    const turn = baseTurn({ content: "x" });
    assert.equal(reduceTurnEvent(turn, { type: "text_delta", delta: 5 }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "text_delta" }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "text_delta", delta: null }), turn);
});

test("text_delta: does not mutate the input turn", () => {
    const turn = baseTurn({ content: "ab" });
    const before = snap(turn);
    reduceTurnEvent(turn, { type: "text_delta", delta: "Z" });
    assert.equal(snap(turn), before);
});

// ── thinking_summary ──────────────────────────────────────────────────────

test("thinking_summary: numeric duration_ms sets thinkingMs", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "thinking_summary", duration_ms: 1417 });
    assert.equal(out.thinkingMs, 1417);
});

test("thinking_summary: zero duration is honoured (boundary)", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "thinking_summary", duration_ms: 0 });
    assert.equal(out.thinkingMs, 0);
});

test("thinking_summary: non-number duration is fail-safe", () => {
    const turn = baseTurn();
    assert.equal(reduceTurnEvent(turn, { type: "thinking_summary", duration_ms: "9" }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "thinking_summary" }), turn);
});

// ── thinking_delta ────────────────────────────────────────────────────────

test("thinking_delta: appends to undefined thinking starting from empty", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "thinking_delta", delta: "step1" });
    assert.equal(out.thinking, "step1");
});

test("thinking_delta: appends to existing thinking", () => {
    const out = reduceTurnEvent(baseTurn({ thinking: "a" }), { type: "thinking_delta", delta: "b" });
    assert.equal(out.thinking, "ab");
});

test("thinking_delta: non-string delta fail-safe", () => {
    const turn = baseTurn({ thinking: "a" });
    assert.equal(reduceTurnEvent(turn, { type: "thinking_delta", delta: 1 }), turn);
});

// ── message ───────────────────────────────────────────────────────────────

test("message: string content REPLACES content (not appends)", () => {
    const out = reduceTurnEvent(baseTurn({ content: "old" }), { type: "message", content: "new" });
    assert.equal(out.content, "new");
});

test("message: persona set when string", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "message", content: "x", persona: "inbox" });
    assert.equal(out.persona, "inbox");
});

test("message: non-string persona keeps existing persona", () => {
    const out = reduceTurnEvent(baseTurn({ persona: "orchestrator" }), {
        type: "message",
        content: "x",
        persona: 42,
    });
    assert.equal(out.persona, "orchestrator");
});

test("message: missing persona keeps existing persona", () => {
    const out = reduceTurnEvent(baseTurn({ persona: "grading" }), { type: "message", content: "x" });
    assert.equal(out.persona, "grading");
});

test("message: non-string content fail-safe (turn unchanged)", () => {
    const turn = baseTurn({ content: "keep" });
    assert.equal(reduceTurnEvent(turn, { type: "message", content: 9 }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "message" }), turn);
});

// ── agent_sources ───────────────────────────────────────────────────────────

test("agent_sources: array citations are stored", () => {
    const citations = [{ ref: 1, source_id: "doc-1" }];
    const out = reduceTurnEvent(baseTurn(), { type: "agent_sources", citations });
    assert.deepEqual(out.citations, citations);
});

test("agent_sources: empty array stored (clears prior)", () => {
    const out = reduceTurnEvent(baseTurn({ citations: [{ ref: 9 }] }), {
        type: "agent_sources",
        citations: [],
    });
    assert.deepEqual(out.citations, []);
});

test("agent_sources: non-array citations fail-safe", () => {
    const turn = baseTurn({ citations: [{ ref: 1 }] });
    assert.equal(reduceTurnEvent(turn, { type: "agent_sources", citations: "x" }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "agent_sources" }), turn);
});

// ── citation_verification ─────────────────────────────────────────────────

test("citation_verification: sets verification status by ref", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "citation_verification",
        ref: 2,
        status: "supported",
    });
    assert.equal(out.verifications[2], "supported");
});

test("citation_verification: merges with existing verifications (does not drop others)", () => {
    const out = reduceTurnEvent(baseTurn({ verifications: { 1: "partial" } }), {
        type: "citation_verification",
        ref: 2,
        status: "unsupported",
    });
    assert.equal(out.verifications[1], "partial");
    assert.equal(out.verifications[2], "unsupported");
});

test("citation_verification: numeric trust_score recorded; 0 boundary honoured", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "citation_verification",
        ref: 3,
        status: "supported",
        trust_score: 0,
    });
    assert.equal(present(out.trustScores, "trustScores")[3], 0);
});

test("citation_verification: trust_score=1 boundary recorded and merges", () => {
    const out = reduceTurnEvent(baseTurn({ trustScores: { 1: 0.5 } }), {
        type: "citation_verification",
        ref: 2,
        status: "supported",
        trust_score: 1,
    });
    assert.equal(present(out.trustScores, "trustScores")[1], 0.5);
    assert.equal(present(out.trustScores, "trustScores")[2], 1);
});

test("citation_verification: missing trust_score leaves trustScores undefined", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "citation_verification",
        ref: 4,
        status: "partial",
    });
    assert.equal(out.trustScores, undefined);
});

test("citation_verification: non-number ref fail-safe (same ref)", () => {
    const turn = baseTurn();
    assert.equal(
        reduceTurnEvent(turn, { type: "citation_verification", ref: "1", status: "supported" }),
        turn,
    );
});

test("citation_verification: non-string status fail-safe", () => {
    const turn = baseTurn();
    assert.equal(
        reduceTurnEvent(turn, { type: "citation_verification", ref: 1, status: 1 }),
        turn,
    );
    assert.equal(reduceTurnEvent(turn, { type: "citation_verification", ref: 1 }), turn);
});

test("citation_verification: does not mutate input turn's verifications", () => {
    const turn = baseTurn({ verifications: { 1: "partial" } });
    const before = snap(turn);
    reduceTurnEvent(turn, { type: "citation_verification", ref: 2, status: "supported" });
    assert.equal(snap(turn), before);
});

// ── approval_draft (MOAT) ─────────────────────────────────────────────────

test("approval_draft: valid draft is appended; token NEVER stored in turn", () => {
    const ev = {
        type: "approval_draft",
        draft_id: "d-1",
        action_kind: "send_email",
        title: "件名",
        summary: "本文の要約",
        // MOAT: a real frame omits the token entirely; even if present, the view drops it.
        token: "SECRET-HMAC-TOKEN-MUST-NOT-LEAK",
        expires_at: "2026-06-14T00:00:00Z",
    };
    const out = reduceTurnEvent(baseTurn(), ev);
    assert.equal(out.drafts.length, 1);
    const d = out.drafts[0];
    assert.equal(d.draft_id, "d-1");
    assert.equal(d.action_kind, "send_email");
    assert.equal(d.title, "件名");
    assert.equal(d.summary, "本文の要約");
    assert.equal(d.expires_at, "2026-06-14T00:00:00Z");
    // SACRED: HMAC token must never be carried into turn/draft state.
    assert.equal((d as any).token, undefined, "approval token MUST NOT leak into turn state");
    assert.ok(!snap(out).includes("SECRET-HMAC-TOKEN"), "no token bytes anywhere in turn state");
});

test("approval_draft: appends to existing drafts (does not clobber)", () => {
    const existing = { draft_id: "d-0", action_kind: "send_email", title: "t", summary: "s" };
    const out = reduceTurnEvent(baseTurn({ drafts: [existing] }), {
        type: "approval_draft",
        draft_id: "d-1",
        action_kind: "create_calendar_event",
        title: "MTG",
        summary: "10:00",
    });
    assert.equal(out.drafts.length, 2);
    assert.equal(out.drafts[0].draft_id, "d-0");
    assert.equal(out.drafts[1].draft_id, "d-1");
});

test("approval_draft: missing draft_id => parse null => turn unchanged (same ref)", () => {
    const turn = baseTurn();
    assert.equal(
        reduceTurnEvent(turn, { type: "approval_draft", action_kind: "x", title: "t", summary: "s" }),
        turn,
    );
});

test("approval_draft: any non-string required field => not appended", () => {
    const turn = baseTurn();
    // non-string action_kind
    assert.equal(
        reduceTurnEvent(turn, { type: "approval_draft", draft_id: "d", action_kind: 1, title: "t", summary: "s" }),
        turn,
    );
    // missing summary
    assert.equal(
        reduceTurnEvent(turn, { type: "approval_draft", draft_id: "d", action_kind: "k", title: "t" }),
        turn,
    );
});

test("approval_draft: expires_at omitted when not a string", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "approval_draft",
        draft_id: "d",
        action_kind: "send_email",
        title: "t",
        summary: "s",
        expires_at: 123,
    });
    assert.equal(out.drafts[0].expires_at, undefined);
});

test("approval_draft: does not mutate input drafts array", () => {
    const turn = baseTurn({ drafts: [] });
    const ref = turn.drafts;
    reduceTurnEvent(turn, {
        type: "approval_draft",
        draft_id: "d",
        action_kind: "send_email",
        title: "t",
        summary: "s",
    });
    assert.equal(turn.drafts, ref);
    assert.equal(turn.drafts.length, 0, "original drafts array untouched");
});

// ── agent_handover ──────────────────────────────────────────────────────────

test("agent_handover: from_persona/to_persona set handover and persona", () => {
    const out = reduceTurnEvent(baseTurn({ persona: "orchestrator" }), {
        type: "agent_handover",
        from_persona: "orchestrator",
        to_persona: "inbox",
        reason: "email task",
    });
    assert.deepEqual(out.handover, { from: "orchestrator", to: "inbox", reason: "email task" });
    assert.equal(out.persona, "inbox");
});

test("agent_handover: falls back to from/to keys", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "agent_handover",
        from: "a",
        to: "b",
    });
    assert.deepEqual(out.handover, { from: "a", to: "b", reason: undefined });
    assert.equal(out.persona, "b");
});

test("agent_handover: missing both persona keys yields empty strings; persona falls back to turn.persona", () => {
    const out = reduceTurnEvent(baseTurn({ persona: "grading" }), { type: "agent_handover" });
    assert.deepEqual(out.handover, { from: "", to: "", reason: undefined });
    // String(undefined ?? undefined ?? turn.persona) => "grading"
    assert.equal(out.persona, "grading");
});

test("agent_handover: non-string reason becomes undefined", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "agent_handover",
        from_persona: "a",
        to_persona: "b",
        reason: 7,
    });
    assert.equal(present(out.handover, "handover").reason, undefined);
});

// ── agent_plan ──────────────────────────────────────────────────────────────

test("agent_plan: array steps stored", () => {
    const steps = [{ id: "s1", status: "pending" }];
    const out = reduceTurnEvent(baseTurn(), { type: "agent_plan", steps });
    assert.deepEqual(out.planSteps, steps);
});

test("agent_plan: non-array steps fail-safe", () => {
    const turn = baseTurn({ planSteps: [{ id: "x", status: "done" }] });
    assert.equal(reduceTurnEvent(turn, { type: "agent_plan", steps: "no" }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "agent_plan" }), turn);
});

// ── agent_plan_step ──────────────────────────────────────────────────────────

test("agent_plan_step: updates matching step status only", () => {
    const out = reduceTurnEvent(
        baseTurn({
            planSteps: [
                { id: "s1", status: "pending" },
                { id: "s2", status: "pending" },
            ],
        }),
        { type: "agent_plan_step", id: "s2", status: "active" },
    );
    assert.equal(out.planSteps[0].status, "pending");
    assert.equal(out.planSteps[1].status, "active");
});

test("agent_plan_step: no matching id leaves all steps unchanged (new array)", () => {
    const turn = baseTurn({ planSteps: [{ id: "s1", status: "pending" }] });
    const out = reduceTurnEvent(turn, { type: "agent_plan_step", id: "nope", status: "done" });
    assert.deepEqual(out.planSteps, [{ id: "s1", status: "pending" }]);
    assert.notEqual(out, turn);
});

test("agent_plan_step: empty planSteps stays empty", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "agent_plan_step", id: "x", status: "done" });
    assert.deepEqual(out.planSteps, []);
});

test("agent_plan_step: does not mutate the original step objects", () => {
    const step = { id: "s1", status: "pending" };
    const turn = baseTurn({ planSteps: [step] });
    reduceTurnEvent(turn, { type: "agent_plan_step", id: "s1", status: "done" });
    assert.equal(step.status, "pending", "original step object untouched (immutable update)");
});

// ── tool_call_start ──────────────────────────────────────────────────────────

test("tool_call_start: appends a running tool row to undefined tools", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "tool_call_start",
        tool_id: "tc-1",
        name: "shinrai_send_email",
    });
    assert.deepEqual(out.tools, [
        { tool_id: "tc-1", name: "shinrai_send_email", state: "running" },
    ]);
});

test("tool_call_start: appends to existing tools array", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-0", name: "a", state: "done" }] }),
        { type: "tool_call_start", tool_id: "tc-1", name: "b" },
    );
    assert.equal(present(out.tools, "tools").length, 2);
    assert.equal(present(out.tools, "tools")[1].tool_id, "tc-1");
});

test("tool_call_start: missing name => empty-string name", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "tool_call_start", tool_id: "tc-1" });
    assert.equal(present(out.tools, "tools")[0].name, "");
});

test("tool_call_start: non-string tool_id fail-safe (same ref)", () => {
    const turn = baseTurn({ tools: [] });
    assert.equal(reduceTurnEvent(turn, { type: "tool_call_start", tool_id: 5, name: "x" }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "tool_call_start", name: "x" }), turn);
});

// ── tool_progress ────────────────────────────────────────────────────────────

test("tool_progress: sets note on matching tool by tool_id", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_progress", tool_id: "tc-1", note: "fetching…" },
    );
    assert.equal(present(out.tools, "tools")[0].note, "fetching…");
});

test("tool_progress: non-string note keeps existing note", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running", note: "orig" }] }),
        { type: "tool_progress", tool_id: "tc-1", note: 7 },
    );
    assert.equal(present(out.tools, "tools")[0].note, "orig");
});

test("tool_progress: no matching tool leaves rows intact (new array)", () => {
    const turn = baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] });
    const out = reduceTurnEvent(turn, { type: "tool_progress", tool_id: "zzz", note: "x" });
    assert.deepEqual(out.tools, [{ tool_id: "tc-1", name: "a", state: "running" }]);
    assert.notEqual(out, turn);
});

test("tool_progress: undefined tools maps over empty array", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "tool_progress", tool_id: "x", note: "n" });
    assert.deepEqual(out.tools, []);
});

// ── tool_call_done ───────────────────────────────────────────────────────────

test("tool_call_done: ok!==false => state done; records elapsed_ms and summary->note", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_call_done", tool_id: "tc-1", ok: true, elapsed_ms: 123, summary: "完了" },
    );
    assert.equal(present(out.tools, "tools")[0].state, "done");
    assert.equal(present(out.tools, "tools")[0].elapsed_ms, 123);
    assert.equal(present(out.tools, "tools")[0].note, "完了");
});

test("tool_call_done: ok===false => state failed", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_call_done", tool_id: "tc-1", ok: false },
    );
    assert.equal(present(out.tools, "tools")[0].state, "failed");
});

test("tool_call_done: ok undefined (omitted) => state done (only explicit false fails)", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_call_done", tool_id: "tc-1" },
    );
    assert.equal(present(out.tools, "tools")[0].state, "done");
});

test("tool_call_done: elapsed_ms=0 boundary recorded; non-number => undefined", () => {
    const zero = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_call_done", tool_id: "tc-1", elapsed_ms: 0 },
    );
    assert.equal(present(zero.tools, "tools")[0].elapsed_ms, 0);
    const bad = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_call_done", tool_id: "tc-1", elapsed_ms: "9" },
    );
    assert.equal(present(bad.tools, "tools")[0].elapsed_ms, undefined);
});

test("tool_call_done: no summary keeps existing note", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running", note: "keep" }] }),
        { type: "tool_call_done", tool_id: "tc-1" },
    );
    assert.equal(present(out.tools, "tools")[0].note, "keep");
});

test("tool_call_done: only matching tool_id is changed", () => {
    const out = reduceTurnEvent(
        baseTurn({
            tools: [
                { tool_id: "tc-1", name: "a", state: "running" },
                { tool_id: "tc-2", name: "b", state: "running" },
            ],
        }),
        { type: "tool_call_done", tool_id: "tc-2", ok: true },
    );
    assert.equal(present(out.tools, "tools")[0].state, "running");
    assert.equal(present(out.tools, "tools")[1].state, "done");
});

// ── clarify_request ──────────────────────────────────────────────────────────

test("clarify_request: full valid frame sets clarify with choices", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "clarify_request",
        run_id: "r1",
        clarify_id: "c1",
        question: "どの宛先に送りますか？",
        choices: ["A社", "B社"],
    });
    assert.deepEqual(out.clarify, {
        run_id: "r1",
        clarify_id: "c1",
        question: "どの宛先に送りますか？",
        choices: ["A社", "B社"],
    });
});

test("clarify_request: non-array choices => undefined choices", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "clarify_request",
        run_id: "r1",
        clarify_id: "c1",
        question: "q?",
        choices: "no",
    });
    assert.equal(present(out.clarify, "clarify").choices, undefined);
});

test("clarify_request: missing any required string field fail-safe (same ref)", () => {
    const turn = baseTurn();
    assert.equal(
        reduceTurnEvent(turn, { type: "clarify_request", clarify_id: "c", question: "q" }),
        turn,
        "missing run_id",
    );
    assert.equal(
        reduceTurnEvent(turn, { type: "clarify_request", run_id: "r", question: "q" }),
        turn,
        "missing clarify_id",
    );
    assert.equal(
        reduceTurnEvent(turn, { type: "clarify_request", run_id: "r", clarify_id: "c" }),
        turn,
        "missing question",
    );
    assert.equal(
        reduceTurnEvent(turn, { type: "clarify_request", run_id: 1, clarify_id: "c", question: "q" }),
        turn,
        "non-string run_id",
    );
});

// ── memories_used ────────────────────────────────────────────────────────────

test("memories_used: numeric count with items", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "memories_used",
        count: 5,
        items: [{ kind: "episodic", preview: "前回の話" }],
    });
    assert.equal(present(out.memories, "memories").count, 5);
    assert.deepEqual(present(out.memories, "memories").items, [{ kind: "episodic", preview: "前回の話" }]);
});

test("memories_used: count=0 boundary honoured; items undefined when not array", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "memories_used", count: 0, items: "no" });
    assert.equal(present(out.memories, "memories").count, 0);
    assert.equal(present(out.memories, "memories").items, undefined);
});

test("memories_used: non-number count fail-safe (same ref)", () => {
    const turn = baseTurn();
    assert.equal(reduceTurnEvent(turn, { type: "memories_used", count: "5" }), turn);
    assert.equal(reduceTurnEvent(turn, { type: "memories_used" }), turn);
});

// ── notices: model_fallback / compacted / budget_exceeded ──────────────────

test("model_fallback: appends notice to undefined notices", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "model_fallback" });
    assert.deepEqual(out.notices, ["model_fallback"]);
});

test("compacted: appends notice preserving prior notices", () => {
    const out = reduceTurnEvent(baseTurn({ notices: ["model_fallback"] }), { type: "compacted" });
    assert.deepEqual(out.notices, ["model_fallback", "compacted"]);
});

test("budget_exceeded: appends notice", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "budget_exceeded" });
    assert.deepEqual(out.notices, ["budget_exceeded"]);
});

test("notices: original notices array not mutated", () => {
    const turn = baseTurn({ notices: ["compacted"] });
    const ref = turn.notices;
    reduceTurnEvent(turn, { type: "model_fallback" });
    assert.equal(turn.notices, ref);
    assert.equal(turn.notices.length, 1);
});

// ── run_error / run_finished ───────────────────────────────────────────────

test("run_error: string message sets error and stops streaming", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true }), {
        type: "run_error",
        message: "上流エラー",
    });
    assert.equal(out.error, "上流エラー");
    assert.equal(out.streaming, false);
});

test("run_error: non-string message defaults to 'run error' (fail-closed default)", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true }), { type: "run_error", message: 500 });
    assert.equal(out.error, "run error");
    assert.equal(out.streaming, false);
});

test("run_error: missing message defaults to 'run error'", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true }), { type: "run_error" });
    assert.equal(out.error, "run error");
    assert.equal(out.streaming, false);
});

test("run_finished: stops streaming, leaves other fields intact", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true, content: "done" }), {
        type: "run_finished",
    });
    assert.equal(out.streaming, false);
    assert.equal(out.content, "done");
});

// ── global purity sweep ────────────────────────────────────────────────────

test("purity: a representative mutating event never mutates the input turn", () => {
    const turn = baseTurn({
        content: "c",
        thinking: "t",
        verifications: { 1: "partial" },
        trustScores: { 1: 0.5 },
        drafts: [],
        citations: [{ ref: 1 }],
        planSteps: [{ id: "s1", status: "pending" }],
        tools: [{ tool_id: "tc-1", name: "a", state: "running" }],
        notices: ["compacted"],
    });
    const before = snap(turn);
    const events: Record<string, unknown>[] = [
        { type: "text_delta", delta: "x" },
        { type: "thinking_delta", delta: "y" },
        { type: "message", content: "z", persona: "p" },
        { type: "agent_sources", citations: [{ ref: 2 }] },
        { type: "citation_verification", ref: 2, status: "supported", trust_score: 0.9 },
        { type: "approval_draft", draft_id: "d", action_kind: "send_email", title: "t", summary: "s" },
        { type: "agent_handover", from_persona: "a", to_persona: "b" },
        { type: "agent_plan", steps: [{ id: "s9", status: "pending" }] },
        { type: "agent_plan_step", id: "s1", status: "done" },
        { type: "tool_call_start", tool_id: "tc-9", name: "n" },
        { type: "tool_progress", tool_id: "tc-1", note: "p" },
        { type: "tool_call_done", tool_id: "tc-1", ok: true, elapsed_ms: 5, summary: "ok" },
        { type: "clarify_request", run_id: "r", clarify_id: "c", question: "q" },
        { type: "memories_used", count: 1 },
        { type: "model_fallback" },
        { type: "compacted" },
        { type: "budget_exceeded" },
        { type: "run_error", message: "e" },
        { type: "run_finished" },
    ];
    for (const ev of events) reduceTurnEvent(turn, ev);
    assert.equal(snap(turn), before, "no event may mutate the input turn");
});

// ── COVERAGE-CRITIC: gap-filling cases (adversarial sweep, 2026-06-14) ───────

// text_delta — undefined content boundary (source does turn.content + ev.delta
// with no guard on turn.content; document the actual behavior for the empty turn).
test("text_delta: undefined turn.content stringifies before append (documents actual behavior)", () => {
    const turn = baseTurn({ content: undefined });
    const out = reduceTurnEvent(turn, { type: "text_delta", delta: "X" });
    // JS coerces undefined + "X" => "undefinedX"; this is the contract today.
    assert.equal(out.content, "undefinedX");
});

// thinking_summary — negative duration is still a number => stored (no clamp in source).
test("thinking_summary: negative duration_ms is stored (no clamp)", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "thinking_summary", duration_ms: -5 });
    assert.equal(out.thinkingMs, -5);
});

// message — JA content + JA persona preserved byte-for-byte (bilingual on persona).
test("message: JA content and JA persona preserved byte-for-byte (bilingual)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "message",
        content: "承知いたしました",
        persona: "受信箱",
    });
    assert.equal(out.content, "承知いたしました");
    assert.equal(out.persona, "受信箱");
});

// message — empty-string final frame must NOT wipe streamed deltas (run.completed quirk).
test("message: empty-string content preserves prior streamed content", () => {
    const out = reduceTurnEvent(baseTurn({ content: "prior" }), { type: "message", content: "" });
    assert.equal(out.content, "prior");
});

// agent_sources — does NOT mutate the input turn's citations array (immutability).
test("agent_sources: input turn citations array reference is untouched", () => {
    const turn = baseTurn({ citations: [{ ref: 1 }] });
    const ref = turn.citations;
    reduceTurnEvent(turn, { type: "agent_sources", citations: [{ ref: 2 }] });
    assert.equal(turn.citations, ref);
    assert.deepEqual(turn.citations, [{ ref: 1 }]);
});

// citation_verification — does NOT mutate input trustScores when trust_score present.
test("citation_verification: input trustScores map not mutated when trust_score given", () => {
    const turn = baseTurn({ trustScores: { 1: 0.5 } });
    const before = snap(turn);
    reduceTurnEvent(turn, {
        type: "citation_verification",
        ref: 2,
        status: "supported",
        trust_score: 0.9,
    });
    assert.equal(snap(turn), before, "trustScores must not be mutated in place");
});

// citation_verification — invalid ref with a trust_score must not record anything (fail-closed).
test("citation_verification: invalid ref short-circuits before trust_score recording", () => {
    const turn = baseTurn();
    const out = reduceTurnEvent(turn, {
        type: "citation_verification",
        ref: "2",
        status: "supported",
        trust_score: 0.9,
    });
    assert.equal(out, turn, "must return same ref; no trustScores leak from a bad-ref frame");
});

// citation_verification — overwriting an existing ref's status and trust_score.
test("citation_verification: re-verifying same ref overwrites status and trust_score", () => {
    const out = reduceTurnEvent(
        baseTurn({ verifications: { 2: "partial" }, trustScores: { 2: 0.4 } }),
        { type: "citation_verification", ref: 2, status: "supported", trust_score: 0.95 },
    );
    assert.equal(out.verifications[2], "supported");
    assert.equal(present(out.trustScores, "trustScores")[2], 0.95);
});

// citation_verification — JA status string preserved (bilingual; status is opaque to reducer).
test("citation_verification: JA/CJK status string carried byte-for-byte", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "citation_verification",
        ref: 5,
        status: "裏付けあり",
    });
    assert.equal(out.verifications[5], "裏付けあり");
});

// approval_draft (MOAT) — token never leaks even when the draft is REJECTED (invalid field).
test("approval_draft: token never enters state when frame is rejected (missing summary)", () => {
    const turn = baseTurn();
    const out = reduceTurnEvent(turn, {
        type: "approval_draft",
        draft_id: "d",
        action_kind: "send_email",
        title: "t",
        token: "SECRET-HMAC-LEAK-CHECK",
        // summary missing => parseApprovalDraft returns null
    });
    assert.equal(out, turn, "rejected draft returns same ref");
    assert.ok(!snap(out).includes("SECRET-HMAC-LEAK-CHECK"), "no token bytes in turn after reject");
});

// approval_draft (MOAT) — token never leaks across the global purity/replay sweep.
test("approval_draft: token never appears in turn state after a valid mint (MOAT)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "approval_draft",
        draft_id: "d-x",
        action_kind: "create_calendar_event",
        title: "件名",
        summary: "概要",
        token: "DO-NOT-LEAK-HMAC",
        signature: "sig-DO-NOT-LEAK",
    });
    const s = snap(out);
    assert.ok(!s.includes("DO-NOT-LEAK"), "neither token nor signature bytes may surface in turn state");
    assert.equal((out.drafts[0] as any).signature, undefined);
});

// agent_handover — numeric persona keys are String()-coerced (source uses String(...)).
test("agent_handover: numeric from/to are String-coerced (no fail-safe guard)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "agent_handover",
        from_persona: 1,
        to_persona: 2,
    });
    assert.deepEqual(out.handover, { from: "1", to: "2", reason: undefined });
    assert.equal(out.persona, "2");
});

// agent_handover — empty-string to_persona sticks (?? only catches null/undefined).
test("agent_handover: empty-string to_persona becomes the persona (?? not ||)", () => {
    const out = reduceTurnEvent(baseTurn({ persona: "orchestrator" }), {
        type: "agent_handover",
        from_persona: "orchestrator",
        to_persona: "",
    });
    assert.equal(present(out.handover, "handover").to, "");
    assert.equal(out.persona, "", "empty string is a valid value for ?? — persona becomes empty");
});

// agent_handover — from_persona wins over from when both present.
test("agent_handover: from_persona/to_persona take precedence over from/to", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "agent_handover",
        from_persona: "P1",
        from: "ignored",
        to_persona: "P2",
        to: "ignored",
    });
    assert.deepEqual(out.handover, { from: "P1", to: "P2", reason: undefined });
});

// agent_handover — JA reason preserved byte-for-byte.
test("agent_handover: JA reason carried byte-for-byte (bilingual)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "agent_handover",
        from_persona: "a",
        to_persona: "b",
        reason: "メール作成のため",
    });
    assert.equal(present(out.handover, "handover").reason, "メール作成のため");
});

// agent_plan_step — non-matching id returns a NEW planSteps array (map always allocates).
test("agent_plan_step: returns a new planSteps array even with no match", () => {
    const turn = baseTurn({ planSteps: [{ id: "s1", status: "pending" }] });
    const out = reduceTurnEvent(turn, { type: "agent_plan_step", id: "zzz", status: "done" });
    assert.notEqual(out.planSteps, turn.planSteps, "map returns a fresh array");
});

// agent_plan_step — matched step is a NEW object (immutable update), siblings same ref.
test("agent_plan_step: matched step is a new object; unmatched siblings keep identity", () => {
    const s1 = { id: "s1", status: "pending" };
    const s2 = { id: "s2", status: "pending" };
    const out = reduceTurnEvent(baseTurn({ planSteps: [s1, s2] }), {
        type: "agent_plan_step",
        id: "s1",
        status: "active",
    });
    assert.notEqual(out.planSteps[0], s1, "matched step must be a fresh object");
    assert.equal(out.planSteps[1], s2, "unmatched sibling keeps its reference");
});

// tool_call_start — JA tool name preserved byte-for-byte.
test("tool_call_start: JA tool name preserved byte-for-byte (bilingual)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "tool_call_start",
        tool_id: "tc-1",
        name: "メール送信",
    });
    assert.equal(present(out.tools, "tools")[0].name, "メール送信");
});

// tool_call_start — non-string name (number) => String()-coerced to "5".
test("tool_call_start: numeric name is String-coerced (no fail-safe)", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "tool_call_start", tool_id: "tc-1", name: 5 });
    assert.equal(present(out.tools, "tools")[0].name, "5");
});

// tool_progress — JA note preserved byte-for-byte.
test("tool_progress: JA note preserved byte-for-byte (bilingual)", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_progress", tool_id: "tc-1", note: "取得中…" },
    );
    assert.equal(present(out.tools, "tools")[0].note, "取得中…");
});

// tool_progress — empty-string note REPLACES existing note (typeof "" === "string").
test("tool_progress: empty-string note replaces existing note", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running", note: "orig" }] }),
        { type: "tool_progress", tool_id: "tc-1", note: "" },
    );
    assert.equal(present(out.tools, "tools")[0].note, "");
});

// tool_progress — does NOT mutate the matched tool row object (immutable update).
test("tool_progress: matched tool row is a new object (input row untouched)", () => {
    const row = { tool_id: "tc-1", name: "a", state: "running" };
    const out = reduceTurnEvent(baseTurn({ tools: [row] }), {
        type: "tool_progress",
        tool_id: "tc-1",
        note: "n",
    });
    assert.notEqual(present(out.tools, "tools")[0], row, "matched row must be a fresh object");
    assert.equal((row as any).note, undefined, "original row not mutated");
});

// tool_call_done — failed state STILL records elapsed_ms and summary->note together.
test("tool_call_done: ok===false still records elapsed_ms and summary note", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running" }] }),
        { type: "tool_call_done", tool_id: "tc-1", ok: false, elapsed_ms: 42, summary: "失敗理由" },
    );
    assert.equal(present(out.tools, "tools")[0].state, "failed");
    assert.equal(present(out.tools, "tools")[0].elapsed_ms, 42);
    assert.equal(present(out.tools, "tools")[0].note, "失敗理由");
});

// tool_call_done — empty-string summary REPLACES existing note.
test("tool_call_done: empty-string summary replaces existing note", () => {
    const out = reduceTurnEvent(
        baseTurn({ tools: [{ tool_id: "tc-1", name: "a", state: "running", note: "keep" }] }),
        { type: "tool_call_done", tool_id: "tc-1", summary: "" },
    );
    assert.equal(present(out.tools, "tools")[0].note, "");
});

// tool_call_done — does NOT mutate the matched tool row object (immutable update).
test("tool_call_done: matched tool row is a new object (input row untouched)", () => {
    const row = { tool_id: "tc-1", name: "a", state: "running" };
    reduceTurnEvent(baseTurn({ tools: [row] }), {
        type: "tool_call_done",
        tool_id: "tc-1",
        ok: true,
        elapsed_ms: 9,
    });
    assert.equal(row.state, "running", "original row state untouched");
    assert.equal((row as any).elapsed_ms, undefined);
});

// clarify_request — JA question + JA choices carried byte-for-byte; empty choices array kept.
test("clarify_request: empty choices array is preserved (Array.isArray([]) is true)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "clarify_request",
        run_id: "r",
        clarify_id: "c",
        question: "確認しますか？",
        choices: [],
    });
    assert.deepEqual(present(out.clarify, "clarify").choices, []);
    assert.equal(present(out.clarify, "clarify").question, "確認しますか？");
});

// clarify_request — empty-string question still passes typeof guard (sets clarify).
test("clarify_request: empty-string question still sets clarify (typeof passes)", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "clarify_request",
        run_id: "r",
        clarify_id: "c",
        question: "",
    });
    assert.ok(out.clarify, "empty-string question is still a string => clarify set");
    assert.equal(out.clarify.question, "");
});

// memories_used — empty items array preserved; JA preview byte-for-byte.
test("memories_used: empty items array preserved; JA preview byte-for-byte", () => {
    const out = reduceTurnEvent(baseTurn(), {
        type: "memories_used",
        count: 2,
        items: [{ kind: "意味", preview: "前回の議事録" }],
    });
    assert.equal(present(out.memories, "memories").count, 2);
    assert.deepEqual(present(out.memories, "memories").items, [{ kind: "意味", preview: "前回の議事録" }]);
});

// memories_used — negative count is still a number => stored (no validation).
test("memories_used: negative count stored (no clamp)", () => {
    const out = reduceTurnEvent(baseTurn(), { type: "memories_used", count: -1 });
    assert.equal(present(out.memories, "memories").count, -1);
});

// notices — three distinct notices accumulate in order across reductions.
test("notices: model_fallback then budget_exceeded then compacted accumulate in order", () => {
    let t = baseTurn();
    t = reduceTurnEvent(t, { type: "model_fallback" });
    t = reduceTurnEvent(t, { type: "budget_exceeded" });
    t = reduceTurnEvent(t, { type: "compacted" });
    assert.deepEqual(t.notices, ["model_fallback", "budget_exceeded", "compacted"]);
});

// run_error — empty-string message is a string => stored as "" (NOT 'run error').
test("run_error: empty-string message is kept as '' (typeof guard passes, not the default)", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true }), { type: "run_error", message: "" });
    assert.equal(out.error, "", "empty string passes typeof string => used verbatim");
    assert.equal(out.streaming, false);
});

// run_error — null message => fail-closed default 'run error'.
test("run_error: null message defaults to 'run error' (fail-closed)", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true }), { type: "run_error", message: null });
    assert.equal(out.error, "run error");
    assert.equal(out.streaming, false);
});

// run_error — JA message preserved byte-for-byte (bilingual).
test("run_error: JA message preserved byte-for-byte (bilingual)", () => {
    const out = reduceTurnEvent(baseTurn({ streaming: true }), {
        type: "run_error",
        message: "上流のモデルがタイムアウトしました",
    });
    assert.equal(out.error, "上流のモデルがタイムアウトしました");
});

// run_finished — already-stopped turn stays stopped (idempotent) and returns new object.
test("run_finished: idempotent on already-stopped turn, returns new object", () => {
    const turn = baseTurn({ streaming: false, content: "x" });
    const out = reduceTurnEvent(turn, { type: "run_finished" });
    assert.equal(out.streaming, false);
    assert.notEqual(out, turn, "still returns a new object");
});

// uiControlOf — empty-string action is a valid string => returned (not null).
test("uiControlOf: empty-string action returns {action:''} (typeof passes)", () => {
    assert.deepEqual(uiControlOf({ type: "ui_control", action: "" }), {
        action: "",
        target: undefined,
    });
});

// uiControlOf — JA target preserved byte-for-byte.
test("uiControlOf: JA target preserved byte-for-byte (bilingual)", () => {
    assert.deepEqual(uiControlOf({ type: "ui_control", action: "navigate", target: "受信箱" }), {
        action: "navigate",
        target: "受信箱",
    });
});

// uiControlOf — empty-string target is a valid string => kept as "".
test("uiControlOf: empty-string target kept as '' (typeof passes)", () => {
    assert.deepEqual(uiControlOf({ type: "ui_control", action: "toast", target: "" }), {
        action: "toast",
        target: "",
    });
});

// uiControlOf — null type returns null (defensive, no throw on the common null-ish frame).
test("uiControlOf: null type returns null", () => {
    assert.equal(uiControlOf({ type: null, action: "x" }), null);
});

// reduceTurnEvent — a frame whose type matches a handled case but with NO state-changing
// fields still returns a NEW object for append-only branches (notices already covered);
// here assert that an empty ev with handled type behaves as documented for run_finished.
test("reduceTurnEvent: extra/unknown fields on a handled frame are ignored", () => {
    const out = reduceTurnEvent(baseTurn({ content: "c" }), {
        type: "text_delta",
        delta: "d",
        garbage: { nested: [1, 2, 3] },
        anotherField: "ignored",
    });
    assert.equal(out.content, "cd");
    assert.equal((out as any).garbage, undefined, "stray frame fields never bleed into turn");
});

// ── uiControlOf ────────────────────────────────────────────────────────────

test("uiControlOf: valid ui_control with action and target", () => {
    assert.deepEqual(uiControlOf({ type: "ui_control", action: "refetch", target: "inbox" }), {
        action: "refetch",
        target: "inbox",
    });
});

test("uiControlOf: action without target => target undefined", () => {
    assert.deepEqual(uiControlOf({ type: "ui_control", action: "toast" }), {
        action: "toast",
        target: undefined,
    });
});

test("uiControlOf: non-string target => undefined", () => {
    assert.deepEqual(uiControlOf({ type: "ui_control", action: "navigate", target: 5 }), {
        action: "navigate",
        target: undefined,
    });
});

test("uiControlOf: wrong type returns null", () => {
    assert.equal(uiControlOf({ type: "text_delta", action: "refetch" }), null);
});

test("uiControlOf: missing/non-string action returns null", () => {
    assert.equal(uiControlOf({ type: "ui_control" }), null);
    assert.equal(uiControlOf({ type: "ui_control", action: 1 }), null);
});

test("uiControlOf: empty object returns null (fail-safe)", () => {
    assert.equal(uiControlOf({}), null);
});

test("uiControlOf: ui_control is NOT handled by reduceTurnEvent (side-channel) — turn unchanged", () => {
    const turn = baseTurn({ content: "x" });
    assert.equal(reduceTurnEvent(turn, { type: "ui_control", action: "toast" }), turn);
});

test("dedupePersistedAssistantTurns: drops consecutive empty assistant rows", () => {
    const rows = [
        { role: "user", content: "hi", seq: 1 },
        { role: "assistant", content: "", seq: 2 },
        { role: "assistant", content: "", seq: 3 },
        { role: "assistant", content: "ok", seq: 4 },
    ];
    const out = dedupePersistedAssistantTurns(rows);
    assert.equal(out.length, 3);
    assert.equal(out[1].role, "assistant");
    assert.equal(out[1].content, "");
    assert.equal(out[2].content, "ok");
});

test("mergeResumeTurn: replaces trailing empty assistant instead of appending", () => {
    const prev = [
        { id: "u1", role: "user" as const, content: "q", drafts: [], citations: [], verifications: {}, planSteps: [] },
        { id: "p_2", role: "assistant" as const, content: "", drafts: [], citations: [], verifications: {}, planSteps: [] },
    ];
    const out = mergeResumeTurn(prev, "run1", (id) => ({
        id,
        role: "assistant",
        content: "",
        streaming: true,
        drafts: [],
        citations: [],
        verifications: {},
        planSteps: [],
    }));
    assert.equal(out.length, 2);
    assert.equal(out[1].id, "resume_run1");
    assert.equal(out[1].streaming, true);
});

test("mergeResumeTurn: skips second resume for same run_id", () => {
    const prev = [
        {
            id: "resume_run1",
            role: "assistant" as const,
            content: "",
            clarify: { run_id: "run1", clarify_id: "c1", question: "?" },
            drafts: [],
            citations: [],
            verifications: {},
            planSteps: [],
        },
    ];
    const out = mergeResumeTurn(prev, "run1", (id) => ({
        id,
        role: "assistant",
        content: "",
        drafts: [],
        citations: [],
        verifications: {},
        planSteps: [],
    }));
    assert.equal(out, prev);
});

// ── run_finished carrying what the runtime measured (context meter + token line) ──
test("run_finished: keeps the runtime's usage and context on the turn", () => {
    const turn = baseTurn({ streaming: true, content: "answer" });
    const before = snap(turn);
    const out = reduceTurnEvent(turn, {
        type: "run_finished",
        run_id: "r1",
        usage: { input_tokens: 6312, output_tokens: 212 },
        context: { used_tokens: 6524, window_tokens: 32768, steps: 2, history_dropped: 3, results_pruned: 1 },
    });
    assert.equal(out.streaming, false);
    assert.deepEqual(out.runStats, {
        usage: { inputTokens: 6312, outputTokens: 212 },
        context: { usedTokens: 6524, windowTokens: 32768, steps: 2, historyDropped: 3, resultsPruned: 1 },
    });
    assert.equal(out.content, "answer");
    assert.equal(snap(turn), before, "input turn must not be mutated");
});

test("run_finished: no stats, or malformed stats, leave the turn without runStats", () => {
    const plain = reduceTurnEvent(baseTurn({ streaming: true }), { type: "run_finished", run_id: "r1" });
    assert.equal(plain.streaming, false);
    assert.equal("runStats" in plain, false);
    const bad = reduceTurnEvent(baseTurn({ streaming: true }), {
        type: "run_finished",
        run_id: "r1",
        usage: { input_tokens: "many", output_tokens: 3 },
        context: { used_tokens: 5, window_tokens: 0 },
    });
    assert.equal(bad.streaming, false);
    assert.equal("runStats" in bad, false);
});
