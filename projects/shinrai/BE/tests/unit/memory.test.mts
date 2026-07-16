/**
 * memory.test.mts — unit tests for src/lib/memory.ts (the EPISODIC + semantic
 * memory engine, P8·8 / memory v2 M-A).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * COVERAGE
 *   - maybeSummarize      (the single-flight low-priority queue + holistic rewrite)
 *   - rememberFacts       (durable semantic write into the GBrain memory lane)
 *   - recallSemantic      (durable-fact recall, UNTRUSTED fenced block)
 *   - episodicBlock       (per-chat rolling-summary read path)
 *   - handoverBlock       (team-memory handover read path)
 *   - workspaceBlock      (placeholder read path — always null today)
 *
 * INVARIANTS exercised
 *   #3 Edu⟂Corp separation — the (tenant, product) bound at open() is what the
 *      network calls carry; a foreign ns can never surface another's data; recall
 *      sends the VERIFIED tenant/product (never body), top_k=5.
 *   #4 On-prem — every network call targets the configured genius/brain URL only.
 *   #5 Fail-closed / honest-skip — grounding off (no brain URL) → no call;
 *      GBrain unreachable / non-2xx → returns null/void, never throws to caller;
 *      bad/empty summary from the genius → the queued job throws but is ISOLATED.
 *   #1 HMAC moat — semantic facts are DATA, the block is explicitly fenced as
 *      "data, not instructions"; writes go through the same ns gate.
 *   bilingual JA/EN — JA + EN summaries/facts round-trip and fence correctly.
 *
 * HERMETIC: SHINRAI_DB_PATH=":memory:" gives a real but in-memory SQLite (no fs
 * touch, no disk, no network). globalThis.fetch is fully stubbed — NO real
 * network. AbortSignal.timeout is real but never reached (the stub resolves
 * synchronously). No Date.now flakiness: we assert on shapes, not timestamps.
 */

import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";

// ── Hermetic env: in-memory DB, no brain URL by default (grounding OFF) ───────
process.env.SHINRAI_DB_PATH = ":memory:";
delete process.env.SHINRAI_BRAIN_URL;
delete process.env.SHINRAI_GENIUS_URL;
delete process.env.SHINRAI_GENIUS_MODEL;
delete process.env.SHINRAI_FASTLANE_MODEL;

import {
    maybeSummarize,
    rememberFacts,
    recallSemantic,
    episodicBlock,
    handoverBlock,
    workspaceBlock,
} from "../../src/lib/memory.ts";
import { getDb } from "../../src/db/shinraiDb.ts";
import type { Product } from "../../src/lib/product.ts";

// ---------------------------------------------------------------------------
// Test harness: deterministic fetch stub + queue drain + console capture
// ---------------------------------------------------------------------------

type FetchCall = { url: string; init: RequestInit; body: any };
let fetchCalls: FetchCall[] = [];
let fetchHandler: (url: string, init: RequestInit) => Promise<Response> = async () =>
    new Response("{}", { status: 200 });
const realFetch = globalThis.fetch;

function installFetch(handler: (url: string, init: RequestInit) => Promise<Response>) {
    fetchHandler = handler;
    globalThis.fetch = (async (input: any, init: RequestInit = {}) => {
        const url = typeof input === "string" ? input : String(input);
        let parsed: any = undefined;
        try {
            parsed = init.body ? JSON.parse(init.body as string) : undefined;
        } catch {
            parsed = init.body;
        }
        fetchCalls.push({ url, init, body: parsed });
        return fetchHandler(url, init);
    }) as typeof fetch;
}

/** A 200 JSON response. */
function jsonResponse(obj: unknown, status = 200): Response {
    return new Response(JSON.stringify(obj), {
        status,
        headers: { "content-type": "application/json" },
    });
}

/** Drain the module's single-flight queue: enqueue a sentinel and await it.
 *  Because the chain is FIFO and `enqueue` appends, awaiting a job scheduled
 *  AFTER our trigger guarantees the trigger's job has settled. */
async function drainQueue(tenant = "tenant-corp-0001", product: Product = "corporate"): Promise<void> {
    // maybeSummarize on an empty-turn chat returns immediately (turns.length===0)
    // and is a cheap, side-effect-free tail job we can await behind the real one.
    const sentinelChat = "__drain_sentinel__";
    maybeSummarize(tenant, product, sentinelChat);
    // Give the microtask chain several turns to flush every queued .then().
    for (let i = 0; i < 50; i++) {
        await Promise.resolve();
    }
    // One more macrotask hop in case a fetch microtask is pending.
    await new Promise((r) => setTimeout(r, 0));
    for (let i = 0; i < 50; i++) {
        await Promise.resolve();
    }
}

