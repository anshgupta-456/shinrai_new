/**
 * citationLadder.test.mts — unit tests for src/lib/citationLadder.ts
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * P4·9 TRUST chain: the deterministic, zero-LLM citation verifier. A `[n]` marker
 * is "supported" iff it maps to a known agent_sources AnswerCitation; "unsupported"
 * when cited-but-unknown; uncited sources emit NOTHING (no noise). This is a TRUST
 * surface — a false "supported" would let an ungrounded claim through, so every
 * branch, boundary, and fail-closed path is exercised.
 *
 * Pure / hermetic / deterministic: the module touches no I/O (network/db/fs/subprocess/
 * Date/random), so no mocking is required — we drive it with synthetic answers + citation
 * sets and assert exact outputs. No real external calls, no time/order flakiness.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import {
    extractCitationRefs,
    verifyCitations,
} from "../../src/lib/citationLadder.ts";
import type { AnswerCitation } from "../../../events/protocol.ts";

// ───────────────────────────── helpers / fixtures ───────────────────────────

/** Build a complete, schema-valid AnswerCitation with a given ref (defaults fill the rest). */
function mkCitation(ref: number, over: Partial<AnswerCitation> = {}): AnswerCitation {
    return {
        ref,
        document_id: `doc-${ref}`,
        title: `Title ${ref}`,
        chunk_id: `chunk-${ref}`,
        chunk_index: ref - 1,
        page_start: ref,
        page_end: ref,
        char_start: 0,
        char_end: 10,
        evidence_type: "chunk",
        quote: `Quoted excerpt ${ref}`,
        ...over,
    };
}

// ═══════════════════════════ extractCitationRefs ════════════════════════════

test("extractCitationRefs: single ref", () => {
    assert.deepEqual(extractCitationRefs("As shown [1]."), [1]);
});

test("extractCitationRefs: multiple distinct refs, sorted ascending", () => {
    assert.deepEqual(
        extractCitationRefs("first [3] then [1] and [2]"),
        [1, 2, 3],
    );
});

test("extractCitationRefs: dedupes repeated refs", () => {
    assert.deepEqual(
        extractCitationRefs("[2] again [2] and once more [2], plus [1]"),
        [1, 2],
    );
});

test("extractCitationRefs: empty string yields no refs", () => {
    assert.deepEqual(extractCitationRefs(""), []);
});

test("extractCitationRefs: no markers yields no refs", () => {
    assert.deepEqual(extractCitationRefs("a plain answer with no citations"), []);
});

test("extractCitationRefs: ignores zero ([0] is not 1-based)", () => {
    // n > 0 filter: 0 is dropped.
    assert.deepEqual(extractCitationRefs("see [0] reference"), []);
});

test("extractCitationRefs: drops [0] but keeps positive refs in same answer", () => {
    assert.deepEqual(extractCitationRefs("[0] and [1] and [0] and [5]"), [1, 5]);
});

test("extractCitationRefs: multi-digit refs parse fully", () => {
    assert.deepEqual(extractCitationRefs("ref [10] and [100] and [9]"), [9, 10, 100]);
});

test("extractCitationRefs: leading-zero ref normalizes numerically (007 -> 7)", () => {
    // Number("007") === 7; regex \d+ matches "007".
    assert.deepEqual(extractCitationRefs("see [007]."), [7]);
});

test("extractCitationRefs: ignores non-numeric bracket content", () => {
    assert.deepEqual(extractCitationRefs("[abc] and [x1] and [] and [ 1 ]"), []);
});

test("extractCitationRefs: negative-looking marker — minus sign is outside \\d+, so [1] still matches", () => {
    // REF_RE = /\[(\d+)\]/g does NOT match "[-1]" (the '-' breaks the bracket-digit pattern).
    assert.deepEqual(extractCitationRefs("value [-1] here"), []);
});

