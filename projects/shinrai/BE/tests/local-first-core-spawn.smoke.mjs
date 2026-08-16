/**
 * local-first-core-spawn.smoke.mjs — keyBroker → fork Core child → mint boot.
 *
 * Proves Electron-main stand-in: unwrap WDK, inject env, spawn Core child,
 * installDesktopMintFromEnv inside child, mint succeeds, Core sign refused.
 */
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { installDesktopMintFromEnv } from "../src/lib/desktopMintBoot.ts";
import {
    MOAT_MINT_EXTERNAL_ENV,
    getMoatMintHandler,
    mintActionIntent,
    setMoatMintHandler,
    signActionIntent,
} from "../src/lib/actionIntent.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const desktopRoot = path.join(__dirname, "../../desktop");
const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-spawn-"));

const prev = {
    ROOT: process.env.SHINRAI_DATA_ROOT,
    PLAIN: process.env.SHINRAI_DEVICE_KEY_PLAIN,
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    MOAT: process.env.SHINRAI_MOAT_SECRET,
    CRED: process.env.SHINRAI_CRED_ENC_KEY,
    EXT: process.env.SHINRAI_MOAT_MINT_EXTERNAL,
};

process.env.SHINRAI_DATA_ROOT = tmpRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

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

function restore() {
    setMoatMintHandler(null);
    for (const [k, v] of Object.entries({
        SHINRAI_DATA_ROOT: prev.ROOT,
        SHINRAI_DEVICE_KEY_PLAIN: prev.PLAIN,
        SHINRAI_LOCAL_FIRST: prev.LOCAL,
        SHINRAI_MOAT_SECRET: prev.MOAT,
        SHINRAI_CRED_ENC_KEY: prev.CRED,
        SHINRAI_MOAT_MINT_EXTERNAL: prev.EXT,
    })) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
}

function sampleIntent(tenant) {
    return {
        __shinrai_action_intent__: true,
        draft_id: "draft_" + crypto.randomBytes(16).toString("hex"),
        action_kind: "email_send_new_draft",
        tenant_id: tenant,
        product: "corporate",
        nonce: crypto.randomBytes(16).toString("hex"),
        expires_at: new Date(Date.now() + 60_000).toISOString(),
        title: "t",
        summary: "s",
        body: "{}",
    };
}

console.log("local-first-core-spawn.smoke");

const { createWorkspace } = await import(
    pathToFileURL(path.join(desktopRoot, "stage1/src/workspace.js")).href
);
const { spawnCoreWithBrokeredEnv } = await import(
    pathToFileURL(path.join(desktopRoot, "stage7/src/coreLauncher.js")).href
);
const { brokerCoreEnvFromWorkspace } = await import(
    pathToFileURL(path.join(desktopRoot, "stage7/src/keyBroker.js")).href
);

const created = createWorkspace({
    name: "Spawn smoke",
    product: "corporate",
    env: process.env,
});
created.wdk.fill(0);

let core;
await check("spawn Core child with brokered env → ready + handler", async () => {
    core = await spawnCoreWithBrokeredEnv({
        workspaceId: created.id,
        env: process.env,
    });
    assert.equal(core.ready.external, true);
    assert.equal(core.ready.installed, true);
    assert.equal(core.ready.hasHandler, true);
    assert.equal(core.ready.localFirst, true);
    assert.equal(core.ready.hasCredEnc, true);
    assert.equal(core.ready.hasMoat, true);
});

await check("child mint: Core sign refused, desktop mint verifies", async () => {
    const r = await core.mint({ tenant: created.id, product: "corporate" });
    assert.equal(r.core_sign_refused, true);
    assert.equal(r.minted, true);
    assert.equal(r.verify_ok, true);
    assert.ok(r.draft_id);
});

await check("child ping + shutdown", async () => {
    const pong = await core.ping();
    assert.equal(pong.type, "pong");
    await core.shutdown();
    core = null;
});

await check("in-process installDesktopMintFromEnv from brokered keys", () => {
    setMoatMintHandler(null);
    const brokered = brokerCoreEnvFromWorkspace(created.id, {
        env: process.env,
        baseEnv: { PATH: process.env.PATH || "" },
    });
    process.env.SHINRAI_MOAT_SECRET = brokered.keys.SHINRAI_MOAT_SECRET;
    process.env.SHINRAI_CRED_ENC_KEY = brokered.keys.SHINRAI_CRED_ENC_KEY;
    process.env[MOAT_MINT_EXTERNAL_ENV] = "1";
    assert.equal(installDesktopMintFromEnv(), true);
    assert.ok(getMoatMintHandler());
    const intent = sampleIntent("t");
    assert.equal(signActionIntent(intent, "t", "corporate"), null);
    assert.ok(mintActionIntent(sampleIntent("t"), "t", "corporate")?.token);
    setMoatMintHandler(null);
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
