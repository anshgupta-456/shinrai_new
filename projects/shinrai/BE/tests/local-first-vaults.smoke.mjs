/**
 * local-first-vaults.smoke.mjs — Google/IMAP/GitHub encrypted vaults on catalog.db.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
    listLocalGoogleAccountNamespaces,
    listLocalImapAccountNamespaces,
    openCredentialStore,
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
} from "../src/lib/localFirst/index.ts";
import { encryptSecret, decryptSecret } from "../src/lib/google/tokenStore.ts";

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-vaults-"));
const SECRET = "local-first-vaults-test-secret-32chars!!";
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
    MOAT: process.env.SHINRAI_MOAT_SECRET,
};
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
process.env.SHINRAI_MOAT_SECRET = SECRET;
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

console.log("local-first-vaults.smoke");

await check("google vault encrypt round-trip on catalog", () => {
    const store = openCredentialStore("tenant-a", "corporate");
    const blob = encryptSecret("refresh-token-plaintext");
    store.upsertGoogleAccount({
        email: "a@corp.example",
        encrypted_refresh: blob,
        scopes: "mail",
    });
    const row = store.getGoogleAccount();
    assert.equal(row?.email, "a@corp.example");
    assert.equal(decryptSecret(row.encrypted_refresh), "refresh-token-plaintext");
    assert.equal(row?.tenant_id, "tenant-a");
    store.close?.();
});

await check("imap vault + sync_state", () => {
    resetLocalChatStoreCacheForTests();
    const store = openLocalChatStore("tenant-a", "corporate");
    store.upsertImapAccount({
        address: "a@corp.example",
        imap_host: "imap.example",
        imap_port: 993,
        imap_secure: 1,
        smtp_host: "smtp.example",
        smtp_port: 465,
        smtp_secure: 1,
        username: "a@corp.example",
        encrypted_password: encryptSecret("pw"),
    });
    store.setImapSyncState(JSON.stringify({ last_uid: 9 }));
    assert.equal(JSON.parse(store.getImapAccount().sync_state).last_uid, 9);
    store.close();
});

await check("edu wall on google vault", () => {
    resetLocalChatStoreCacheForTests();
    const edu = openCredentialStore("tenant-a", "education");
    assert.equal(edu.getGoogleAccount(), null);
    edu.close?.();
});

await check("namespace discovery lists google + imap", () => {
    resetLocalChatStoreCacheForTests();
    const google = listLocalGoogleAccountNamespaces();
    const imap = listLocalImapAccountNamespaces();
    assert.ok(google.some((n) => n.tenant_id === "tenant-a" && n.product === "corporate"));
    assert.ok(imap.some((n) => n.tenant_id === "tenant-a" && n.product === "corporate"));
});

await check("delete google clears vault", () => {
    resetLocalChatStoreCacheForTests();
    const store = openCredentialStore("tenant-a", "corporate");
    assert.equal(store.deleteGoogleAccount(), 1);
    assert.equal(store.getGoogleAccount(), null);
    store.close?.();
});

resetLocalChatStoreCacheForTests();
if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;
if (prev.MOAT === undefined) delete process.env.SHINRAI_MOAT_SECRET;
else process.env.SHINRAI_MOAT_SECRET = prev.MOAT;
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
