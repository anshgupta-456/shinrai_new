/**
 * local-first-gbrain-retire.smoke.mjs — semantic memory on catalog; no GBrain HTTP.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";

import {
    brainAvailable,
    brainBaseUrl,
    index,
    listMemory,
    listMemoryFacts,
    recall,
    remember,
} from "../src/lib/gbrainClient.ts";
import { resetLocalChatStoreCacheForTests } from "../src/lib/localFirst/index.ts";
import { ensureWorkspace } from "../src/lib/localFirst/workspace.ts";

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-gbrain-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
    BRAIN: process.env.SHINRAI_BRAIN_URL,
};
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
process.env.SHINRAI_BRAIN_URL = "http://127.0.0.1:9"; // would fail if dialed
resetLocalChatStoreCacheForTests();

let hits = 0;
const fake = http.createServer((_req, res) => {
    hits += 1;
    res.writeHead(500);
    res.end("gbrain must not be dialed");
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const { port } = fake.address();
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${port}`;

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

console.log("local-first-gbrain-retire.smoke");

await check("brainBaseUrl null + brainAvailable true under local-first", () => {
    assert.equal(brainBaseUrl("corporate"), null);
    assert.equal(brainAvailable("corporate"), true);
});

await check("remember + recall + list on catalog (zero GBrain hits)", async () => {
    hits = 0;
    await remember("tenant-a", "corporate", [
        { content: "Codename is HOSHIZORA", source_ref: "chat:1" },
        { content: "Prefers JA keigo", fact_id: "fact_pref_ja" },
    ]);
    const found = await recall("tenant-a", "corporate", "codename", 5);
    assert.ok(found && found.length >= 1);
    assert.ok(found.some((f) => f.content.includes("HOSHIZORA")));
    const listed = await listMemoryFacts("tenant-a", "corporate", 10);
    assert.ok(listed && listed.length >= 2);
    const proxy = await listMemory("tenant-a", "corporate", 10);
    assert.equal(proxy.ok, true);
    assert.ok(Array.isArray(proxy.body.facts));
    assert.equal(hits, 0);

    const ws = ensureWorkspace("tenant-a", "corporate");
    const cat = new Database(ws.catalog, { readonly: true });
    assert.ok(Number(cat.prepare(`SELECT value FROM schema_meta WHERE key='catalog_version'`).get().value) >= 7);
    assert.equal(cat.prepare(`SELECT COUNT(*) AS n FROM memory_facts`).get().n, 2);
    cat.close();
});

await check("index is no-op local (no HTTP)", async () => {
    hits = 0;
    const r = await index("tenant-a", "corporate", {
        document_id: "file_x",
        title: "x",
        chunks: [{ content: "hi" }],
    });
    assert.deepEqual(r, { ok: true, chunks_indexed: 0 });
    assert.equal(hits, 0);
});

await check("edu wall on memory facts", async () => {
    resetLocalChatStoreCacheForTests();
    const edu = await recall("tenant-a", "education", "HOSHIZORA", 5);
    assert.ok(edu === null || edu.length === 0 || !edu.some((f) => f.content.includes("HOSHIZORA")));
    // education workspace starts empty
    const listed = await listMemoryFacts("tenant-a", "education", 10);
    assert.ok(listed === null || listed.length === 0);
});

fake.close();
if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;
if (prev.BRAIN === undefined) delete process.env.SHINRAI_BRAIN_URL;
else process.env.SHINRAI_BRAIN_URL = prev.BRAIN;
resetLocalChatStoreCacheForTests();
try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failures) {
    console.error(`FAIL ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
