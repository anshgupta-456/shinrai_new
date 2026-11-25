/**
 * citationInference.test.mts — an answer that cites nothing still shows the passages that support it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found live 2026-10-16: the Assistant answered "The official website is https://tnpfot.du.ac.in/ … 73%" from two retrieved passages but
 * wrote no [n] marker, so the verifier (which only checks markers the model chooses to write) emitted nothing and the UI showed no Sources
 * row, although both passages were stored with the turn. `inferCitations` decides from the text itself: a retrieved passage is a source of
 * the answer when the answer's own numbers, URLs, e-mail addresses and distinctive words are found in it. It never invents support.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import type { AnswerCitation } from "../../../events/protocol.ts";
import { inferCitations } from "../../src/lib/citationLadder.ts";

const cite = (ref: number, title: string): AnswerCitation =>
    ({ ref, document_id: `d${ref}`, title, chunk_id: `c${ref}`, chunk_index: 0, page_start: ref, page_end: ref, char_start: 0, char_end: 10, evidence_type: "chunk", quote: "" }) as AnswerCitation;

const CITES = [cite(1, "brochure"), cite(2, "brochure"), cite(3, "other"), cite(4, "orion")];
const TEXT: Record<number, string> = {
    1: "Dr. Sangeeta Yadav Training Placement Officer Email: sangeeta@fot.du.ac.in Our Website: https://tnpfot.du.ac.in/ 22",
    2: "SPECIALIZATION DISTRIBUTION - CSE (2027 BATCH) AI&ML - 73% Software Engineering - 23% Minor in Economics - 2%",
    3: "Placement statistics: the highest package was 42 LPA and the median 9 LPA across 283 candidates.",
    4: "The pilot is moving to the Nagaya plant. The go-live date is January 12th. Kenji owns the vendor call on Friday.",
};

test("an answer with no [n] marker gets the passages that contain what it states", () => {
    const answer = "Based on the brochure:\n\n* The official website is https://tnpfot.du.ac.in/.\n* The share of the CSE batch specializing in AI&ML is 73%.";
    const out = inferCitations(answer, CITES, TEXT);
    assert.deepEqual(out.map((v) => v.ref), [1, 2]);
    for (const v of out) {
        assert.equal(v.type, "citation_verification");
        assert.equal(v.status, "supported", "every number and URL of the answer is found in the sources");
        assert.equal(v.trust_score, 1);
    }
});

test("a passage that holds only part of what the answer claims is partial, scored by coverage", () => {
    const out = inferCitations("The website is https://tnpfot.du.ac.in/ and the batch has 999 students.", CITES, TEXT);
    assert.deepEqual(out.map((v) => v.ref), [1]);
    assert.equal(out[0].status, "partial");
    const score = out[0]?.trust_score ?? -1;
    assert.ok(score > 0 && score < 1);
});

test("an answer from prose alone (no numbers or addresses) is attributed by distinctive words", () => {
    const out = inferCitations("The pilot is moving to the Nagaya plant and Kenji owns the vendor call.", CITES, TEXT);
    assert.deepEqual(out.map((v) => v.ref), [4]);
    assert.notEqual(out[0].status, "unsupported");
});

test("nothing supports it, nothing is attached", () => {
    assert.deepEqual(inferCitations("The warranty lasts 36 months and covers batteries.", CITES, TEXT), []);
    assert.deepEqual(inferCitations("", CITES, TEXT), []);
    assert.deepEqual(inferCitations("Yes.", CITES, TEXT), []);
});

test("a refusal gets no sources, even when retrieval was related", () => {
    for (const refusal of [
        "I cannot find the website URL on the Contact Us page from the provided pages. The brochure shows placement statistics.",
        "I can't find that information in your documents about the brochure placement statistics.",
        "The excerpts do not contain the answer.",
        "No information about the Nagaya plant pilot was found.",
    ]) {
        assert.deepEqual(inferCitations(refusal, CITES, TEXT), [], refusal);
    }
});

test("at most four sources are attached, best first", () => {
    const many = Array.from({ length: 8 }, (_, i) => cite(i + 1, "d"));
    const texts: Record<number, string> = {};
    many.forEach((c) => (texts[c.ref] = "The total was 1275000 yen for the Quasar-9 pumps order."));
    assert.equal(inferCitations("The total was 1275000 yen for the Quasar-9 pumps order.", many, texts).length, 4);
});

test("a passage with no text available is never attached", () => {
    assert.deepEqual(inferCitations("The go-live date is January 12th.", CITES, { 1: "", 2: "" }), []);
    assert.deepEqual(inferCitations("The go-live date is January 12th.", CITES, undefined), []);
});

test("numbers match as numbers: 1,275,000 and 1275000 are the same figure; a year alone is not evidence", () => {
    const out = inferCitations("The total is 1,275,000 yen.", [cite(1, "po")], { 1: "Total amount: 1275000 yen, net 30." });
    assert.equal(out[0]?.status, "supported");
    assert.deepEqual(inferCitations("It was signed in 2026.", [cite(1, "po")], { 1: "Dated 2026. Net 30." }), []);
});

// ── a page reference is not a claimed figure ────────────────────────────────
import { verifyCitations } from "../../src/lib/citationLadder.ts";

test("'(p. 25)' beside a citation is a page reference, not a figure the passage must contain", () => {
    const c = [cite(1, "brochure")];
    const nums = { 1: ["22"] }; // the passage's own numbers: 22 (its page footer), not 25
    for (const answer of [
        "The website on the Contact Us page (p. 25) is https://tnpfot.du.ac.in/ [1].",
        "The website is on page 25: https://tnpfot.du.ac.in/ [1].",
        "See pages 24-25 for the website https://tnpfot.du.ac.in/ [1].",
        "The website (pp. 24–25) is https://tnpfot.du.ac.in/ [1].",
    ]) {
        const [v] = verifyCitations(answer, c, { numbersByRef: nums });
        assert.equal(v.status, "supported", answer);
    }
    // a real figure the passage lacks is still partial
    assert.equal(verifyCitations("Revenue was 999 yen [1].", c, { numbersByRef: nums })[0].status, "partial");
    // "page" as part of a figure's unit is not stripped: "25 pages" is a count
    assert.equal(verifyCitations("The report is 25 pages long [1].", c, { numbersByRef: nums })[0].status, "partial");
});

test("a numbered-list marker ('1.', '2)') is formatting, not a figure the cited passage must contain", () => {
    const c = [cite(1, "brochure"), cite(3, "brochure")];
    const nums = { 1: ["22"], 3: ["22"] };
    const answer = "Based on the brochure:\n\n1. **Website on the Contact Us page:** The website listed is https://tnpfot.du.ac.in/ [1][3].\n2) Second item has no figure [1].";
    for (const v of verifyCitations(answer, c, { numbersByRef: nums })) assert.equal(v.status, "supported", `ref ${v.ref}`);
    // a figure that follows a list marker is still checked
    assert.equal(verifyCitations("1. Revenue was 999 yen [1].", [cite(1, "b")], { numbersByRef: { 1: ["22"] } })[0].status, "partial");
});

test("adjacent markers share the claim before them; they do not borrow the NEXT sentence's figure", () => {
    const c = [cite(1, "brochure"), cite(3, "brochure"), cite(2, "chart")];
    const nums = { 1: ["22"], 3: ["22"], 2: ["73", "23"] };
    const answer = "* The official website is https://tnpfot.du.ac.in/ [1][3].\n* The share of the CSE batch is 73% [2].";
    const out = Object.fromEntries(verifyCitations(answer, c, { numbersByRef: nums }).map((v) => [v.ref, v.status]));
    assert.deepEqual(out, { 1: "supported", 3: "supported", 2: "supported" });
    // a grouped-by-adjacency claim with a figure is checked against every marker of the run
    const figure = verifyCitations("Revenue was 999 yen [1][3].", c, { numbersByRef: nums });
    assert.deepEqual(figure.map((v) => v.status), ["partial", "partial"]);
});

test("text after a marker is a claim only to the end of its own line: a following bullet's figure is not borrowed", () => {
    const c = [cite(1, "b"), cite(2, "chart"), cite(3, "b")];
    const nums = { 1: ["22"], 2: ["73"], 3: ["22"] };
    const answer = "Based on the brochure:\n1. The website on the Contact Us page is **https://tnpfot.du.ac.in/** [1, 3].\n2. The share of the CSE batch specializing in AI&ML is **73%** [2].";
    const out = Object.fromEntries(verifyCitations(answer, c, { numbersByRef: nums }).map((v) => [v.ref, v.status]));
    assert.deepEqual(out, { 1: "supported", 3: "supported", 2: "supported" });
    // a figure that follows its marker on the SAME line is still the claim ("[1] Revenue rose 12%")
    assert.equal(verifyCitations("[1] Revenue rose 12% in Q3.", [cite(1, "b")], { numbersByRef: { 1: ["99"] } })[0].status, "partial");
    assert.equal(verifyCitations("[1] Revenue rose 12% in Q3.", [cite(1, "b")], { numbersByRef: { 1: ["12"] } })[0].status, "supported");
});

// ── measured 2026-11-06 through the full Assistant: 2 of 6 answers without a Sources row were these two defects ──────────────────
const MAIL = [cite(1, "mail")];

test("a negative fact inside an answer is not a refusal: only the answer's opening decides that", () => {
    const text = { 1: "I joined Electronic Data Systems (EDS) over 12 years ago and have supported numerous accounts in diverse industries in technical and business roles. Unfortunately I don't have the opportunity to work in the energy industry within EDS." };
    const answer =
        "According to her email, Rebecca Quenet joined Electronic Data Systems (EDS) over 12 years ago and has supported numerous accounts in diverse industries. " +
        "She also mentions that she does not have the opportunity to work in the energy industry within EDS.";
    assert.deepEqual(inferCitations(answer, MAIL, text).map((v) => [v.ref, v.status]), [[1, "supported"]]);
});

test("a refusal is still recognised in the opening, including 'no excerpt …' and '… does not exist in …'", () => {
    const text = { 1: "No one would show a decent bid for a 16-hr preschedule in SERC. Robert Bailey sent the schedule on 07/26/2001." };
    for (const refusal of [
        "No excerpt in the provided sources contains a bid price for a 16 hour average in SERC. Source [1] mentions that no one would show a decent bid for a 16-hr preschedule.",
        "The requested email from Robert Bailey sent on 07/26/2001 does not exist in the provided excerpts. The available excerpts mention the SERC preschedule.",
        "None of the provided excerpts gives the SERC bid for a 16-hr preschedule.",
        // a short first segment ("Dr.") is not the whole opening
        "Dr. Bailey's schedule email does not contain the SERC bid for a 16-hr preschedule.",
    ]) {
        assert.deepEqual(inferCitations(refusal, MAIL, text), [], refusal);
    }
});

test("'does not exist' as a fact is not a refusal", () => {
    const text = { 1: "When a resource is told to reduce deliveries to relieve local congestion and a Market Solution does not exist, the net effect for the QSE is zero." };
    const answer = "When a resource reduces deliveries to relieve local congestion and a Market Solution does not exist, the net effect for the QSE is zero.";
    assert.deepEqual(inferCitations(answer, MAIL, text).map((v) => v.ref), [1]);
});

test("a decimal written without its leading zero is the same figure: '.145' in the source supports '0.145' in the answer", () => {
    const text = { 1: "The fee per Geoff Storey the trader is .145 cents per mm that we owe them for the exchange. This is also known as a spread fee." };
    const out = inferCitations("The exchange fee, also known as the spread fee, is 0.145 cents per mm.", MAIL, text);
    assert.deepEqual(out.map((v) => [v.ref, v.status]), [[1, "supported"]]);
    // and the verifier reads it the same way when the model writes the marker
    assert.equal(verifyCitations("The spread fee is 0.145 cents per mm [1].", MAIL, { numbersByRef: { 1: ["0.145"] } })[0].status, "supported");
    // a dot after a letter is not a decimal point: "file.145" is not the figure 0.145
    assert.deepEqual(inferCitations("Saved as file.145 today.", MAIL, { 1: "The fee is 0.145 per unit." }), []);
});