test("extractCitationRefs: ignores decimals (only the bracketed-integer form matches)", () => {
    // "[1.5]" — the '.' is not a digit, so \[(\d+)\] does not match the whole token.
    assert.deepEqual(extractCitationRefs("rate [1.5] applies"), []);
});

test("extractCitationRefs: adjacent markers without separators", () => {
    assert.deepEqual(extractCitationRefs("[1][2][3]"), [1, 2, 3]);
});

test("extractCitationRefs: refs embedded in bilingual JA text", () => {
    // JA: 同意が必要です [1]。保持制限 [2]。 — markers must extract regardless of surrounding script.
    assert.deepEqual(
        extractCitationRefs("同意が必要です [1]。保持制限があります [2]。"),
        [1, 2],
    );
});

test("extractCitationRefs: full-width digit markers are NOT matched (ASCII \\d+ only)", () => {
    // Full-width "１" (U+FF11) is not matched by \d in JS regex without the 'u'+\p classes;
    // REF_RE uses ASCII \d, so a full-width-digit marker yields nothing. Documents behavior.
    assert.deepEqual(extractCitationRefs("参照 [１] です"), []);
});

test("extractCitationRefs: very large ref preserved (no overflow clamp below MAX_SAFE_INTEGER)", () => {
    assert.deepEqual(extractCitationRefs("[999999]"), [999999]);
});

test("extractCitationRefs: stateful global regex does not leak lastIndex across calls", () => {
    // matchAll resets per call; two sequential calls must both find their refs.
    assert.deepEqual(extractCitationRefs("[1]"), [1]);
    assert.deepEqual(extractCitationRefs("[2]"), [2]);
    assert.deepEqual(extractCitationRefs("[1]"), [1]);
});

// ════════════════════════════ verifyCitations ═══════════════════════════════

test("verifyCitations: empty citations -> empty (no sources, no verdicts)", () => {
    assert.deepEqual(verifyCitations("claim [1] and [2]", []), []);
});

test("verifyCitations: answer with no refs but citations present -> empty (uncited = no noise)", () => {
    const out = verifyCitations("a grounded answer with no markers", [mkCitation(1)]);
    assert.deepEqual(out, []);
});

test("verifyCitations: single supported ref", () => {
    const out = verifyCitations("see [1]", [mkCitation(1)]);
    assert.deepEqual(out, [
        { type: "citation_verification", ref: 1, status: "supported", trust_score: 1 },
    ]);
});

test("verifyCitations: single unsupported ref (cited but unknown)", () => {
    const out = verifyCitations("see [9]", [mkCitation(1)]);
    assert.deepEqual(out, [
        { type: "citation_verification", ref: 9, status: "unsupported", trust_score: 0 },
    ]);
});

test("verifyCitations: mixed supported + unsupported, sorted by ref", () => {
    const out = verifyCitations(
        "consent [1] retention [2] mystery [9]",
        [mkCitation(1), mkCitation(2)],
    );
    assert.deepEqual(out, [
        { type: "citation_verification", ref: 1, status: "supported", trust_score: 1 },
        { type: "citation_verification", ref: 2, status: "supported", trust_score: 1 },
        { type: "citation_verification", ref: 9, status: "unsupported", trust_score: 0 },
    ]);
});

test("verifyCitations: only emits verdicts for refs that APPEAR in the answer (extra citations ignored)", () => {
    // Citations for 1,2,3 exist but only [2] is cited -> one verdict.
    const out = verifyCitations("only [2] cited", [
        mkCitation(1),
        mkCitation(2),
        mkCitation(3),
    ]);
    assert.equal(out.length, 1);
    assert.equal(out[0].ref, 2);
    assert.equal(out[0].status, "supported");
});

test("verifyCitations: TRUST — repeated ref produces exactly ONE verdict (extractCitationRefs dedupes)", () => {
    const out = verifyCitations("[1] and again [1] and [1]", [mkCitation(1)]);
    assert.equal(out.length, 1);
    assert.equal(out[0].ref, 1);
    assert.equal(out[0].status, "supported");
});

