// Hermetic unit tests for src/lib/citations/citedRefs.ts — which sources an answer actually cites.
//
// Live, 2026-10-10: a question about one meeting showed seven "Sources" — the meeting and six unrelated documents
// (a research paper, a project report, a prompts file) — because the row listed everything retrieved, not what the
// answer cited.
//
// Run:
//   cd projects/shinrai/frontend
//   node --experimental-strip-types --test tests/unit/citedRefs.test.mts

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { citationsCitedIn, citedRefs, refsInMarker }: typeof import("../../src/lib/citations/citedRefs.ts") = await import(
    "../../src/lib/citations/citedRefs.ts"
);

const cite = (ref: number, title = `doc${ref}`) => ({ ref, title });

test("only the sources the answer cites are shown, in their own order", () => {
    const all = [1, 2, 3, 4, 5, 6, 7].map((n) => cite(n));
    assert.deepEqual(
        citationsCitedIn("Pilot moves to Nagoya [1]. Contract capped at 3.2M [4].", all).map((c) => c.ref),
        [1, 4],
    );
});

test("an answer that cites nothing shows no sources", () => {
    assert.deepEqual(citationsCitedIn("Draft created and awaiting your approval.", [cite(1), cite(2)]), []);
});

test("grouped markers cite every ref they carry; repeats count once", () => {
    assert.deepEqual(citedRefs("Both agree [1, 3]. Again [3] and [1]."), [1, 3]);
    assert.deepEqual(citationsCitedIn("x [2, 3]", [cite(1), cite(2), cite(3)]).map((c) => c.ref), [2, 3]);
});

test("a number in brackets is not a citation", () => {
    assert.deepEqual(citedRefs("Total [1,000] units, ratio [007,8], list [0]."), []);
    assert.deepEqual(refsInMarker("[1,000]"), []);
    assert.deepEqual(refsInMarker("[12]"), [12]);
});

test("a cited ref that was never retrieved shows nothing for it", () => {
    assert.deepEqual(citationsCitedIn("Claim [9].", [cite(1), cite(2)]), []);
});

test("the parser is the one the inline chips use, and the BE verifier's", () => {
    const md = readFileSync(new URL("../../src/components/trace/Markdown.tsx", import.meta.url), "utf8");
    assert.ok(md.includes('from "@/lib/citations/citedRefs"'), "Markdown.tsx must import the shared parser, not keep a copy");
    const be = readFileSync(new URL("../../../BE/src/lib/citationLadder.ts", import.meta.url), "utf8");
    assert.ok(be.includes("const REF_MARKER_SRC = /\\[\\d+(?:\\s*,\\s*\\d+)*\\]/.source;"), "BE marker pattern changed");
});

// Live 2026-11-06: the Assistant answered "add Steve South to the Trader list…" correctly from the right e-mail but wrote no
// [n]; the BE matched the answer to its passages (citation_verification, citationLadder.inferCitations) and stored them,
// and the row filtered them away because it only knew markers. The row now shows what the answer is made of.
const { citationsShown }: typeof import("../../src/lib/citations/citedRefs.ts") = await import("../../src/lib/citations/citedRefs.ts");

test("an answer with no marker shows the sources the BE matched to it, never an unsupported one", () => {
    const all = [1, 2, 3, 4].map((n) => cite(n));
    const shown = citationsShown("Add Steve South to the Trader list.", all, { 1: "supported", 2: "unsupported", 3: "partial" });
    assert.deepEqual(shown.map((c) => c.ref), [1, 3]);
});

test("an answer that writes markers shows those sources only", () => {
    const all = [1, 2, 3].map((n) => cite(n));
    assert.deepEqual(citationsShown("Pilot moves to Nagoya [2].", all, { 1: "supported", 2: "supported" }).map((c) => c.ref), [2]);
});

test("nothing cited and nothing matched: no sources", () => {
    assert.deepEqual(citationsShown("Draft created and awaiting your approval.", [cite(1), cite(2)], {}), []);
    assert.deepEqual(citationsShown("Draft created.", [cite(1)], undefined), []);
});

test("a marker naming no retrieved source shows nothing, and does not pull in the rest", () => {
    assert.deepEqual(citationsShown("See [12].", [cite(1), cite(2)], { 12: "unsupported" }), []);
});
