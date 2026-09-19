/**
 * hooks.smoke.mjs — the webhook ingress is signed, time-bound, idempotent,
 * rate-limited, and namespace-bound by CONFIG (E5.2).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is the least-authenticated surface in the product: the caller is an LMS,
 * not a user, so there is no principal and no product header. Two properties
 * matter more than the rest, and both have a mutation-style proof below:
 *
 *   1. THE NAMESPACE COMES FROM THE ROUTE, NEVER THE BODY. A correctly-signed
 *      payload naming another tenant must not reach that tenant. One leaked
 *      route secret must not become a cross-tenant write.
 *   2. A REPLAY MUST NOT DOUBLE-GRADE. `queueGradingDraft` is the durable
 *      guarantee for grading_draft (already graded / already drafted).
 *      deliver_only has no domain row, so its replay proof is the ns-gated
 *      delivery ledger — including after `_resetHookState` (the restart case).
 */
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-hooks-"));
process.env.SHINRAI_DB_PATH = join(dir, "hooks.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "m".repeat(48);
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;

const SECRET = "s".repeat(48);
const TENANT = "tenant-hook";
const OTHER_TENANT = "tenant-other";

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { signApprovalToken } = await import("../src/lib/moat.ts");
const { queueGradingDraft } = await import("../src/lib/educationRoutines.ts");
const { _resetHookState } = await import("../src/routes/hooks.ts");

const edu = getDb().open(TENANT, "education");
edu.insertFile({
    file_id: "sub-ok",
    name: "答案-01.pdf",
    kind: "submission",
    folder: "/",
    size_bytes: 4096,
    meta: "{}",
});
edu.insertFile({
    file_id: "sub-graded",
    name: "答案-02.pdf",
    kind: "submission",
    folder: "/",
    size_bytes: 4096,
    meta: "{}",
});
edu.insertFile({
    file_id: "grade_sub-graded",
    name: "grade:sub-graded",
    kind: "grade",
    folder: "/grades",
    size_bytes: 0,
    meta: JSON.stringify({ submission_id: "sub-graded", score: "9" }),
});
edu.insertFile({
    file_id: "sub-drafted",
    name: "答案-03.pdf",
    kind: "submission",
    folder: "/",
    size_bytes: 4096,
    meta: "{}",
});
// A real signed draft for sub-drafted — the duplicate check reads the VERIFIED
// body, so a hand-written row with a fake token would not exercise it.
const expiresAt = new Date(Date.now() + 3600_000).toISOString();
edu.insertDraft({
    draft_id: "d-1",
    action_kind: "grading_commit",
    token: signApprovalToken(
        {
            action_kind: "grading_commit",
            tenant_id: TENANT,
            product: "education",
            nonce: "n-1",
            expires_at: expiresAt,
            body: JSON.stringify({ submission_id: "sub-drafted", score: "7" }),
        },
        process.env.SHINRAI_MOAT_SECRET,
    ),
    title: "Grade 7 for sub-drafted",
    summary: "",
    expires_at: expiresAt,
});

// A submission that exists ONLY in another tenant — property 1's bait.
getDb().open(OTHER_TENANT, "education").insertFile({
    file_id: "sub-foreign",
    name: "他人の答案.pdf",
    kind: "submission",
    folder: "/",
    size_bytes: 4096,
    meta: "{}",
});

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

function configure(mode = "deliver_only", secret = SECRET) {
    process.env.SHINRAI_WEBHOOK_ROUTES = "lms-submission";
    process.env.SHINRAI_WEBHOOK_SECRET_LMS_SUBMISSION = secret;
    process.env.SHINRAI_WEBHOOK_TENANT_LMS_SUBMISSION = TENANT;
    process.env.SHINRAI_WEBHOOK_PRODUCT_LMS_SUBMISSION = "education";
    process.env.SHINRAI_WEBHOOK_MODE_LMS_SUBMISSION = mode;
}

function sign(bodyStr, ts, secret = SECRET) {
    return `sha256=${createHmac("sha256", secret).update(`${ts}.`).update(Buffer.from(bodyStr, "utf8")).digest("hex")}`;
}

async function post(bodyObj, over = {}, route = "lms-submission") {
    const bodyStr = typeof bodyObj === "string" ? bodyObj : JSON.stringify(bodyObj);
    const ts = over.ts ?? String(Math.floor(Date.now() / 1000));
    const headers = {
        "content-type": "application/json",
        "x-shinrai-timestamp": ts,
        "x-shinrai-signature": over.sig ?? sign(bodyStr, ts, over.secret ?? SECRET),
        ...(over.delivery ? { "x-shinrai-delivery-id": over.delivery } : {}),
    };
    if (over.dropTs) delete headers["x-shinrai-timestamp"];
    return fetch(`${BE}/hooks/${route}`, { method: "POST", headers, body: bodyStr });
}

let failures = 0;
async function check(name, fn) {
    _resetHookState();
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("\nhooks.smoke — webhook ingress\n");

await check("an unconfigured route is 404, not 401 (no existence oracle)", async () => {
    delete process.env.SHINRAI_WEBHOOK_ROUTES;
    const r = await post({ hello: "world" });
    assert.equal(r.status, 404);
});

await check("a route with a SHORT secret stays 404 — fail-closed, never open", async () => {
    configure("deliver_only", "tooshort");
    const r = await post({ hello: "world" }, { secret: "tooshort" });
    assert.equal(r.status, 404);
});

await check("a correctly signed delivery is accepted (deliver_only, zero-LLM)", async () => {
    configure("deliver_only");
    const r = await post({ hello: "world" });
    assert.equal(r.status, 202);
    assert.equal((await r.json()).mode, "deliver_only");
});

await check("deliver_only PERSISTS the payload, fenced, in its own chat", async () => {
    configure("deliver_only");
    await post({ marker: "delivered-payload-42" });
    // Its own chat, not the grading one: a chat's history is fed to the model on
    // its next turn, so third-party text must not sit in the grading thread.
    // (Durable, not yet surfaced in the dock — E-019.)
    const turns = edu.listTurns("hook:lms-submission");
    assert.ok(turns.length > 0, "the delivery must be persisted");
    const last = turns[turns.length - 1].content;
    assert.match(last, /delivered-payload-42/);
    assert.match(last, /UNTRUSTED-WEBHOOK-PAYLOAD/);
    assert.equal(edu.listTurns("dock-grading").length, 0, "must not land in the grading chat");
});

await check("an unknown mode falls back to deliver_only, never to running a model", async () => {
    configure("something_new");
    const r = await post({ submission_id: "sub-ok" });
    assert.equal(r.status, 202);
    assert.equal((await r.json()).mode, "deliver_only");
});

await check("a wrong signature is rejected", async () => {
    configure("deliver_only");
    const r = await post({ hello: "world" }, { sig: `sha256=${"0".repeat(64)}` });
    assert.equal(r.status, 401);
});

await check("a signature from the WRONG SECRET is rejected", async () => {
    configure("deliver_only");
    const r = await post({ hello: "world" }, { secret: "w".repeat(48) });
    assert.equal(r.status, 401);
});

await check("a TAMPERED body is rejected — the signature covers the bytes", async () => {
    configure("deliver_only");
    const ts = String(Math.floor(Date.now() / 1000));
    // Signed one body, sent another. This is the case a re-serialising parser
    // would break: the signature must be checked against the RAW bytes.
    const r = await fetch(`${BE}/hooks/lms-submission`, {
        method: "POST",
        headers: {
            "content-type": "application/json",
            "x-shinrai-timestamp": ts,
            "x-shinrai-signature": sign(JSON.stringify({ amount: 1 }), ts),
        },
        body: JSON.stringify({ amount: 1000000 }),
    });
    assert.equal(r.status, 401);
});

await check("a missing or non-numeric timestamp is rejected", async () => {
    configure("deliver_only");
    assert.equal((await post({ a: 1 }, { dropTs: true })).status, 401);
    assert.equal((await post({ a: 1 }, { ts: "not-a-number" })).status, 401);
});

await check("a STALE signature is rejected — a captured POST is not a licence", async () => {
    configure("deliver_only");
    const old = String(Math.floor(Date.now() / 1000) - 3600);
    const r = await post({ a: 1 }, { ts: old });
    assert.equal(r.status, 401);
});

await check("a valid signature over invalid JSON is 400, not 500", async () => {
    configure("deliver_only");
    const r = await post("{not json");
    assert.equal(r.status, 400);
});

await check("grading_draft without submission_id is 422", async () => {
    configure("grading_draft");
    const r = await post({ nothing: true });
    assert.equal(r.status, 422);
});

await check("a replayed delivery id is a no-op duplicate", async () => {
    configure("deliver_only");
    const first = await post({ a: 1 }, { delivery: "dlv-1" });
    assert.equal(first.status, 202);
    const second = await post({ a: 1 }, { delivery: "dlv-1" });
    assert.equal(second.status, 200);
    assert.equal((await second.json()).status, "duplicate");
});

await check("a replay after in-memory reset is still duplicate (restart)", async () => {
    configure("deliver_only");
    const first = await post({ marker: "once-only-restart" }, { delivery: "dlv-restart" });
    assert.equal(first.status, 202);
    _resetHookState();
    const second = await post({ marker: "once-only-restart" }, { delivery: "dlv-restart" });
    assert.equal(second.status, 200);
    assert.equal((await second.json()).status, "duplicate");
    const hits = edu.listTurns("hook:lms-submission").filter((t) =>
        String(t.content).includes("once-only-restart"),
    );
    assert.equal(hits.length, 1, "the payload must land exactly once");
});

await check("the rate limit trips and returns 429", async () => {
    configure("deliver_only");
    let last = 202;
    for (let i = 0; i < 70; i++) {
        last = (await post({ i })).status;
        if (last === 429) break;
    }
    assert.equal(last, 429, "60/min window should have tripped");
});

// ── the two properties that matter ──────────────────────────────────────────

await check("PROPERTY 1: the namespace comes from CONFIG, never from the body", async () => {
    configure("grading_draft");
    // Correctly signed, and it names another tenant's submission plus that
    // tenant explicitly. The route is bound to TENANT, so the lookup happens
    // there and finds nothing — the foreign namespace is never touched.
    const outcome = await queueGradingDraft(TENANT, "education", "sub-foreign");
    assert.equal(outcome.status, "unknown_submission");

    const r = await post({ submission_id: "sub-foreign", tenant: OTHER_TENANT, product: "corporate" });
    assert.equal(r.status, 202, "the request is well-formed; it simply resolves to nothing");
    await new Promise((res) => setTimeout(res, 400));
    // The other tenant got no provenance chat, so no turn ran there.
    const foreign = getDb().open(OTHER_TENANT, "education");
    assert.equal(foreign.listTurns("dock-grading").length, 0, "foreign ns must be untouched");
});

await check("PROPERTY 2: queueGradingDraft refuses an already-GRADED submission", async () => {
    const outcome = await queueGradingDraft(TENANT, "education", "sub-graded");
    assert.deepEqual(outcome, {
        status: "duplicate",
        submission_id: "sub-graded",
        reason: "graded",
    });
});

await check("PROPERTY 2: …and one that already has a draft, read from the VERIFIED body", async () => {
    const outcome = await queueGradingDraft(TENANT, "education", "sub-drafted");
    assert.deepEqual(outcome, {
        status: "duplicate",
        submission_id: "sub-drafted",
        reason: "drafted",
    });
});

await check("a draft whose token does not verify does NOT suppress re-drafting", async () => {
    // Fail-closed the useful way: an unverifiable token proves nothing, so it
    // must not be able to silence the routine for that submission.
    edu.insertDraft({
        draft_id: "d-bad",
        action_kind: "grading_commit",
        token: "not-a-real-token",
        title: "Grade ? for sub-ok",
        summary: "",
        expires_at: expiresAt,
    });
    const { draftedSubmissionIdsOf } = await import("../src/lib/educationRoutines.ts");
    const ids = draftedSubmissionIdsOf(edu.listDrafts());
    assert.equal(ids.has("sub-ok"), false, "an unverifiable draft must not suppress");
    assert.equal(ids.has("sub-drafted"), true, "the real one still does");
});

server.close();
if (failures > 0) {
    console.error(`\nhooks.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nhooks.smoke: ALL GREEN");
