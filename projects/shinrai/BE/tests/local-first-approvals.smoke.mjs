/**
 * local-first-approvals.smoke.mjs — hermetic moat drafts on catalog.db.
 * insert → claim CAS → resolve; replay claim fails; edu wall; token never required for list meta.
 */
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
    workspaceIdFor,
} from "../src/lib/localFirst/index.ts";

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-approvals-"));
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

function draftId() {
    return "draft_" + crypto.randomBytes(16).toString("hex");
}

console.log("local-first-approvals.smoke");

await check("insert + list pending (token present in store)", () => {
    const store = openLocalChatStore("tenant-a", "corporate");
    const id = draftId();
    store.insertDraft({
        draft_id: id,
        action_kind: "email_send_new_draft",
        token: "payload.sig",
        title: "Send",
        summary: "note",
        expires_at: new Date(Date.now() + 600_000).toISOString(),
    });
    const row = store.getDraft(id);
    assert.equal(row?.status, "pending");
    assert.equal(row?.tenant_id, "tenant-a");
    assert.equal(row?.token, "payload.sig");
    assert.equal(store.listDrafts("pending").length, 1);
    store.close();
});

await check("claim is one-shot; replay fails", () => {
    resetLocalChatStoreCacheForTests();
    const store = openLocalChatStore("tenant-a", "corporate");
    const id = store.listDrafts("pending")[0].draft_id;
    assert.equal(store.claimDraft(id), true);
    assert.equal(store.getDraft(id)?.status, "approving");
    assert.equal(store.claimDraft(id), false);
    store.releaseClaim(id);
    assert.equal(store.getDraft(id)?.status, "pending");
    assert.equal(store.claimDraft(id), true);
    store.resolveDraft(id, "approved");
    assert.equal(store.getDraft(id)?.status, "approved");
    store.close();
});

await check("edu cannot see corp drafts", () => {
    resetLocalChatStoreCacheForTests();
    const edu = openLocalChatStore("tenant-a", "education");
    assert.equal(edu.listDrafts().length, 0);
    edu.close();
});

await check("catalog.db under workspace", () => {
    const catalog = path.join(
        tmpRoot,
        "workspaces",
        workspaceIdFor("tenant-a", "corporate"),
        "catalog.db",
    );
    assert.ok(fs.existsSync(catalog));
});

resetLocalChatStoreCacheForTests();
if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;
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