test("verifyCitations: TRUST — ungrounded claim cannot be marked supported (fail-closed default to unsupported)", () => {
    // ref 5 has no backing citation -> MUST be unsupported with trust_score 0,
    // never a false 'supported'. This is the integrity guarantee of the TRUST chain.
    const out = verifyCitations("bold claim [5]", [mkCitation(1), mkCitation(2)]);
    assert.equal(out.length, 1);
    assert.equal(out[0].status, "unsupported");
    assert.equal(out[0].trust_score, 0);
});

test("verifyCitations: every emitted event has the exact 4-key shape and type discriminant", () => {
    const out = verifyCitations("a [1] b [9]", [mkCitation(1)]);
    for (const ev of out) {
        assert.equal(ev.type, "citation_verification");
        assert.deepEqual(Object.keys(ev).sort(), ["ref", "status", "trust_score", "type"]);
        assert.ok(ev.status === "supported" || ev.status === "unsupported");
        assert.ok(ev.trust_score === 0 || ev.trust_score === 1);
    }
});

test("verifyCitations: trust_score is binary 0/1 consistent with status", () => {
    const out = verifyCitations("[1] [7]", [mkCitation(1)]);
    const supported = out.find((e) => e.ref === 1)!;
    const unsupported = out.find((e) => e.ref === 7)!;
    assert.equal(supported.status, "supported");
    assert.equal(supported.trust_score, 1);
    assert.equal(unsupported.status, "unsupported");
    assert.equal(unsupported.trust_score, 0);
});

test("verifyCitations: byRef built from citation.ref, not array index (out-of-order citations resolve correctly)", () => {
    // Citations provided out of ref order; resolution must key off .ref.
    const cites = [mkCitation(3), mkCitation(1), mkCitation(2)];
    const out = verifyCitations("uses [1] and [3]", cites);
    assert.deepEqual(out.map((e) => [e.ref, e.status]), [
        [1, "supported"],
        [3, "supported"],
    ]);
});

test("verifyCitations: duplicate citation refs — last-write-wins map still resolves supported", () => {
    // Two citations claim ref 1 (degenerate upstream); Map keeps the later one, still supported.
    const out = verifyCitations("[1]", [
        mkCitation(1, { title: "first" }),
        mkCitation(1, { title: "second" }),
    ]);
    assert.equal(out.length, 1);
    assert.equal(out[0].status, "supported");
});

test("verifyCitations: a citation with no positional anchor still resolves supported", () => {
    // This test used to pass `bbox: null`, from a shape `AnswerCitation` no longer has —
    // the wire carries page span + quote, and the FE derives the overlay rectangle from
    // those. The property being asserted is unchanged and still worth holding: resolution
    // must never be gated on how precisely the evidence can be located on a page.
    const out = verifyCitations("see [1]", [mkCitation(1, { page_start: 0, page_end: 0 })]);
    assert.equal(out[0].status, "supported");
});

test("verifyCitations: table-evidence citation resolves supported", () => {
    const out = verifyCitations("table [2]", [
        mkCitation(2, { evidence_type: "table", table_index: 0 }),
    ]);
    assert.equal(out[0].status, "supported");
});

test("verifyCitations: zero-marker [0] is never emitted even if a ref-0 citation somehow exists", () => {
    // extractCitationRefs filters n>0, so [0] never produces a verdict regardless of citations.
    const out = verifyCitations("noise [0] real [1]", [mkCitation(0), mkCitation(1)]);
    assert.deepEqual(out.map((e) => e.ref), [1]);
});

test("verifyCitations: empty answer + non-empty citations -> empty", () => {
    assert.deepEqual(verifyCitations("", [mkCitation(1)]), []);
});