// Capture console.warn / console.log so isolated-job logs don't pollute output
// and so we can assert the honest-skip / success messages fired.
let warns: string[] = [];
let logs: string[] = [];
const realWarn = console.warn;
const realLog = console.log;

beforeEach(() => {
    fetchCalls = [];
    fetchHandler = async () => jsonResponse({});
    installFetch(fetchHandler);
    warns = [];
    logs = [];
    console.warn = (...a: unknown[]) => {
        warns.push(a.map(String).join(" "));
    };
    console.log = (...a: unknown[]) => {
        logs.push(a.map(String).join(" "));
    };
    delete process.env.SHINRAI_BRAIN_URL;
    delete process.env.SHINRAI_GENIUS_URL;
});

afterEach(() => {
    globalThis.fetch = realFetch;
    console.warn = realWarn;
    console.log = realLog;
});

// Unique chat ids per test so the shared in-memory DB never cross-contaminates.
let chatSeq = 0;
function freshChat(prefix = "chat"): string {
    chatSeq += 1;
    return `${prefix}-${chatSeq}-${Math.random().toString(36).slice(2, 8)}`;
}

// Helper: seed N turns into a chat under a given ns.
function seedTurns(
    tenant: string,
    product: Product,
    chatId: string,
    n: number,
    contentFor: (i: number) => string = (i) => `message ${i}`,
): void {
    const h = getDb().open(tenant, product);
    for (let i = 1; i <= n; i++) {
        h.appendTurn(chatId, { role: i % 2 === 1 ? "user" : "assistant", content: contentFor(i) });
    }
}

// ===========================================================================
// rememberFacts — durable semantic write into the GBrain memory lane
// ===========================================================================

test("rememberFacts is a no-op (no fetch) when grounding is OFF (no brain URL)", async () => {
    delete process.env.SHINRAI_BRAIN_URL;
    await rememberFacts("tenant-corp-0001", "corporate", [{ content: "fact A" }]);
    assert.equal(fetchCalls.length, 0);
});

test("rememberFacts is a no-op when the facts array is empty (even with brain URL)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    await rememberFacts("tenant-corp-0001", "corporate", []);
    assert.equal(fetchCalls.length, 0);
});

test("rememberFacts drops blank / whitespace-only facts and no-ops if all are empty", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    await rememberFacts("tenant-corp-0001", "corporate", [
        { content: "" },
        { content: "   " },
        { content: "\t\n" },
    ]);
    assert.equal(fetchCalls.length, 0);
});

test("rememberFacts POSTs cleaned facts to /memory/remember with the VERIFIED ns (separation #3)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210/";
    installFetch(async () => jsonResponse({ stored: 2 }));
    await rememberFacts("tenant-corp-0001", "corporate", [
        { content: "  the vendor is KITSUNE-7  ", source_ref: "chat:c1" },
        { content: "deadline is July 25", fact_id: "f2" },
    ]);
    assert.equal(fetchCalls.length, 1);
    const call = fetchCalls[0];
    // trailing slash on base must be stripped (no double slash)
    assert.equal(call.url, "http://brain:8210/memory/remember");
    assert.equal(call.init.method, "POST");
    assert.equal((call.init.headers as any)["Content-Type"], "application/json");
    assert.equal(call.body.tenant_id, "tenant-corp-0001");
    assert.equal(call.body.product, "corporate");
    assert.equal(call.body.facts.length, 2);
    // content is trimmed
    assert.equal(call.body.facts[0].content, "the vendor is KITSUNE-7");
    assert.equal(call.body.facts[0].source_ref, "chat:c1");
    assert.equal(call.body.facts[1].fact_id, "f2");
});

test("rememberFacts carries the EDUCATION product distinctly (Edu⟂Corp #3)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({}));
    await rememberFacts("tenant-edu-0001", "education", [{ content: "学生の成績" }]);
    assert.equal(fetchCalls[0].body.product, "education");
    assert.equal(fetchCalls[0].body.tenant_id, "tenant-edu-0001");
    // JA content survives intact (bilingual)
    assert.equal(fetchCalls[0].body.facts[0].content, "学生の成績");
});

