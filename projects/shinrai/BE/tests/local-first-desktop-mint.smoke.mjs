/**
 * local-first-desktop-mint.smoke.mjs — desktop sole mint (Core refuses first-sign).
 *
 * SHINRAI_MOAT_MINT_EXTERNAL=1 → signActionIntent null; mintActionIntent uses
 * registered desktop handler (WDK-derived secret). Unregister → fail closed.
 */
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

import {
    MOAT_MINT_EXTERNAL_ENV,
    createMintHandlerWithSecret,
    getMoatMintHandler,
    mintActionIntent,
    setMoatMintHandler,
    signActionIntent,
} from "../src/lib/actionIntent.ts";
import { moatSigningSecretFromWdk } from "../src/lib/cryptoKeys.ts";
import { verifyApprovalToken } from "../src/lib/moat.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const desktopMint = await import(
    pathToFileURL(
        path.join(__dirname, "../../desktop/stage7/src/coreMint.js"),
    ).href
);

const CORE_SECRET = "core-must-not-mint-when-external-32ch!!";
const prev = {
    EXT: process.env[MOAT_MINT_EXTERNAL_ENV],
    MOAT: process.env.SHINRAI_MOAT_SECRET,
};
process.env.SHINRAI_MOAT_SECRET = CORE_SECRET;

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
    setMoatMintHandler(null);
    if (prev.EXT === undefined) delete process.env[MOAT_MINT_EXTERNAL_ENV];
    else process.env[MOAT_MINT_EXTERNAL_ENV] = prev.EXT;
    if (prev.MOAT === undefined) delete process.env.SHINRAI_MOAT_SECRET;
    else process.env.SHINRAI_MOAT_SECRET = prev.MOAT;
}

function expiresSoon() {
    return new Date(Date.now() + 10 * 60_000).toISOString().replace(/\.\d{3}Z$/, ".000Z");
}

function intent(over = {}) {
    return {
        __shinrai_action_intent__: true,
        draft_id: "draft_" + crypto.randomBytes(16).toString("hex"),
        action_kind: "email_send_new_draft",
        tenant_id: "tenant-a",
        product: "corporate",
        nonce: crypto.randomBytes(16).toString("hex"),
        expires_at: expiresSoon(),
        title: "Send note",
        summary: "Draft an email",
        body: JSON.stringify({ to: "a@b.c", subject: "hi", body: "hello" }),
        ...over,
    };
}

console.log("local-first-desktop-mint.smoke");

check("appliance: EXTERNAL off → Core first-sign still works", () => {
    delete process.env[MOAT_MINT_EXTERNAL_ENV];
    setMoatMintHandler(null);
    const signed = signActionIntent(intent(), "tenant-a", "corporate");
    assert.ok(signed);
    assert.equal(mintActionIntent(intent(), "tenant-a", "corporate")?.action_kind, "email_send_new_draft");
});

check("EXTERNAL=1 + no handler → Core + mint fail closed", () => {
    process.env[MOAT_MINT_EXTERNAL_ENV] = "1";
    setMoatMintHandler(null);
    assert.equal(getMoatMintHandler(), null);
    assert.equal(signActionIntent(intent(), "tenant-a", "corporate"), null);
    assert.equal(mintActionIntent(intent(), "tenant-a", "corporate"), null);
});

check("desktop handler owns mint (Core secret unused)", () => {
    process.env[MOAT_MINT_EXTERNAL_ENV] = "1";
    process.env.SHINRAI_MOAT_SECRET = CORE_SECRET;
    const wdk = crypto.randomBytes(32);
    const desktopSecret = moatSigningSecretFromWdk(wdk);
    assert.notEqual(desktopSecret, CORE_SECRET);

    setMoatMintHandler(createMintHandlerWithSecret(desktopSecret));
    assert.equal(signActionIntent(intent(), "tenant-a", "corporate"), null);

    const signed = mintActionIntent(intent(), "tenant-a", "corporate");
    assert.ok(signed);
    assert.equal(verifyApprovalToken(signed.token, desktopSecret).ok, true);
    assert.equal(verifyApprovalToken(signed.token, CORE_SECRET).ok, false);
});

check("stage7 createDesktopMintHandler matches Core handler", () => {
    process.env[MOAT_MINT_EXTERNAL_ENV] = "1";
    const wdk = crypto.randomBytes(32);
    const desktopHandler = desktopMint.createDesktopMintHandler(wdk);
    const coreHandler = createMintHandlerWithSecret(moatSigningSecretFromWdk(wdk));
    const raw = intent();
    setMoatMintHandler(desktopHandler);
    const a = mintActionIntent(raw, "tenant-a", "corporate");
    const b = coreHandler(raw, "tenant-a", "corporate");
    assert.ok(a && b);
    assert.equal(a.token, b.token);
    assert.equal(a.draft_id, b.draft_id);
});

check("unregister handler → fail closed again", () => {
    process.env[MOAT_MINT_EXTERNAL_ENV] = "1";
    setMoatMintHandler(null);
    assert.equal(mintActionIntent(intent(), "tenant-a", "corporate"), null);
});

restore();

if (failures > 0) {
    console.error(`FAILED: ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
