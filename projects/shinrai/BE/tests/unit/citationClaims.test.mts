/**
 * citationClaims.test.mts — a cited claim must be found in its passage by its words, not only by its number.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Before 2026-11-26 a marker was "supported", 100%, whenever its number named a source of the turn and no figure beside it was
 * missing from that source. Measured on stored eval answers, every citation of the WRONG document passed that way.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { claimSupport, claimsByRef, verifyCitations, PARTIAL_SHARE, SUPPORTED_SHARE } from "../../src/lib/citationLadder.ts";

const cits = (n: number) => Array.from({ length: n }, (_, i) => ({ ref: i + 1 })) as never[];
const status = (answer: string, textByRef: Record<number, string>, numbersByRef?: Record<number, string[]>) =>
    Object.fromEntries(
        verifyCitations(answer, cits(Object.keys(textByRef).length), { textByRef, ...(numbersByRef ? { numbersByRef } : {}) }).map((v) => [
            v.ref,
            `${v.status} ${v.trust_score}`,
        ]),
    );

const AMEREN =
    "[Email thread_id: t1 | Subject: FW: Ameren]\nFrom: panus@enron.com\nAmeren has sent a termination notice to Enron. Please remove " +
    "Ameren from the list of counterparties for whom we are resuming the scheduling of power.";
const POOL =
    "[Email thread_id: t2 | Subject: Football pool]\nFrom: pool@enron.com\nOnly 22 entries this weekend, so the prize is $66. Picks are due " +
    "by Friday noon.";
const MEMO_JA = "[Email thread_id: t3 | Subject: 価格改定のお知らせ]\n来月より部品Aの単価を改定いたします。新単価は一個あたり千二百円です。";

test("a claim whose words are in its passage is supported, with the share as its score", () => {
    const got = status("Ameren sent a termination notice, so it is no longer among the counterparties whose power is scheduled [1].", {
        1: AMEREN,
        2: POOL,
    });
    assert.match(got[1]!, /^supported /);
    assert.ok(Number(got[1]!.split(" ")[1]) >= SUPPORTED_SHARE);
});

test("the same claim cited to another document is unsupported", () => {
    const got = status("Ameren sent a termination notice, so it is no longer among the counterparties whose power is scheduled [2].", {
        1: AMEREN,
        2: POOL,
    });
    assert.match(got[2]!, /^unsupported /);
    assert.ok(Number(got[2]!.split(" ")[1]) < PARTIAL_SHARE);
});

test("a claim the passage holds in part is partial", () => {
    const share = claimSupport("Ameren terminated its gasoline pipeline contracts with Dynegy and Williams", AMEREN)!;
    assert.ok(share >= PARTIAL_SHARE && share < SUPPORTED_SHARE, String(share));
});

test("without the passages only the number and the figures are checked, as before", () => {
    const got = verifyCitations("Ameren left the pool [2].", cits(2));
    assert.deepEqual(got, [{ type: "citation_verification", ref: 2, status: "supported", trust_score: 1 }]);
});

test("a missing figure still makes it partial even when the words match", () => {
    const got = status("The weekend prize is $90 [1].", { 1: POOL }, { 1: ["22", "66"] });
    assert.deepEqual(got, { 1: "partial 0.5" });
});

test("figures count as words: a phone number found in the passage supports the claim", () => {
    const passage = "From: kevin@firstdata.com\nCall me at 303-488-8226 to set up the introduction meeting with First Data.";
    assert.ok(claimSupport("Kevin Morrissey's phone number is 303-488-8226", passage)! >= SUPPORTED_SHARE);
});

test("an English claim about a Japanese passage, or the reverse, is not judged by words", () => {
    assert.equal(claimSupport("The unit price of part A changes next month to 1,200 yen", MEMO_JA), null);
    assert.equal(claimSupport("部品Aの単価は来月改定されます", POOL), null);
    // and keeps the marker check alone
    assert.deepEqual(status("The unit price of part A changes next month [1].", { 1: MEMO_JA }), { 1: "supported 1" });
});

test("a Japanese claim is judged by its character pairs", () => {
    assert.ok(claimSupport("来月から部品Aの単価が改定されます", MEMO_JA)! >= SUPPORTED_SHARE);
    assert.ok(claimSupport("出張旅費の精算期限は月末です", MEMO_JA)! < PARTIAL_SHARE);
});

test("a claim with fewer than two words to check is not judged by words", () => {
    assert.equal(claimSupport("Yes", AMEREN), null);
    assert.equal(claimSupport("It was Ameren", AMEREN), null);
});

test("a list item is judged by itself: the other items' words do not support it", () => {
    const answer = [
        "The excerpts mention:",
        "- Ameren sent a termination notice to Enron [1]",
        "- Weekend football pool entries and prize money [1]",
    ].join("\n");
    const claims = claimsByRef(answer).get(1)!;
    assert.deepEqual(claims, ["Ameren sent a termination notice to Enron", "Weekend football pool entries and prize money"]);
    assert.ok(claimSupport(claims[1]!, AMEREN)! < PARTIAL_SHARE);
});

test("a pointer sentence is judged with the facts written since the previous marker", () => {
    const answer =
        "Webb Jennings is offering these spreads for the first game:\n\n* 9 points: $50\n* 15 points: $300\n\n" +
        "These details are found in the email forwarded by Michael Simmons [1].";
    const passage = "From: simmons@enron.com\nWebb Jennings has the following spreads out for the first game:\n9 pts $50\n15 pts $300";
    assert.equal(status(answer, { 1: passage })[1]!.split(" ")[0], "supported");
});

test("a marker alone on the last line stands for the answer above it", () => {
    const answer = "According to the email forwarded by Stephanie Panus, Ameren sent a termination notice.\n\n[1]";
    assert.equal(status(answer, { 1: AMEREN })[1]!.split(" ")[0], "supported");
});

test("a source cited for two claims is judged by the one it holds best", () => {
    const answer = "Ameren sent a termination notice [1]. The weather in Houston was mild all week [1].";
    assert.equal(status(answer, { 1: AMEREN })[1]!.split(" ")[0], "supported");
});

test("a number naming no source is still unsupported at 0", () => {
    assert.deepEqual(status("Ameren sent a termination notice [3].", { 1: AMEREN, 2: POOL }), { 3: "unsupported 0" });
});