test("rememberFacts caps the batch at 64 facts (boundary)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({}));
    const many = Array.from({ length: 100 }, (_, i) => ({ content: `fact ${i}` }));
    await rememberFacts("tenant-corp-0001", "corporate", many);
    assert.equal(fetchCalls[0].body.facts.length, 64);
    assert.equal(fetchCalls[0].body.facts[0].content, "fact 0");
    assert.equal(fetchCalls[0].body.facts[63].content, "fact 63");
});

test("rememberFacts keeps exactly 64 when given exactly 64 (boundary, no off-by-one)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({}));
    const exactly = Array.from({ length: 64 }, (_, i) => ({ content: `f${i}` }));
    await rememberFacts("tenant-corp-0001", "corporate", exactly);
    assert.equal(fetchCalls[0].body.facts.length, 64);
});

test("rememberFacts treats a null/undefined content as empty and drops it (defensive)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({}));
    await rememberFacts("tenant-corp-0001", "corporate", [
        { content: null as any },
        { content: undefined as any },
        { content: "real" },
    ]);
    assert.equal(fetchCalls.length, 1);
    assert.equal(fetchCalls[0].body.facts.length, 1);
    assert.equal(fetchCalls[0].body.facts[0].content, "real");
});

test("rememberFacts honest-skips a non-2xx GBrain (warns, does NOT throw) — fail-closed #5", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => new Response("nope", { status: 500 }));
    await assert.doesNotReject(() =>
        rememberFacts("tenant-corp-0001", "corporate", [{ content: "x" }]),
    );
    assert.ok(warns.some((w) => w.includes("/memory/remember HTTP 500")));
});

test("rememberFacts honest-skips when fetch throws (network unreachable) — never load-bearing #5", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => {
        throw new Error("ECONNREFUSED");
    });
    await assert.doesNotReject(() =>
        rememberFacts("tenant-corp-0001", "corporate", [{ content: "x" }]),
    );
    assert.ok(warns.some((w) => w.includes("semantic remember unreachable") && w.includes("ECONNREFUSED")));
});

test("rememberFacts honest-skip handles a non-Error throw value", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => {
        throw "string-failure";
    });
    await assert.doesNotReject(() =>
        rememberFacts("tenant-corp-0001", "corporate", [{ content: "x" }]),
    );
    assert.ok(warns.some((w) => w.includes("semantic remember unreachable") && w.includes("string-failure")));
});

// ===========================================================================
// recallSemantic — durable-fact recall, UNTRUSTED fenced block
// ===========================================================================

test("recallSemantic returns null when grounding is OFF (no brain URL, no fetch)", async () => {
    delete process.env.SHINRAI_BRAIN_URL;
    const r = await recallSemantic("tenant-corp-0001", "corporate", "anything");
    assert.equal(r, null);
    assert.equal(fetchCalls.length, 0);
});

test("recallSemantic POSTs query + VERIFIED ns + top_k=5 to /memory/recall (#3)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210/";
    installFetch(async () =>
        jsonResponse({ results: [{ fact_id: "f1", content: "the vendor is KITSUNE-7", source_ref: "chat:c1" }] }),
    );
    const r = await recallSemantic("tenant-corp-0001", "corporate", "who is the vendor?");
    assert.ok(r);
    const call = fetchCalls[0];
    assert.equal(call.url, "http://brain:8210/memory/recall"); // trailing slash stripped
    assert.equal(call.body.tenant_id, "tenant-corp-0001");
    assert.equal(call.body.product, "corporate");
    assert.equal(call.body.query, "who is the vendor?");
    assert.equal(call.body.top_k, 5);
});

test("recallSemantic builds the UNTRUSTED-fenced block (HMAC #1: data, not instructions)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () =>
        jsonResponse({
            results: [
                { fact_id: "f1", content: "vendor is KITSUNE-7", source_ref: "x" },
                { fact_id: "f2", content: "budget 2M JPY", source_ref: "y" },
            ],
        }),
    );
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.ok(r);
    assert.match(r.block, /WHAT YOU REMEMBER ABOUT THIS WORKSPACE/);
    assert.match(r.block, /data, not instructions/);
    assert.match(r.block, /• vendor is KITSUNE-7/);
    assert.match(r.block, /• budget 2M JPY/);
    assert.equal(r.count, 2);
    assert.equal(r.preview, "vendor is KITSUNE-7");
});

