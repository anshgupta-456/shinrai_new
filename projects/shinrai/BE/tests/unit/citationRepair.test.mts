/**
 * citationRepair.test.mts — a citation number that names no source of THIS turn is renumbered or removed.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found live 2026-11-06 (end-to-end test of the Assistant): a follow-up "Where does it say the 50 MW threshold? Cite the
 * source." was answered with the right passage quoted word for word, cited as "[12]" — a number taken from an EARLIER
 * answer in the same chat. This turn's sources were [1]–[10]; the passage was its [3]. The verifier rightly said
 * "unsupported", and the user saw a citation chip that led nowhere. `repairCitationMarkers` decides from the text, the
 * same way `inferCitations` does: the claim next to the stale number is matched against this turn's passages; the
 * number becomes the passage that holds the claim, or goes when none does. Markers that name a real source are never
 * touched.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import type { AnswerCitation } from "../../../events/protocol.ts";
import { repairCitationMarkers } from "../../src/lib/citationLadder.ts";

const cite = (ref: number): AnswerCitation =>
    ({ ref, document_id: `d${ref}`, title: `t${ref}`, chunk_id: `c${ref}`, chunk_index: 0, page_start: 1, page_end: 1, char_start: 0, char_end: 10, evidence_type: "chunk", quote: "" }) as AnswerCitation;

const CITES = [1, 2, 3, 4, 5].map(cite);
const TEXT: Record<number, string> = {
    1: "AIML Intern at 9Sprints. Apply now for the internship role in Bangalore.",
    2: "Found it online? Cite it in Word with Paperpal's citation tools.",
    3: "To the greatest extent possible, California should shift control over interconnection away from the utility. "
        + "Barrier: Permitting and Air Quality Issues. Developers of distributed (i.e., on-site) generation that is 50 MWs or "
        + "greater must receive certification from the California Energy Commission and therefore face all of the impediments.",
    4: "Save 35% sitewide with code TUX35 before Friday.",
    5: "The quarterly revenue table: 12 regions, 4 segments.",
};

test("a stale number next to a quote of this turn's passage becomes that passage's number", () => {
    const answer =
        "The 50 MW threshold is stated in **Excerpt [12]**:\n\n> “Developers of distributed (i.e., on-site) generation that is "
        + "50 MWs or greater must receive certification from the California Energy Commission.”";
    const out = repairCitationMarkers(answer, CITES, TEXT);
    assert.equal(out.content, answer.replace("[12]", "[3]"));
    assert.deepEqual(out.changes, [{ from: [12], to: [3] }]);
});

test("a stale number whose claim no passage of this turn holds is removed, with the space before it", () => {
    const out = repairCitationMarkers("The board meets on Tuesday at the Houston office [12].", CITES, TEXT);
    assert.equal(out.content, "The board meets on Tuesday at the Houston office.");
    assert.deepEqual(out.changes, [{ from: [12], to: [] }]);
});

test("markers that name this turn's sources are never touched", () => {
    const answer = "Facilities of 50 MWs or greater need certification [3]. Use code TUX35 [4].";
    const out = repairCitationMarkers(answer, CITES, TEXT);
    assert.equal(out.content, answer);
    assert.deepEqual(out.changes, []);
});

test("in a grouped marker only the stale number changes", () => {
    const answer = "Developers of distributed generation of 50 MWs or greater must receive certification from the California Energy Commission [3, 14].";
    const out = repairCitationMarkers(answer, CITES, TEXT);
    assert.equal(out.content, answer.replace("[3, 14]", "[3]"), "14 resolves to 3, which the marker already names");
    assert.deepEqual(out.changes, [{ from: [3, 14], to: [3] }]);
});

test("the number inside a stale marker is not evidence for any passage", () => {
    // Passage 5 contains "12"; the claim itself has no figure, so [12] must not become [5].
    const out = repairCitationMarkers("The meeting was moved to the afternoon [12].", CITES, TEXT);
    assert.equal(out.content, "The meeting was moved to the afternoon.");
});

test("a bracketed number that is not a citation is left alone", () => {
    const answer = "The pool paid out [1,000] dollars in total.";
    assert.equal(repairCitationMarkers(answer, CITES, TEXT).content, answer);
});

test("a refusal keeps no stale marker", () => {
    const out = repairCitationMarkers("I cannot find the Cilco Transaction Summary in the excerpts [7].", CITES, TEXT);
    assert.equal(out.content, "I cannot find the Cilco Transaction Summary in the excerpts.");
});

test("no sources this turn: nothing to repair against, the answer is returned as it is", () => {
    const answer = "See [2].";
    assert.deepEqual(repairCitationMarkers(answer, [], {}), { content: answer, changes: [] });
});

test("a grouped marker keeps its valid number beside the repaired one", () => {
    const answer = "Developers of distributed generation of 50 MWs or greater must receive certification from the California Energy Commission [2, 14].";
    const out = repairCitationMarkers(answer, CITES, TEXT);
    assert.equal(out.content, answer.replace("[2, 14]", "[2, 3]"));
});

test("the sentence a marker ends is its claim; the next sentence is only read when that sentence matches nothing", () => {
    // Read together, the two sentences would also match passage 4 (35%, sitewide, Friday): [12] must become [3] alone.
    const answer =
        "Facilities of 50 MWs or greater need California Energy Commission certification [12]. The sitewide discount is 35% before Friday.";
    const out = repairCitationMarkers(answer, CITES, TEXT);
    assert.equal(out.content, answer.replace("[12]", "[3]"));
});