test("verifyCitations: bilingual JA answer resolves supported/unsupported correctly", () => {
    const out = verifyCitations(
        "同意が必要です [1]。保持制限があります [2]。不明な参照 [8]。",
        [mkCitation(1), mkCitation(2)],
    );
    assert.deepEqual(out.map((e) => [e.ref, e.status]), [
        [1, "supported"],
        [2, "supported"],
        [8, "unsupported"],
    ]);
});

test("verifyCitations: large dense answer — all refs verdicted, sorted, deduped", () => {
    const cites = [1, 2, 3, 4, 5].map((n) => mkCitation(n));
    // Cite 1..5 plus an unknown 99, with duplicates and out-of-order placement.
    const answer =
        "[5] foo [1] bar [3] baz [2] qux [4] dup [1] unknown [99] dup [5]";
    const out = verifyCitations(answer, cites);
    assert.deepEqual(
        out.map((e) => [e.ref, e.status, e.trust_score]),
        [
            [1, "supported", 1],
            [2, "supported", 1],
            [3, "supported", 1],
            [4, "supported", 1],
            [5, "supported", 1],
            [99, "unsupported", 0],
        ],
    );
});

test("verifyCitations: output order strictly follows extractCitationRefs ascending order, not answer order", () => {
    const out = verifyCitations("[3] then [1] then [2]", [
        mkCitation(1),
        mkCitation(2),
        mkCitation(3),
    ]);
    assert.deepEqual(out.map((e) => e.ref), [1, 2, 3]);
});

test("verifyCitations: pre-resolved citation.verification field is IGNORED by the v1 verifier", () => {
    // The deterministic verifier maps purely on presence; an upstream `verification`
    // hint does NOT override (ref present => supported; absent => unsupported).
    const out = verifyCitations("[1] [4]", [
        mkCitation(1, { verification: "partial" }),
    ]);
    assert.equal(out.find((e) => e.ref === 1)?.status, "supported");
    assert.equal(out.find((e) => e.ref === 4)?.status, "unsupported");
});

test("verifyCitations: does not mutate the input citations array or answer", () => {
    const cites = [mkCitation(1), mkCitation(2)];
    const snapshot = JSON.parse(JSON.stringify(cites));
    const answer = "[1] and [2] and [9]";
    verifyCitations(answer, cites);
    assert.deepEqual(cites, snapshot);
    assert.equal(answer, "[1] and [2] and [9]");
});

test("verifyCitations: pure/deterministic — identical inputs yield identical outputs across runs", () => {
    const cites = [mkCitation(1), mkCitation(3)];
    const answer = "claim [1] mystery [2] fact [3]";
    const a = verifyCitations(answer, cites);
    const b = verifyCitations(answer, cites);
    assert.deepEqual(a, b);
});

// ═══════════════════════ ADVERSARIAL GAP-FILL (coverage critic) ══════════════
// Added by the adversarial coverage critic: untested branches, missing edge/error
// cases, and missing TRUST invariants. No existing assertions weakened or removed.

// ───────── extractCitationRefs: regex boundary / parsing edge cases ──────────

test("extractCitationRefs: asymmetric inner whitespace [1 ] / [ 1] is NOT matched (\\d+ is tight)", () => {
    // REF_RE = /\[(\d+)\]/g — a space adjacent to the digit breaks the bracket-digit match.
    assert.deepEqual(extractCitationRefs("a [1 ] b [ 1] c"), []);
});

test("extractCitationRefs: markers separated by newlines and tabs still extract", () => {
    assert.deepEqual(extractCitationRefs("line one [3]\nline two\t[1]\r\n[2]"), [1, 2, 3]);
});

test("extractCitationRefs: nested brackets [[1]] — inner [1] still matched", () => {
    // The inner "[1]" is a valid match; the extra outer brackets are just literal chars.
    assert.deepEqual(extractCitationRefs("[[1]]"), [1]);
});

test("extractCitationRefs: trailing extra bracket [1]] and leading [[2] both extract their digit", () => {
    assert.deepEqual(extractCitationRefs("[1]] and [[2]"), [1, 2]);
});