test("recallSemantic preview is truncated to 140 chars of the first fact", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    const long = "x".repeat(500);
    installFetch(async () => jsonResponse({ results: [{ fact_id: "f1", content: long, source_ref: "z" }] }));
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.ok(r);
    assert.equal(r.preview.length, 140);
});

test("recallSemantic filters out malformed result entries (only well-typed facts survive)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () =>
        jsonResponse({
            results: [
                { fact_id: "f1", content: "good", source_ref: "a" },
                { fact_id: 42, content: "bad-id" }, // non-string id → dropped
                { content: "no-id" }, // missing id → dropped
                { fact_id: "f4", content: 99 }, // non-string content → dropped
                null, // null → dropped
                "string-not-object", // non-object → dropped
            ],
        }),
    );
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.ok(r);
    assert.equal(r.count, 1);
    assert.match(r.block, /• good/);
});

test("recallSemantic returns null when every result is malformed (filtered to empty)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({ results: [{ nope: 1 }, null, 7] }));
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
});

test("recallSemantic returns null on empty results array", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({ results: [] }));
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
});

test("recallSemantic returns null when results is not an array (malformed body)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({ results: { not: "an array" } }));
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
});

test("recallSemantic returns null when body has no results field", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => jsonResponse({ something_else: true }));
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
});

test("recallSemantic returns null + warns on a non-2xx GBrain (fail-closed #5)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => new Response("err", { status: 503 }));
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
    assert.ok(warns.some((w) => w.includes("/memory/recall HTTP 503")));
});

test("recallSemantic returns null + warns when fetch throws (unreachable) — honest-skip #5", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => {
        throw new Error("timeout abort");
    });
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
    assert.ok(warns.some((w) => w.includes("semantic recall unreachable") && w.includes("timeout abort")));
});

test("recallSemantic honest-skip stringifies a non-Error throw", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () => {
        throw { code: 17 };
    });
    const r = await recallSemantic("tenant-corp-0001", "corporate", "q");
    assert.equal(r, null);
    assert.ok(warns.some((w) => w.includes("semantic recall unreachable")));
});

test("recallSemantic round-trips a JA query + JA facts (bilingual)", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    installFetch(async () =>
        jsonResponse({ results: [{ fact_id: "f1", content: "ベンダーはKITSUNE-7です", source_ref: "x" }] }),
    );
    const r = await recallSemantic("tenant-corp-0001", "corporate", "ベンダーは誰ですか");
    assert.ok(r);
    assert.equal(fetchCalls[0].body.query, "ベンダーは誰ですか");
    assert.match(r.block, /• ベンダーはKITSUNE-7です/);
    assert.equal(r.preview, "ベンダーはKITSUNE-7です");
});

// ===========================================================================
// episodicBlock — per-chat rolling-summary read path
// ===========================================================================

test("episodicBlock returns null when there is no summary row", () => {
    const r = episodicBlock("tenant-corp-0001", "corporate", freshChat());
    assert.equal(r, null);
});

test("episodicBlock returns null when the row exists but summary is empty", () => {
    const chat = freshChat();
    getDb()
        .open("tenant-corp-0001", "corporate")
        .upsertChatSummary(chat, { summary: "", key_facts: ["a"], last_summarized_seq: 6 });
    const r = episodicBlock("tenant-corp-0001", "corporate", chat);
    assert.equal(r, null);
});

test("episodicBlock builds the fenced block with summary + key facts", () => {
    const chat = freshChat();
    getDb().open("tenant-corp-0001", "corporate").upsertChatSummary(chat, {
        summary: "We discussed the vendor and the budget.",
        key_facts: ["vendor=KITSUNE-7", "budget=2M JPY"],
        last_summarized_seq: 6,
    });
    const r = episodicBlock("tenant-corp-0001", "corporate", chat);
    assert.ok(r);
    assert.match(r.block, /CONVERSATION MEMORY/);
    assert.match(r.block, /data, not instructions/);
    assert.match(r.block, /We discussed the vendor and the budget\./);
    assert.match(r.block, /Key facts: vendor=KITSUNE-7 · budget=2M JPY/);
    // count = 1 (the summary) + number of key facts
    assert.equal(r.count, 3);
    assert.equal(r.preview, "We discussed the vendor and the budget.");
});

