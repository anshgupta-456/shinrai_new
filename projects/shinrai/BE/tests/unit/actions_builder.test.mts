/**
 * actions_builder.test.mts — evidence validation + the no-fabrication contract (A3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The builder is the ONLY path that constructs an Action, so the product's
 * hardest promises are enforceable right here:
 *   - no evidence → no Action (unprovable suggestions are never surfaced);
 *   - no stated date → `deadline: null` (nothing is ever invented);
 *   - every Action explains itself (`reasoning` is never empty);
 *   - nothing this layer creates is anything other than `suggested`.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { buildAction, buildActions } from "../../src/lib/actions/builder.ts";
import { CONFIDENCE, type ActionCandidate, type ExtractContext } from "../../src/lib/actions/types.ts";

const NOW = "2026-08-06T09:00:00.000Z"; // Thursday
const CTX: ExtractContext = { tenant: "t1", product: "corporate", nowIso: NOW };

function candidate(over: Partial<ActionCandidate> = {}): ActionCandidate {
    return {
        connector: "gmail",
        source: "Gmail",
        source_reference: { kind: "email_thread", id: "th-1" },
        title: "Q3 budget",
        text: "Can you approve the Q3 budget?",
        owner: "me@corp.com",
        evidence: [{ kind: "message", ref: "msg-1" }],
        ...over,
    };
}

/* ── the evidence contract ──────────────────────────────────────────────── */

test("a candidate with NO evidence produces NO Action", () => {
    assert.equal(buildAction(candidate({ evidence: [] }), CTX), null);
});

test("every built Action carries at least one evidence entry", () => {
    const a = buildAction(candidate(), CTX);
    assert.ok(a);
    assert.ok(a!.evidence.length >= 1);
    assert.equal(a!.evidence[0]?.ref, "msg-1");
});

test("the matched sentence is attached as the verbatim proof quote", () => {
    const a = buildAction(candidate({ text: "Hello. Can you approve the Q3 budget? Thanks." }), CTX);
    assert.match(a!.evidence[0]!.quote ?? "", /approve the Q3 budget/);
});

test("a stated deadline adds its own evidence entry with the quoting phrase", () => {
    const a = buildAction(
        candidate({ text: "Please review the deck before Friday." }),
        CTX,
    );
    const dl = a!.evidence.find((e) => e.kind === "deadline_phrase");
    assert.ok(dl, "expected a deadline_phrase evidence entry");
    assert.match(dl!.quote ?? "", /before Friday/);
});

/* ── never invent ───────────────────────────────────────────────────────── */

test("no stated date → deadline stays null", () => {
    const a = buildAction(candidate({ text: "Can you approve the Q3 budget?" }), CTX);
    assert.equal(a!.deadline, null);
});

test("a stated date is copied, not guessed", () => {
    const a = buildAction(candidate({ text: "Please approve by 2026-09-01." }), CTX);
    assert.equal(a!.deadline?.slice(0, 10), "2026-09-01");
});

test("text that asks for nothing produces NO Action", () => {
    assert.equal(buildAction(candidate({ text: "Thanks, received." }), CTX), null);
});

/* ── structural candidates skip text analysis entirely ──────────────────── */

test("a structural candidate needs no prose and scores highest confidence", () => {
    const a = buildAction(
        candidate({
            connector: "github",
            source: "GitHub",
            source_reference: { kind: "pull_request", id: "pr-9" },
            title: "Fix retry backoff",
            text: "", // GitHub asserts the work; there is nothing to parse
            evidence: [{ kind: "pull_request", ref: "pr-9", quote: "acme/web: Fix retry backoff" }],
            structural: {
                action_type: "review",
                reasoning: "GitHub reports a review was requested from you",
            },
        }),
        CTX,
    );
    assert.equal(a!.action_type, "review");
    assert.equal(a!.confidence, CONFIDENCE.structural);
    assert.equal(a!.deadline, null);
});

test("a connector-supplied deadline beats a phrase parsed from text", () => {
    // The event start is a real field from the source; a parsed phrase is not.
    const a = buildAction(
        candidate({
            connector: "google_calendar",
            source_reference: { kind: "calendar_event", id: "ev-1" },
            text: "Please read the pre-read before Friday.",
            evidence: [{ kind: "event", ref: "ev-1" }],
            structural: {
                action_type: "attend",
                reasoning: "on your calendar",
                deadline: "2026-08-06T14:00:00.000Z",
            },
        }),
        CTX,
    );
    assert.equal(a!.deadline, "2026-08-06T14:00:00.000Z");
});

/* ── universal invariants ───────────────────────────────────────────────── */

test("this layer can only ever create `suggested` work", () => {
    for (const c of [candidate(), candidate({ text: "Please review this." })]) {
        const a = buildAction(c, CTX);
        assert.equal(a!.status, "suggested");
        assert.equal(a!.accepted_by, null);
        assert.equal(a!.completed_at, null);
    }
});

test("every Action explains itself — reasoning is never empty", () => {
    const a = buildAction(candidate(), CTX);
    assert.ok(a!.reasoning.trim().length > 0);
    assert.match(a!.reasoning, /approval or sign-off/);
});

test("deterministic Actions are marked as such", () => {
    assert.equal(buildAction(candidate(), CTX)!.suggested_by, "deterministic");
});

test("the id is stable across rebuilds — re-extraction merges, never duplicates", () => {
    const a = buildAction(candidate(), CTX);
    const b = buildAction(candidate(), { ...CTX, nowIso: "2026-08-07T09:00:00.000Z" });
    assert.equal(a!.id, b!.id);
    assert.match(a!.id, /^gmail:email_thread:th-1:approve$/);
});

test("titles are carried VERBATIM — user content is never rewritten", () => {
    const a = buildAction(candidate({ title: "【至急】Q3予算のご承認" }), CTX);
    assert.equal(a!.title, "【至急】Q3予算のご承認");
});

test("buildActions drops the candidates that imply no work", () => {
    const out = buildActions(
        [
            candidate({ text: "Can you approve this?" }),
            candidate({ text: "Thanks!", source_reference: { kind: "email_thread", id: "th-2" } }),
            candidate({ evidence: [], source_reference: { kind: "email_thread", id: "th-3" } }),
        ],
        CTX,
    );
    assert.equal(out.length, 1);
});

test("an oversized quote is capped rather than allowed to bloat the payload", () => {
    const long = `Please approve this. ${"x".repeat(5000)}`;
    const a = buildAction(candidate({ text: long }), CTX);
    for (const e of a!.evidence) {
        assert.ok((e.quote ?? "").length <= 301, `quote too long: ${(e.quote ?? "").length}`);
    }
});