test("extractCitationRefs: scientific/hex/sign notations inside brackets are NOT matched", () => {
    // 'e', 'x', '+' are non-digit → \[(\d+)\] does not match these whole tokens.
    assert.deepEqual(extractCitationRefs("[1e3] [0x1] [+1] [1,000]"), []);
});

test("extractCitationRefs: marker glued to surrounding word characters still matches", () => {
    // The regex is not word-boundary anchored; "ref[2]end" contains a literal "[2]".
    assert.deepEqual(extractCitationRefs("ref[2]end foo[10]bar"), [2, 10]);
});

test("extractCitationRefs: digit run interrupted by space yields two separate refs in two brackets, not one", () => {
    assert.deepEqual(extractCitationRefs("[1] [2]"), [1, 2]);
});

test("extractCitationRefs: very large numeric ref beyond MAX_SAFE_INTEGER stays an integer verdict-key", () => {
    // Number("99999999999999999999") is a finite float; Number.isInteger is still true,
    // so it passes the n>0 & isInteger gate. Documents the (degenerate-but-defined) behavior.
    const out = extractCitationRefs("[99999999999999999999]");
    assert.equal(out.length, 1);
    assert.ok(Number.isInteger(out[0]) && out[0] > 0);
});

test("extractCitationRefs: returns a fresh array each call (no shared mutable state)", () => {
    const a = extractCitationRefs("[1]");
    const b = extractCitationRefs("[1]");
    assert.notStrictEqual(a, b);
    a.push(999);
    assert.deepEqual(extractCitationRefs("[1]"), [1]); // global state untouched
});

test("extractCitationRefs: many duplicates collapse to a single sorted unique set", () => {
    assert.deepEqual(
        extractCitationRefs("[2][2][1][3][1][2][3][1]"),
        [1, 2, 3],
    );
});

// ───────── verifyCitations: TRUST invariants + structural guarantees ─────────

test("verifyCitations: TRUST — 'partial' is not echoed from citation.verification (existence check stays binary)", () => {
    // Without numbersByRef the verifier stays binary: known marker → supported,
    // unknown → unsupported. An upstream verification:"partial" must NOT leak.
    const out = verifyCitations("[1] [2] [9]", [
        mkCitation(1, { verification: "partial" }),
        mkCitation(2, { verification: "partial" }),
    ]);
    for (const ev of out) {
        assert.notEqual(ev.status, "partial");
        assert.ok(ev.status === "supported" || ev.status === "unsupported");
    }
});

test("verifyCitations: TRUST — every event carries a defined trust_score (never undefined despite optional type)", () => {
    // CitationVerificationEvent.trust_score is optional in the type, but the verifier
    // MUST always populate it so the FE trust gauge is never ambiguous.
    const out = verifyCitations("[1] [9]", [mkCitation(1)]);
    for (const ev of out) {
        assert.notEqual(ev.trust_score, undefined);
        assert.equal(typeof ev.trust_score, "number");
    }
});

test("verifyCitations: multiple unsupported refs are all emitted and ascending", () => {
    const out = verifyCitations("[7] [3] [5]", [mkCitation(1)]);
    assert.deepEqual(out.map((e) => [e.ref, e.status, e.trust_score]), [
        [3, "unsupported", 0],
        [5, "unsupported", 0],
        [7, "unsupported", 0],
    ]);
});

test("verifyCitations: ALL refs unsupported when citation set is non-empty but disjoint", () => {
    // Citations exist (so we do NOT early-return []), but none match the cited refs.
    const out = verifyCitations("[10] [11]", [mkCitation(1), mkCitation(2)]);
    assert.deepEqual(out.map((e) => e.status), ["unsupported", "unsupported"]);
    assert.ok(out.every((e) => e.trust_score === 0));
});