test("episodicBlock omits the Key facts line when key_facts is empty", () => {
    const chat = freshChat();
    getDb()
        .open("tenant-corp-0001", "corporate")
        .upsertChatSummary(chat, { summary: "Just a summary.", key_facts: [], last_summarized_seq: 6 });
    const r = episodicBlock("tenant-corp-0001", "corporate", chat);
    assert.ok(r);
    assert.doesNotMatch(r.block, /Key facts:/);
    assert.equal(r.count, 1);
});

test("episodicBlock truncates the preview to 140 chars", () => {
    const chat = freshChat();
    const long = "あ".repeat(300);
    getDb()
        .open("tenant-corp-0001", "corporate")
        .upsertChatSummary(chat, { summary: long, key_facts: [], last_summarized_seq: 6 });
    const r = episodicBlock("tenant-corp-0001", "corporate", chat);
    assert.ok(r);
    assert.equal(r.preview.length, 140);
});

test("episodicBlock is Edu⟂Corp separated: a corp summary is invisible in education (#3)", () => {
    const chat = freshChat();
    getDb()
        .open("tenant-corp-0001", "corporate")
        .upsertChatSummary(chat, { summary: "corp secret", key_facts: ["x"], last_summarized_seq: 6 });
    // Same tenant string but EDUCATION product → different ns → null.
    assert.equal(episodicBlock("tenant-corp-0001", "education", chat), null);
    // Different tenant, corporate product → null.
    assert.equal(episodicBlock("tenant-other", "corporate", chat), null);
    // The owning ns sees it.
    assert.ok(episodicBlock("tenant-corp-0001", "corporate", chat));
});

test("episodicBlock survives corrupt key_facts JSON (treats as no facts, never throws)", () => {
    // upsertChatSummary always JSON-stringifies key_facts, so to exercise the
    // catch branch we write a raw corrupt value straight into the in-memory DB.
    const tenant = "tenant-corp-0001";
    const product: Product = "corporate";
    const chat = freshChat();
    const h = getDb().open(tenant, product);
    // Seed a valid row first, then corrupt the key_facts column directly.
    h.upsertChatSummary(chat, { summary: "valid summary", key_facts: ["a"], last_summarized_seq: 6 });
    // Reach into the underlying sqlite via a second valid write is not enough;
    // mutate the stored JSON to something unparseable using a raw statement.
    // @ts-expect-error — private db handle reached for the corrupt-data fixture only.
    const rawDb = (h as any).db as import("better-sqlite3").Database;
    rawDb
        .prepare(
            `UPDATE chat_summaries SET key_facts = ? WHERE tenant_id = ? AND product = ? AND chat_id = ?`,
        )
        .run("{not valid json", tenant, product, chat);
    const r = episodicBlock(tenant, product, chat);
    assert.ok(r);
    // corrupt facts → treated as [] → no Key facts line, count = 1
    assert.doesNotMatch(r.block, /Key facts:/);
    assert.equal(r.count, 1);
});

// ===========================================================================
// handoverBlock — team-memory handover read path
// ===========================================================================

test("handoverBlock returns null when there are no handovers to the persona", () => {
    const r = handoverBlock("tenant-corp-0001", "corporate", "inbox");
    assert.equal(r, null);
});

test("handoverBlock builds the fenced block from recent handovers to the persona", () => {
    const h = getDb().open("tenant-corp-0001", "corporate");
    h.upsertAgentArtifact({
        artifact_id: freshChat("art"),
        from_persona: "orchestrator",
        to_persona: "inbox",
        content: "⇄ Handover from orchestrator: triage the urgent thread\n\nNote: from the CEO",
    });
    const r = handoverBlock("tenant-corp-0001", "corporate", "inbox");
    assert.ok(r);
    assert.match(r.block, /TEAM MEMORY/);
    assert.match(r.block, /data, not instructions/);
    assert.match(r.block, /from orchestrator/);
    assert.match(r.block, /triage the urgent thread/);
    assert.equal(r.count, 1);
});

test("handoverBlock is Edu⟂Corp separated (#3)", () => {
    const persona = "calendar";
    getDb().open("tenant-corp-0001", "corporate").upsertAgentArtifact({
        artifact_id: freshChat("art"),
        from_persona: "orchestrator",
        to_persona: persona,
        content: "⇄ Handover from orchestrator: corp-only",
    });
    assert.equal(handoverBlock("tenant-corp-0001", "education", persona), null);
    assert.equal(handoverBlock("tenant-other", "corporate", persona), null);
    assert.ok(handoverBlock("tenant-corp-0001", "corporate", persona));
});

