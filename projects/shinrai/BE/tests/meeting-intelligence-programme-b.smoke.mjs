/**
 * Programme B — Meeting Intelligence HTTP smoke.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-mi-http-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
process.env.SHINRAI_ALLOW_DEV_LOGIN = "1";
process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL;
delete process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE;
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

let failed = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failed += 1;
        console.error(`  ✗ ${name}`);
        console.error(err);
    }
}

// Mint PRODUCT-SCOPED OPS tokens only: `{ sub: <tenant>, scope: "shinrai:ops:<product>" }`.
// requireAuth (middleware/auth.ts) accepts exactly two shapes — a version-bound
// password token checked against a real user row + membership, or this one. The
// historical `{ sub, tid, prd }` shape is DENIED, and mintAuthToken refuses to
// issue it. With an ops token the ns tenant is the `sub`, so `sub` is the tenant.
function mint(claims) {
    return jwt.sign(claims, process.env.SUPABASE_JWT_SECRET, {
        algorithm: "HS256",
        expiresIn: "1h",
    });
}

async function req(base, method, path, token, product, body) {
    const res = await fetch(`${base}${path}`, {
        method,
        headers: {
            Authorization: `Bearer ${token}`,
            "x-shinrai-product": product,
            Accept: "application/json",
            ...(body ? { "Content-Type": "application/json" } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    let json = null;
    try {
        json = text ? JSON.parse(text) : null;
    } catch {
        json = { raw: text };
    }
    return { status: res.status, body: json };
}

console.log("meeting-intelligence-programme-b.smoke");

const { buildTranscriptIR, persistTranscriptBlob } = await import("../src/lib/meetingTranscript.ts");
const {
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
} = await import("../src/lib/localFirst/index.ts");

resetLocalChatStoreCacheForTests();
const meetingId = "mi-http-1";
const tenant = "tenant-corp";
const store = openLocalChatStore(tenant, "corporate");
const segs = [
    { start: 0, end: 3, speaker: "A", text: "Hello team will follow up." },
    { start: 4, end: 7, speaker: "B", text: "Action item: ship notes." },
];
const ir = buildTranscriptIR({
    meetingId,
    language: "en",
    duration_s: 7,
    diarization: "on",
    asr_model: "test",
    speakers: ["A", "B"],
    segments: segs,
    full_text: segs.map((s) => s.text).join("\n"),
});
const meta = persistTranscriptBlob(tenant, "corporate", "tx_mi_http", ir);
store.insertFile({
    file_id: "tx_mi_http",
    kind: "transcript",
    name: `transcript:${meetingId}`,
    folder: "/transcripts",
    size_bytes: 1,
    meta: JSON.stringify({ ...meta, meeting_id: meetingId, title: "HTTP Sync" }),
});
store.upsertMeeting({
    meeting_id: meetingId,
    title: "HTTP Sync",
    starts_at: "2026-08-02T09:00:00Z",
    status: "transcribed",
    has_transcript: 1,
    has_minutes: 0,
    updated_at: new Date().toISOString(),
    meta: "",
});

const appUrl = pathToFileURL(join(process.cwd(), "src/app.ts")).href;
const { buildApp } = await import(`${appUrl}?mib=${Date.now()}`);
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const port = server.address().port;
const base = `http://127.0.0.1:${port}`;
const corp = mint({ sub: tenant, scope: "shinrai:ops:corporate" });

await check("GET recipes", async () => {
    const res = await req(base, "GET", "/agent/meeting-intel/recipes", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.recipes.some((r) => r.recipe_id === "meeting.timeline_v1"));
});

await check("GET workspace", async () => {
    const res = await req(base, "GET", "/agent/meeting-intel/workspace", corp, "corporate");
    assert.equal(res.status, 200);
    assert.ok(res.body.meetings.some((m) => m.meeting_id === meetingId));
});

await check("POST run timeline", async () => {
    const res = await req(base, "POST", "/agent/meeting-intel/run", corp, "corporate", {
        recipe_id: "meeting.timeline_v1",
        meeting_id: meetingId,
    });
    assert.equal(res.status, 200);
    assert.equal(res.body.ok, true);
    assert.ok(res.body.result.timeline.length >= 1);
});

await check("POST run actions", async () => {
    const res = await req(base, "POST", "/agent/meeting-intel/run", corp, "corporate", {
        recipe_id: "meeting.actions_v1",
        meeting_id: meetingId,
    });
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.result.actions));
});

await check("GET search", async () => {
    const res = await req(
        base,
        "GET",
        `/agent/meeting-intel/search?q=follow&meeting_id=${meetingId}`,
        corp,
        "corporate",
    );
    assert.equal(res.status, 200);
    assert.ok(Array.isArray(res.body.hits));
});

await check("flag off → 404", async () => {
    process.env.SHINRAI_MEETING_INTELLIGENCE = "0";
    const res = await req(base, "GET", "/agent/meeting-intel/recipes", corp, "corporate");
    assert.equal(res.status, 404);
    process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
});

server.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* */
}

if (failed) {
    console.error(`meeting-intelligence-programme-b.smoke FAILED (${failed})`);
    process.exit(1);
}
console.log("meeting-intelligence-programme-b.smoke OK");