test("verifyCitations: returns a fresh array, not aliased to any input", () => {
    const cites = [mkCitation(1)];
    const out = verifyCitations("[1]", cites);
    assert.notStrictEqual(out as unknown, cites as unknown);
    assert.ok(Array.isArray(out));
});

test("verifyCitations: whitespace-only answer with citations -> empty (no markers)", () => {
    assert.deepEqual(verifyCitations("   \n\t  ", [mkCitation(1)]), []);
});

test("verifyCitations: a citation with ref 0 cannot rescue a [0] marker (n>0 gate, fail-closed)", () => {
    // Even a perfectly-formed ref-0 citation must not produce a verdict — [0] is never extracted.
    const out = verifyCitations("[0]", [mkCitation(0)]);
    assert.deepEqual(out, []);
});

test("verifyCitations: leading-zero marker [001] resolves against the numeric citation ref 1", () => {
    // Number("001") === 1 → must map to mkCitation(1) and be supported.
    const out = verifyCitations("see [001]", [mkCitation(1)]);
    assert.deepEqual(out, [
        { type: "citation_verification", ref: 1, status: "supported", trust_score: 1 },
    ]);
});

test("verifyCitations: empty citations short-circuits BEFORE extracting refs (no verdicts even with valid markers)", () => {
    // The citations.length===0 guard returns [] regardless of how many markers the answer has.
    assert.deepEqual(verifyCitations("[1][2][3][4][5]", []), []);
});

test("verifyCitations: TRUST — never emits 'supported' for a ref absent from citations even amid supported ones", () => {
    // Interleave known/unknown; assert NO unknown ref is ever labelled supported.
    const out = verifyCitations("[1] [42] [2] [99] [3]", [
        mkCitation(1),
        mkCitation(2),
        mkCitation(3),
    ]);
    const known = new Set([1, 2, 3]);
    for (const ev of out) {
        if (!known.has(ev.ref)) {
            assert.equal(ev.status, "unsupported");
            assert.equal(ev.trust_score, 0);
        }
    }
    // And the supported ones are exactly the known set.
    assert.deepEqual(
        out.filter((e) => e.status === "supported").map((e) => e.ref),
        [1, 2, 3],
    );
});

test("verifyCitations: file-only citation (evidence_type=chunk, no page) still resolves supported", () => {
    // Graceful degradation: page → file-only. Never gate resolution on the page anchor.
    const out = verifyCitations("[1]", [
        mkCitation(1, { page_start: 0, page_end: 0 }),
    ]);
    assert.equal(out[0].status, "supported");
});

// ───────── Stage 7.3: numeric claim vs cited chunk meta.numbers ─────────────
test("verifyCitations: numeric claim matching cited meta.numbers stays supported", () => {
    const out = verifyCitations("Cash from operations was 340.1 [1].", [mkCitation(1)], {
        numbersByRef: { 1: ["340.1"] },
    });
    assert.deepEqual(out, [
        { type: "citation_verification", ref: 1, status: "supported", trust_score: 1 },
    ]);
});

test("verifyCitations: 1.8x cited against a 1.4 chunk is partial", () => {
    const out = verifyCitations("The ratio is 1.8x [1].", [mkCitation(1)], {
        numbersByRef: { 1: ["1.4"] },
    });
    assert.equal(out[0].status, "partial");
    assert.equal(out[0].trust_score, 0.5);
});

test("verifyCitations: nearby citations do not steal each other's numbers", () => {
    const out = verifyCitations("The ratio is 1.8x [1], not 1.4x [2].", [mkCitation(1), mkCitation(2)], {
        numbersByRef: { 1: ["1.8"], 2: ["1.4"] },
    });
    assert.equal(out[0].status, "supported");
    assert.equal(out[1].status, "supported");
});

test("verifyCitations: missing meta.numbers is fail-soft supported", () => {
    const out = verifyCitations("Cash was 340.1 [1].", [mkCitation(1)], {
        numbersByRef: { 1: [] },
    });
    assert.equal(out[0].status, "supported");
});