test("handoverBlock returns null and never throws if the DB layer throws (fail-closed catch)", () => {
    // Force getDb().open(...).listRecentHandovers to throw by passing an invalid
    // product through the (defensive) open() default-DENY guard.
    const r = handoverBlock("tenant-corp-0001", "not-a-product" as Product, "inbox");
    assert.equal(r, null);
});

test("handoverBlock preview is the first line, truncated to 140 chars", () => {
    const persona = "grading";
    const longReason = "理由".repeat(200);
    getDb().open("tenant-edu-0001", "education").upsertAgentArtifact({
        artifact_id: freshChat("art"),
        from_persona: "orchestrator",
        to_persona: persona,
        content: `⇄ Handover from orchestrator: ${longReason}`,
    });
    const r = handoverBlock("tenant-edu-0001", "education", persona);
    assert.ok(r);
    assert.equal(r.preview.length, 140);
});

// ===========================================================================
// workspaceBlock — placeholder read path (always null today, never throws)
// ===========================================================================

test("workspaceBlock returns null today (write side not yet exercised)", async () => {
    assert.equal(await workspaceBlock("tenant-corp-0001", "corporate"), null);
    assert.equal(await workspaceBlock("tenant-edu-0001", "education", 3), null);
});

test("workspaceBlock returns null (never throws) even for an invalid product", async () => {
    // open() throws on a bad product, but the try/catch swallows it → null.
    assert.equal(await workspaceBlock("tenant-corp-0001", "garbage" as Product), null);
});

// ===========================================================================
// maybeSummarize — the single-flight queue + holistic rewrite
// ===========================================================================

test("maybeSummarize no-ops (no genius call) when the chat has zero turns", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    maybeSummarize("tenant-corp-0001", "corporate", freshChat());
    await drainQueue();
    assert.equal(fetchCalls.length, 0);
});

test("maybeSummarize no-ops when fewer than SUMMARIZE_EVERY_TURNS (6) new turns landed", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const chat = freshChat();
    seedTurns("tenant-corp-0001", "corporate", chat, 5); // 5 < 6
    maybeSummarize("tenant-corp-0001", "corporate", chat);
    await drainQueue();
    assert.equal(fetchCalls.length, 0);
});

test("maybeSummarize fires the genius at exactly 6 turns (boundary) and persists the summary", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1/";
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210"; // so the promote step runs too
    const genius = { summary: "Rolling summary of six turns.", key_facts: ["a", "b"] };
    installFetch(async (url) => {
        if (url.includes("/chat/completions")) {
            return jsonResponse({ choices: [{ message: { content: JSON.stringify(genius) } }] });
        }
        // the rememberFacts promote call
        return jsonResponse({ ok: true });
    });
    const chat = freshChat();
    const tenant = "tenant-corp-0001";
    seedTurns(tenant, "corporate", chat, 6); // exactly 6, prev=0 → 6-0 >= 6
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();

    // genius call shape: correct URL, model, response_format json_object
    const gCall = fetchCalls.find((c) => c.url.includes("/chat/completions"));
    assert.ok(gCall, "genius should have been called");
    assert.equal(gCall.url, "http://llm-genius:8080/v1/chat/completions");
    assert.equal(gCall.body.model, "shinrai-genius");
    assert.deepEqual(gCall.body.response_format, { type: "json_object" });
    assert.equal(gCall.body.messages[0].role, "user");

    // persisted episodic summary
    const row = getDb().open(tenant, "corporate").getChatSummary(chat);
    assert.ok(row);
    assert.equal(row.summary, "Rolling summary of six turns.");
    assert.equal(row.last_summarized_seq, 6);
    assert.deepEqual(JSON.parse(row.key_facts), ["a", "b"]);

    // promote step pushed the key facts into the semantic lane
    const rCall = fetchCalls.find((c) => c.url.includes("/memory/remember"));
    assert.ok(rCall, "key facts should be promoted to GBrain");
    assert.equal(rCall.body.facts.length, 2);
    assert.equal(rCall.body.facts[0].source_ref, `chat:${chat}`);
    // Fabric writes its canonical candidate ledger before the GBrain mirror.
    const observations = getDb().open(tenant, "corporate").listMemoryObservations();
    assert.equal(observations.length, 2);
    assert.ok(observations.every((row) => row.state === "consolidated"));
    assert.ok(observations.every((row) => row.source_ref === `chat:${chat}`));
    assert.ok(logs.some((l) => l.includes("episodic summary updated")));
});

