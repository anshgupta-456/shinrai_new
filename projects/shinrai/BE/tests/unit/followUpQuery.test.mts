/**
 * followUpQuery.test.mts — a follow-up that only makes sense after the previous question is searched WITH it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Measured 2026-11-06 through the full Assistant: "Where in the document does it say that? Cite the source." was
 * searched on its own, so the Brain returned unrelated mail (job alerts, newsletters) and the answer's citations named
 * those — sources that "exist" in the turn but are not where the fact is. A message that points back ("it", "that",
 * "それ") and brings almost no topic of its own is searched as the previous question plus its own topic words. Any
 * other message is searched exactly as typed.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { followUpRetrievalQuery } from "../../src/lib/followUpQuery.ts";
import { splitCompoundQuestion } from "../../src/lib/queryParts.ts";

const PREV = "Which distributed generation facilities must get California Energy Commission certification?";

test("a follow-up with no topic of its own is searched as the previous question", () => {
    const q = followUpRetrievalQuery("Where in the document does it say that? Cite the source.", PREV);
    assert.equal(q, "Which distributed generation facilities must get California Energy Commission certification");
});

test("a follow-up keeps the few topic words it brings", () => {
    const q = followUpRetrievalQuery("Where does it say the 50 MW threshold? Cite the source.", PREV);
    assert.equal(q, "Which distributed generation facilities must get California Energy Commission certification 50 MW threshold");
});

test("the combined query is one question for the compound splitter", () => {
    for (const msg of ["Where in the document does it say that? Cite the source.", "Who sent it? And when?"]) {
        assert.equal(splitCompoundQuestion(followUpRetrievalQuery(msg, PREV)).length, 1, msg);
    }
});

test("a message with no back-reference is searched as typed", () => {
    const msg = "What is on my calendar next week?";
    assert.equal(followUpRetrievalQuery(msg, PREV), msg);
});

test("a message that points back but brings its own topic is searched as typed", () => {
    const msg = "What does that contract say about Acme renewal penalties and termination fees?";
    assert.equal(followUpRetrievalQuery(msg, PREV), msg);
});

test("the first message of a chat is searched as typed", () => {
    const msg = "Where does it say that?";
    assert.equal(followUpRetrievalQuery(msg, null), msg);
    assert.equal(followUpRetrievalQuery(msg, "   "), msg);
});

test("pronouns inside ordinary words are not back-references", () => {
    // "itinerary", "thereafter", "theme" contain it / there / the but point back at nothing.
    const msg = "Send the itinerary thereafter";
    assert.equal(followUpRetrievalQuery(msg, PREV), msg);
});

test("Japanese: a short follow-up pointing back is searched with the previous question", () => {
    const q = followUpRetrievalQuery("それはどこに書いてありますか？", "分散型発電の認証が必要な規模は？");
    assert.equal(q, "分散型発電の認証が必要な規模は それはどこに書いてありますか？");
});

test("Japanese: a long message with its own topic is searched as typed", () => {
    const msg = "その契約について、更新時の違約金と解約手数料の条件を詳しく教えてください。";
    assert.equal(followUpRetrievalQuery(msg, "分散型発電の認証が必要な規模は？"), msg);
});

test("Japanese: a short message that points back at nothing is searched as typed", () => {
    const msg = "来週の予定を教えてください。";
    assert.equal(followUpRetrievalQuery(msg, "分散型発電の認証が必要な規模は？"), msg);
});