test("verifyCitations: qualitative claim with a numbered chunk stays supported", () => {
    const out = verifyCitations("Operations improved [1].", [mkCitation(1)], {
        numbersByRef: { 1: ["340.1"] },
    });
    assert.equal(out[0].status, "supported");
});

// ═════════════════════ grouped markers: "[1, 2]" ════════════════════════════
// The model groups refs in one bracket as readily as it repeats brackets. A
// single-ref pattern saw NEITHER the marker nor the refs inside it, so a
// grouped citation reached the user looking cited while the verifier had
// checked nothing. Live example (corporate assistant, 2026-08-22):
//   "...into structured CAD artifacts [1, 2]."

test("extractCitationRefs: a grouped marker yields every ref it carries", () => {
    assert.deepEqual(extractCitationRefs("hybrid drawing-to-CAD pipeline [1, 2]."), [1, 2]);
});

test("extractCitationRefs: grouped marker without spaces", () => {
    assert.deepEqual(extractCitationRefs("uses the tables lane [3,4]."), [3, 4]);
});

test("extractCitationRefs: three or more refs in one marker", () => {
    assert.deepEqual(extractCitationRefs("five components [1, 2, 10]."), [1, 2, 10]);
});

test("extractCitationRefs: grouped and repeated markers dedupe together", () => {
    assert.deepEqual(extractCitationRefs("a [1, 2] b [2][3] c [1]"), [1, 2, 3]);
});

test("extractCitationRefs: a group containing an invalid ref is not a citation", () => {
    // A group is all-or-nothing: one bad element means the bracket is prose.
    assert.deepEqual(extractCitationRefs("bad [0, 2] ref"), []);
});

test("extractCitationRefs: a formatted number in brackets is not a citation group", () => {
    // THE collision this rule exists for: "[1,000]" is a thousands-separated
    // number, not refs 1 and 0. A lone [100] is still ref 100.
    assert.deepEqual(extractCitationRefs("cost [1,000] and [12,500]"), []);
    assert.deepEqual(extractCitationRefs("see [100]"), [100]);
});

test("extractCitationRefs: prose commas in brackets are not citations", () => {
    assert.deepEqual(extractCitationRefs("see [note, 2] and [a,b]"), []);
});

test("verifyCitations: every ref in a grouped marker is verified", () => {
    const out = verifyCitations("hybrid drawing-to-CAD pipeline [1, 2].", [
        mkCitation(1),
        mkCitation(2),
    ]);
    const byRef = Object.fromEntries(out.map((v) => [v.ref, v.status]));
    assert.deepEqual(byRef, { 1: "supported", 2: "supported" });
});

test("verifyCitations: an unknown ref inside a group is still caught", () => {
    const out = verifyCitations("claim [1, 9].", [mkCitation(1)]);
    const byRef = Object.fromEntries(out.map((v) => [v.ref, v.status]));
    assert.equal(byRef[1], "supported");
    assert.equal(byRef[9], "unsupported");
});

test("verifyCitations: a number claimed next to a group is checked against BOTH sources", () => {
    // "12%" sits in the window of ref 1 AND ref 2 — the group claims it of both.
    const supported = verifyCitations("revenue rose 12% [1, 2].", [mkCitation(1), mkCitation(2)], {
        numbersByRef: { 1: ["12"], 2: ["12"] },
    });
    assert.deepEqual(
        Object.fromEntries(supported.map((v) => [v.ref, v.status])),
        { 1: "supported", 2: "supported" },
    );
    const partial = verifyCitations("revenue rose 12% [1, 2].", [mkCitation(1), mkCitation(2)], {
        numbersByRef: { 1: ["12"], 2: ["99"] },
    });
    assert.deepEqual(
        Object.fromEntries(partial.map((v) => [v.ref, v.status])),
        { 1: "supported", 2: "partial" },
    );
});