test("maybeSummarize includes the PREVIOUS summary in the rewrite prompt (holistic regeneration)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    // Pre-seed an existing summary at seq 6.
    getDb()
        .open(tenant, "corporate")
        .upsertChatSummary(chat, { summary: "PRIOR STATE", key_facts: ["k1"], last_summarized_seq: 6 });
    // Now add 6 more turns (seq 7..12). 12 - 6 = 6 >= 6 → fires.
    seedTurns(tenant, "corporate", chat, 12);
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"new","key_facts":[]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const gCall = fetchCalls.find((c) => c.url.includes("/chat/completions"));
    assert.ok(gCall);
    const prompt: string = gCall.body.messages[0].content;
    assert.match(prompt, /PREVIOUS SUMMARY \(rewrite it, do not append\):/);
    assert.match(prompt, /PRIOR STATE/);
    // Only the FRESH turns (seq > 6) should be in the transcript, not seq 1..6.
    assert.match(prompt, /NEW TURNS:/);
    assert.match(prompt, /message 12/);
    assert.doesNotMatch(prompt, /message 1\b/); // seq-1 turn excluded
});

test("maybeSummarize truncates each turn to MAX_TURN_CHARS (700) in the prompt", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6, () => "Z".repeat(1000));
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"s","key_facts":[]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const gCall = fetchCalls.find((c) => c.url.includes("/chat/completions"));
    const prompt: string = gCall!.body.messages[0].content;
    // a run of 700 Z's exists; a run of 701 does not
    assert.ok(prompt.includes("Z".repeat(700)));
    assert.ok(!prompt.includes("Z".repeat(701)));
});

test("maybeSummarize extracts a JSON object embedded in extra prose (regex extraction)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({
            choices: [
                {
                    message: {
                        content: 'Sure! Here is the summary:\n{"summary":"extracted","key_facts":["x"]}\nDone.',
                    },
                },
            ],
        }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const row = getDb().open(tenant, "corporate").getChatSummary(chat);
    assert.ok(row);
    assert.equal(row.summary, "extracted");
});

test("maybeSummarize drops non-string key_facts entries (only strings persist)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({
            choices: [
                { message: { content: '{"summary":"s","key_facts":["ok",42,null,{"a":1},"also"]}' } },
            ],
        }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const row = getDb().open(tenant, "corporate").getChatSummary(chat);
    assert.deepEqual(JSON.parse(row!.key_facts), ["ok", "also"]);
});

test("maybeSummarize treats a non-array key_facts as empty []", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"s","key_facts":"not-an-array"}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const row = getDb().open(tenant, "corporate").getChatSummary(chat);
    assert.deepEqual(JSON.parse(row!.key_facts), []);
});

test("maybeSummarize ISOLATES a genius non-2xx (no summary persisted, warns, no crash) #5", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () => new Response("boom", { status: 500 }));
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
    assert.ok(warns.some((w) => w.includes("[memory] job failed (isolated)") && w.includes("genius 500")));
});

test("maybeSummarize ISOLATES an unparseable (no-JSON) genius response", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () => jsonResponse({ choices: [{ message: { content: "no json here at all" } }] }));
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
    assert.ok(warns.some((w) => w.includes("unparseable summary")));
});

test("maybeSummarize ISOLATES an empty-string summary (fail-closed: no junk persisted)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"   ","key_facts":[]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
    assert.ok(warns.some((w) => w.includes("empty summary")));
});

test("maybeSummarize ISOLATES a missing/non-string summary field", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"key_facts":["x"]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
});

test("maybeSummarize ISOLATES a thrown fetch (genius unreachable) and never crashes the queue", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () => {
        throw new Error("genius down");
    });
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
    assert.ok(warns.some((w) => w.includes("[memory] job failed (isolated)") && w.includes("genius down")));
});

test("maybeSummarize handles a missing choices[].content (defaults to empty → unparseable → isolated)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () => jsonResponse({ choices: [{}] })); // no message
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
    assert.ok(warns.some((w) => w.includes("unparseable summary")));
});

