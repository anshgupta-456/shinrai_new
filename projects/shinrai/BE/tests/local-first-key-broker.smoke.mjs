/**
 * local-first-key-broker.smoke.mjs — desktop keyBroker → Core F11 inject.
 *
 * Creates a stage1 workspace (device DPAPI/plain + wrapped WDK), brokers Core
 * env (moat + cred only), applies it, proves Core encrypt/sign work and that
 * the broker never returns raw WDK.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { CRED_ENC_KEY_ENV, isCredentialKeySplit } from "../src/lib/cryptoKeys.ts";
import { encryptSecret, decryptSecret } from "../src/lib/google/tokenStore.ts";
import {
    APPROVAL_ACTION_KINDS,
    moatSecret,
    signApprovalToken,
    verifyApprovalToken,
} from "../src/lib/moat.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const desktopRoot = path.join(__dirname, "../../desktop");

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-broker-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
    MOAT: process.env.SHINRAI_MOAT_SECRET,
    CRED: process.env[CRED_ENC_KEY_ENV],
    PLAIN: process.env.SHINRAI_DEVICE_KEY_PLAIN,
};

process.env.SHINRAI_DATA_ROOT = tmpRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";
delete process.env.SHINRAI_MOAT_SECRET;
delete process.env[CRED_ENC_KEY_ENV];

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

function restore() {
    for (const [k, v] of Object.entries({
        SHINRAI_LOCAL_FIRST: prev.LOCAL,
        SHINRAI_DATA_ROOT: prev.ROOT,
        SHINRAI_MOAT_SECRET: prev.MOAT,
        [CRED_ENC_KEY_ENV]: prev.CRED,
        SHINRAI_DEVICE_KEY_PLAIN: prev.PLAIN,
    })) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
}

console.log("local-first-key-broker.smoke");

const { createWorkspace } = await import(
    pathToFileURL(path.join(desktopRoot, "stage1/src/workspace.js")).href
);
const { brokerCoreEnvFromWorkspace, hasCoreKeyEnv } = await import(
    pathToFileURL(path.join(desktopRoot, "stage7/src/keyBroker.js")).href
);

const created = createWorkspace({
    name: "Broker smoke",
    product: "corporate",
    env: process.env,
});
// Drop in-memory WDK from create return — broker must re-unwrap from disk.
created.wdk.fill(0);

const brokered = brokerCoreEnvFromWorkspace(created.id, {
    env: process.env,
    baseEnv: { PATH: process.env.PATH || "" },
});

check("broker returns Core key env without WDK", () => {
    assert.equal(hasCoreKeyEnv(brokered.env), true);
    assert.equal(brokered.env.SHINRAI_LOCAL_FIRST, "1");
    assert.equal(brokered.env.SHINRAI_MOAT_MINT_EXTERNAL, "1");
    assert.equal(brokered.env.SHINRAI_DATA_ROOT, tmpRoot);
    assert.equal("wdk" in brokered, false);
    assert.equal(brokered.env.SHINRAI_WDK, undefined);
    assert.equal(brokered.env.SHINRAI_WDK_HEX, undefined);
});

check("apply brokered env → Core AES + moat sign", () => {
    process.env.SHINRAI_MOAT_SECRET = brokered.keys.SHINRAI_MOAT_SECRET;
    process.env[CRED_ENC_KEY_ENV] = brokered.keys.SHINRAI_CRED_ENC_KEY;
    process.env.SHINRAI_LOCAL_FIRST = "1";
    process.env.SHINRAI_DATA_ROOT = brokered.dataRoot;
    assert.equal(isCredentialKeySplit(), true);
    const blob = encryptSecret("broker-injected-refresh");
    assert.equal(decryptSecret(blob), "broker-injected-refresh");
    const secret = moatSecret();
    assert.ok(secret && secret.length === 64);
    const token = signApprovalToken(
        {
            action_kind: APPROVAL_ACTION_KINDS[0],
            tenant_id: "t-broker",
            product: "corporate",
            nonce: "n-broker",
            expires_at: new Date(Date.now() + 60_000).toISOString(),
        },
        secret,
    );
    assert.equal(verifyApprovalToken(token, secret).ok, true);
});

check("re-broker same workspace yields identical keys", () => {
    const again = brokerCoreEnvFromWorkspace(created.id, {
        env: process.env,
        baseEnv: { PATH: process.env.PATH || "" },
    });
    assert.equal(again.keys.SHINRAI_MOAT_SECRET, brokered.keys.SHINRAI_MOAT_SECRET);
    assert.equal(again.keys.SHINRAI_CRED_ENC_KEY, brokered.keys.SHINRAI_CRED_ENC_KEY);
});

restore();
try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* best-effort */
}

if (failures > 0) {
    console.error(`FAILED: ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
