/**
 * local-first-history.smoke.mjs — B4 wedge: catalog → conversation_history builder.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
    buildConversationHistory,
    openLocalChatStore,
    priorTurnsForHistory,
} from "../src/lib/localFirst/index.ts";

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("local-first-history.smoke");

await check("empty → []", () => {
    assert.deepEqual(buildConversationHistory([]), []);
    assert.deepEqual(priorTurnsForHistory([]), []);
});

await check("skips empty / unknown roles", () => {
    const h = buildConversationHistory([
        { role: "system", content: "nope" },
        { role: "user", content: "  " },
        { role: "user", content: "hi" },
        { role: "assistant", content: "hello" },
    ]);
    assert.deepEqual(h, [
        { role: "user", content: "hi" },
        { role: "assistant", content: "hello" },
    ]);
});

await check("maxTurns keeps the tail", () => {
    const turns = [];
    for (let i = 0; i < 10; i++) {
        turns.push({ role: i % 2 === 0 ? "user" : "assistant", content: `m${i}` });
    }
    const h = buildConversationHistory(turns, { maxTurns: 4 });
    assert.equal(h.length, 4);
    assert.equal(h[0].content, "m6");
    assert.equal(h[3].content, "m9");
});

await check("priorTurnsForHistory drops current user", () => {
    const all = [
        { role: "user", content: "a" },
        { role: "assistant", content: "b" },
        { role: "user", content: "c-current" },
    ];
    const prior = priorTurnsForHistory(all);
    assert.equal(prior.length, 2);
    const hist = buildConversationHistory(prior);
    assert.deepEqual(hist, [
        { role: "user", content: "a" },
        { role: "assistant", content: "b" },
    ]);
});

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-hist-"));
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;

await check("catalog turns → history window for runtime body", () => {
    const store = openLocalChatStore("t-hist", "corporate");
    store.upsertChat({ chat_id: "h1", title: "hist" });
    store.appendTurn("h1", { role: "user", content: "first" });
    store.appendTurn("h1", { role: "assistant", content: "ack first" });
    store.appendTurn("h1", { role: "user", content: "second" }); // current
    const all = store.listTurns("h1");
    assert.equal(all.length, 3);
    const history = buildConversationHistory(priorTurnsForHistory(all));
    assert.deepEqual(history, [
        { role: "user", content: "first" },
        { role: "assistant", content: "ack first" },
    ]);
    // Shape matches Hermes conversation_history entries
    for (const m of history) {
        assert.ok(m.role === "user" || m.role === "assistant");
        assert.equal(typeof m.content, "string");
        assert.ok(!("thinking" in m));
    }
    store.close();
});

delete process.env.SHINRAI_LOCAL_FIRST;
delete process.env.SHINRAI_DATA_ROOT;
try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failures) {
    console.error(`local-first-history.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("local-first-history.smoke: ALL GREEN");
