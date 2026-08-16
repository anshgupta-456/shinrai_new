/**
 * local-first-moat-intent.smoke.mjs — B6 Core first-sign of unsigned ActionIntent.
 * Hermes emits intent (no token); Core signs with SHINRAI_MOAT_SECRET; foreign
 * tenant/product rejected; sneaked token rejected.
 */
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { signActionIntent } from "../src/lib/actionIntent.ts";

const SECRET = "local-first-moat-intent-test-secret-32b!!";
const prev = process.env.SHINRAI_MOAT_SECRET;
process.env.SHINRAI_MOAT_SECRET = SECRET;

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

console.log("local-first-moat-intent.smoke");

check("Core signs valid intent → token verifies", () => {
    const signed = signActionIntent(intent(), "tenant-a", "corporate");
    assert.ok(signed);
    assert.match(signed.token, /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/);
    assert.equal(signed.action_kind, "email_send_new_draft");
});

check("foreign tenant rejected", () => {
    assert.equal(signActionIntent(intent(), "other-tenant", "corporate"), null);
});

check("foreign product rejected", () => {
    assert.equal(signActionIntent(intent(), "tenant-a", "education"), null);
});

check("sneaked token rejected", () => {
    assert.equal(
        signActionIntent(intent({ token: "abc.def" }), "tenant-a", "corporate"),
        null,
    );
});

check("missing marker rejected", () => {
    const raw = intent();
    delete raw.__shinrai_action_intent__;
    assert.equal(signActionIntent(raw, "tenant-a", "corporate"), null);
});

check("no secret → fail closed", () => {
    delete process.env.SHINRAI_MOAT_SECRET;
    assert.equal(signActionIntent(intent(), "tenant-a", "corporate"), null);
    process.env.SHINRAI_MOAT_SECRET = SECRET;
});

if (prev === undefined) delete process.env.SHINRAI_MOAT_SECRET;
else process.env.SHINRAI_MOAT_SECRET = prev;

if (failures) {
    console.error(`FAIL ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