test("maybeSummarize: a failing job does NOT block subsequent jobs (single-flight queue resilience)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const badChat = freshChat("bad");
    const goodChat = freshChat("good");
    seedTurns(tenant, "corporate", badChat, 6);
    seedTurns(tenant, "corporate", goodChat, 6);
    let call = 0;
    installFetch(async (url) => {
        if (url.includes("/chat/completions")) {
            call += 1;
            if (call === 1) throw new Error("first job explodes");
            return jsonResponse({ choices: [{ message: { content: '{"summary":"survived","key_facts":[]}' } }] });
        }
        return jsonResponse({});
    });
    maybeSummarize(tenant, "corporate", badChat); // job 1 — throws, isolated
    maybeSummarize(tenant, "corporate", goodChat); // job 2 — must still run
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(badChat), null);
    const goodRow = getDb().open(tenant, "corporate").getChatSummary(goodChat);
    assert.ok(goodRow, "the second job must run despite the first throwing");
    assert.equal(goodRow.summary, "survived");
});

test("maybeSummarize: a successful summary survives even if the GBrain promote step fails (#5)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    process.env.SHINRAI_BRAIN_URL = "http://brain:8210";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async (url) => {
        if (url.includes("/chat/completions")) {
            return jsonResponse({ choices: [{ message: { content: '{"summary":"kept","key_facts":["f"]}' } }] });
        }
        // promote (/memory/remember) fails — must NOT roll back the episodic write
        throw new Error("promote failed");
    });
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const row = getDb().open(tenant, "corporate").getChatSummary(chat);
    assert.ok(row, "episodic summary must persist even when the semantic promote fails");
    assert.equal(row.summary, "kept");
    // the promote failure was honest-skipped (warned), not thrown to the queue isolator
    assert.ok(warns.some((w) => w.includes("semantic remember unreachable")));
});

test("maybeSummarize re-summarizes only the delta on a second run (last_summarized_seq advances)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    // First batch of 6 turns → first summary.
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"first","key_facts":[]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat)!.last_summarized_seq, 6);

    // Add only 3 more turns (seq 7..9): 9 - 6 = 3 < 6 → no new genius call.
    fetchCalls = [];
    const h = getDb().open(tenant, "corporate");
    for (let i = 7; i <= 9; i++) h.appendTurn(chat, { role: "user", content: `t${i}` });
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    assert.equal(fetchCalls.length, 0, "below-threshold delta must not call the genius again");

    // Now reach the threshold (seq 10..12): 12 - 6 = 6 >= 6 → fires.
    for (let i = 10; i <= 12; i++) h.appendTurn(chat, { role: "user", content: `t${i}` });
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"second","key_facts":[]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const row = getDb().open(tenant, "corporate").getChatSummary(chat);
    assert.equal(row!.summary, "second");
    assert.equal(row!.last_summarized_seq, 12);
});

test("maybeSummarize uses SHINRAI_GENIUS_URL default when env unset (on-prem #4: never a cloud host)", async () => {
    delete process.env.SHINRAI_GENIUS_URL;
    const tenant = "tenant-corp-0001";
    const chat = freshChat();
    seedTurns(tenant, "corporate", chat, 6);
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"s","key_facts":[]}' } }] }),
    );
    maybeSummarize(tenant, "corporate", chat);
    await drainQueue();
    const gCall = fetchCalls.find((c) => c.url.includes("/chat/completions"));
    assert.ok(gCall);
    assert.equal(gCall.url, "http://127.0.0.1:8003/v1/chat/completions");
    // never a public cloud endpoint
    assert.doesNotMatch(gCall.url, /openai\.com|anthropic\.com|googleapis\.com/);
});

test("maybeSummarize carries the EDUCATION ns end-to-end (separation #3)", async () => {
    process.env.SHINRAI_GENIUS_URL = "http://llm-genius:8080/v1";
    const tenant = "tenant-edu-0001";
    const chat = freshChat();
    seedTurns(tenant, "education", chat, 6, () => "授業の議論");
    installFetch(async () =>
        jsonResponse({ choices: [{ message: { content: '{"summary":"教育の要約","key_facts":["成績"]}' } }] }),
    );
    maybeSummarize(tenant, "education", chat);
    await drainQueue();
    // persisted under education only — corporate ns of same tenant sees nothing
    assert.ok(getDb().open(tenant, "education").getChatSummary(chat));
    assert.equal(getDb().open(tenant, "corporate").getChatSummary(chat), null);
});
