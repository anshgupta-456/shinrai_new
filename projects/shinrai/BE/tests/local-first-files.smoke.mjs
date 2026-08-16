/**
 * local-first-files.smoke.mjs — files catalog on catalog.db + local CA bytes.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";

import {
    localDeleteDocument,
    localDocumentText,
    localFileBytes,
    openLocalChatStore,
    putBlob,
    resetLocalChatStoreCacheForTests,
    workspaceIdFor,
} from "../src/lib/localFirst/index.ts";
import { openIndexDb, wakatiStub } from "../src/lib/localFirst/indexDb.ts";
import { ensureWorkspace } from "../src/lib/localFirst/workspace.ts";

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-files-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
};
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
resetLocalChatStoreCacheForTests();

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("local-first-files.smoke");

check("files metadata lands on catalog.db (not Core)", () => {
    const store = openLocalChatStore("tenant-a", "corporate");
    const bytes = Buffer.from("hello local-first file");
    const ws = ensureWorkspace("tenant-a", "corporate");
    const blob = putBlob(ws.blobs, bytes);
    const file = store.insertFile({
        file_id: "file_abc123",
        name: "terms.txt",
        kind: "doc",
        size_bytes: bytes.length,
        meta: JSON.stringify({
            local_first: true,
            blob_hash: blob.hash,
            blob_ext: ".txt",
        }),
    });
    assert.equal(file.file_id, "file_abc123");
    assert.equal(file.tenant_id, "tenant-a");
    assert.equal(file.product, "corporate");
    assert.equal(store.listFiles().length, 1);
    assert.equal(store.searchFiles("terms").length, 1);
    assert.equal(store.searchFiles("nope").length, 0);

    const cat = new Database(ws.catalog, { readonly: true });
    const ver = cat.prepare(`SELECT value FROM schema_meta WHERE key = 'catalog_version'`).get();
    assert.ok(Number(ver.value) >= 5, `catalog_version=${ver.value}`);
    const n = cat.prepare(`SELECT COUNT(*) AS n FROM files`).get();
    assert.equal(n.n, 1);
    cat.close();

    const resolved = localFileBytes("tenant-a", "corporate", file);
    assert.ok(resolved);
    assert.equal(resolved.ext, ".txt");
    assert.equal(resolved.bytes.toString("utf8"), "hello local-first file");
    store.close();
});

check("edu wall — separate workspace, no corp file leak", () => {
    resetLocalChatStoreCacheForTests();
    const edu = openLocalChatStore("tenant-a", "education");
    assert.equal(edu.getFile("file_abc123"), null);
    assert.equal(edu.listFiles().length, 0);
    assert.notEqual(workspaceIdFor("tenant-a", "corporate"), workspaceIdFor("tenant-a", "education"));
    edu.close();
});

check("local document text + delete un-index", () => {
    resetLocalChatStoreCacheForTests();
    const docId = "file_doctext1";
    const ws = ensureWorkspace("tenant-a", "corporate");
    const db = openIndexDb(ws.index);
    const content = "Rent is due on the 25th.";
    const info = db
        .prepare(
            `INSERT INTO chunks(chunk_id, doc_id, doc_version, chunk_index, content,
              primary_content, wakati, char_start, char_end, page_start, page_end, bbox_json, embed_state)
             VALUES (?, ?, 1, 0, ?, ?, ?, 0, ?, 0, 0, NULL, 'pending')`,
        )
        .run(`chk_${docId}`, docId, content, content, wakatiStub(content), content.length);
    db.prepare(`INSERT INTO chunks_fts(rowid, wakati) VALUES (?, ?)`).run(
        info.lastInsertRowid,
        wakatiStub(content),
    );
    db.close();

    assert.equal(localDocumentText("tenant-a", "corporate", docId), content);
    localDeleteDocument("tenant-a", "corporate", docId);
    assert.equal(localDocumentText("tenant-a", "corporate", docId), "");

    const store = openLocalChatStore("tenant-a", "corporate");
    store.insertFile({
        file_id: docId,
        name: "lease.md",
        kind: "doc",
        size_bytes: 10,
        meta: "{}",
    });
    assert.equal(store.deleteFile(docId), 1);
    assert.equal(store.getFile(docId), null);
    store.close();
});

for (const [k, v] of Object.entries(prev)) {
    if (v === undefined) delete process.env[k === "LOCAL" ? "SHINRAI_LOCAL_FIRST" : "SHINRAI_DATA_ROOT"];
    else process.env[k === "LOCAL" ? "SHINRAI_LOCAL_FIRST" : "SHINRAI_DATA_ROOT"] = v;
}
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
