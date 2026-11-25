/**
 * durableFacts.test.mts — only facts worth recalling in OTHER conversations become durable memory.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found 2026-11-08 on the Brain page: the Memory jar of the operator's workspace held, from ONE chat,
 *   "The memory is limited to one assistant conversation."   (the summary prompt's own words, echoed back)
 *   "The conversation is factual and concise."
 *   "The user requested the source for the 50 MW threshold."
 *   "The source for the 50 MW threshold is Excerpt [12]."      (a citation number: meaningless outside its turn)
 * Every key fact the rolling summary produced was promoted to cross-chat memory, and memories are recalled into later
 * turns. These are statements ABOUT the conversation, not facts: they are dropped before anything is remembered.
 */
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

process.env.SHINRAI_DB_PATH = ":memory:";
import { durableFacts } from "../../src/lib/durableFacts.ts";
import { rememberFacts } from "../../src/lib/memory.ts";

// The 12 memories the Brain page showed, verbatim.
const JUNK = [
    "The memory is limited to one assistant conversation.",
    "The conversation is factual and concise.",
    "The source for the 50 MW threshold is Excerpt [12].",
    "The user requested the source for the 50 MW threshold.",
    "The user asked about the CEC certification size requirement.",
    "The user asked about natural gas's future role.",
    "The conversation maintained a compact rolling memory.",
    "The 50 MW threshold is cited in Excerpt [12].",
];
const KEEP = [
    "CEC certification imposes development impediments on large-scale generation.",
    "Distributed generation facilities must be 50 MWs or greater for CEC certification.",
    "Natural gas prices increased over 100% in the last fifteen months.",
    "Delaney Hunter believes natural gas cost/availability will dominate CA electricity generation.",
];

test("statements about the conversation, the memory or what the user asked are not facts", () => {
    for (const f of JUNK) assert.deepEqual(durableFacts([f]), [], f);
});

test("the same meta in other phrasings is dropped too", () => {
    for (const f of ["A compact rolling memory of the chat was maintained.", "Kept as an assistant conversation log.", "期限は抜粋2に書かれている。"]) {
        assert.deepEqual(durableFacts([f]), [], f);
    }
});

test("facts about the work survive unchanged", () => {
    assert.deepEqual(durableFacts(KEEP), KEEP);
    assert.deepEqual(durableFacts([...JUNK, ...KEEP]), KEEP);
});

test("citation numbers in any form are not memory", () => {
    for (const f of ["Revenue rose 12% [3].", "See source [2] for the deadline.", "The deadline is in excerpt 4.", "期限は抜粋[2]にあります。", "出典[5]によると納期は7月25日。"]) {
        assert.deepEqual(durableFacts([f]), [], f);
    }
});

test("Japanese: questions and talk about this chat are dropped, facts kept", () => {
    assert.deepEqual(durableFacts(["ユーザーは納期について質問した。", "この会話は簡潔だった。", "ユーザーが出典を求めた。"]), []);
    assert.deepEqual(durableFacts(["納期は7月25日。", "学生の成績", "佐藤さんは購買部の部長。"]), ["納期は7月25日。", "学生の成績", "佐藤さんは購買部の部長。"]);
});

test("what the user TOLD us is a fact; only what they asked is not", () => {
    const told = ["The user prefers replies in Japanese.", "The user's manager is Akira Tanaka.", "The user is meeting Akira on Thursday at 3 pm."];
    assert.deepEqual(durableFacts(told), told);
    assert.deepEqual(durableFacts(["The user wanted to know the 50 MW rule.", "User inquired about the warranty."]), []);
});

test("ordinary words that merely contain the patterns are not caught", () => {
    const fine = [
        "The conversation rate on the landing page is 3%.",
        "Excerpts from the board minutes go to legal first.",
        "The vendor is KITSUNE-7.",
        "Akira said the session was productive and agreed to a 3% discount.",
    ];
    // "conversation rate" is a metric, not this chat; a policy about excerpts is a fact about the work; a sentence that only
    // MENTIONS a session (not one that starts by describing this chat) is a fact about a meeting.
    assert.deepEqual(durableFacts(fine), fine);
});

// ── the gate sits in rememberFacts, the one path into durable memory ──────────
const realFetch = globalThis.fetch;
afterEach(() => {
    globalThis.fetch = realFetch;
    delete process.env.SHINRAI_BRAIN_URL;
});

test("rememberFacts sends GBrain only the durable facts (and nothing when none survive)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain.test";
    const sent: unknown[] = [];
    globalThis.fetch = (async (_url: string, init: RequestInit) => {
        sent.push(JSON.parse(String(init.body)));
        return new Response("{}", { status: 200 });
    }) as typeof fetch;
    await rememberFacts("tenant-corp-0001", "corporate", [...JUNK, ...KEEP].map((content) => ({ content, source_ref: "chat:c1" })));
    assert.equal(sent.length, 1);
    assert.deepEqual((sent[0] as { facts: { content: string }[] }).facts.map((f) => f.content), KEEP);
    sent.length = 0;
    await rememberFacts("tenant-corp-0001", "corporate", JUNK.map((content) => ({ content })));
    assert.equal(sent.length, 0, "no call at all when every fact was junk");
});
