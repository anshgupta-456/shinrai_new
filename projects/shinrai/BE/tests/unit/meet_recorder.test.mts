/**
 * meet_recorder.test.mts — the Meet-recorder browser extension's server side (2026-10-29).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Real app, real store, real routes. Pinned: the extension's token works ONLY on the recorder routes (every normal route
 * refuses it, and it dies with the user's password), audio pieces are kept the moment they arrive and survive duplicates and
 * gaps, a finished meeting becomes an ordinary recording with its source marked, a repeated finish is harmless, a meeting the
 * extension abandoned is finished by the sweep, and Google's transcript outranks the extension's for the same meeting.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync, rmSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-recorder-"));
const pwFile = join(dir, "operator-password");
const PASSWORD = "recorder-test-operator-password-32+";
writeFileSync(pwFile, PASSWORD, { mode: 0o600 });
process.env.SHINRAI_DB_PATH = join(dir, "r.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SUPABASE_JWT_SECRET = "r".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "recorder-moat-secret-0123456789abcdef";
process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = "operator@recorder.test";
process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE = pwFile;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_GBRAIN_URL = "http://127.0.0.1:9";

// ── a fake speech recognizer: counts and answers ─────────────────────────────────────────────────────────────────────
const asrCalls: { bytes: number }[] = [];
const asr = createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const c of req) chunks.push(c as Buffer);
    asrCalls.push({ bytes: Buffer.concat(chunks).length });
    res.writeHead(200, { "content-type": "application/json" });
    res.end(
        JSON.stringify({
            language: "en",
            duration_s: 12,
            model: "fake-asr",
            diarization: "none",
            speakers: ["S1"],
            text: "We agreed to ship on Friday.",
            segments: [{ start: 0, end: 12, speaker: "S1", text: "We agreed to ship on Friday." }],
        }),
    );
});
await new Promise<void>((r) => asr.listen(0, "127.0.0.1", () => r()));
process.env.SHINRAI_ASR_URL = `http://127.0.0.1:${(asr.address() as { port: number }).port}`;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { buildApp } = await import("../../src/app.ts");
const rec = await import("../../src/lib/meetRecorder.ts");
const { finishIdleRecordings, finishRecorderSession } = await import("../../src/routes/meetRecorder.ts");
const { meetTranscriptWriter } = await import("../../src/routes/meetings.ts");

const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${(app.address() as { port: number }).port}`;
const TENANT = "tenant-corp-0001";

const login = await fetch(`${BE}/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-shinrai-product": "corporate" },
    body: JSON.stringify({ email: "operator@recorder.test", password: PASSWORD, product: "corporate" }),
});
assert.equal(login.status, 200, "the operator can sign in");
const session = (await login.json()) as { token: string };
const sessionAuth = { Authorization: `Bearer ${session.token}`, "x-shinrai-product": "corporate" };
const pair = await fetch(`${BE}/agent/recorder/pair`, { method: "POST", headers: sessionAuth });
const paired = (await pair.json()) as { token: string; email: string };
const recAuth = { Authorization: `Bearer ${paired.token}`, "x-shinrai-product": "corporate" };

const SID = "sess-abcdef0123";
const piece = async (seq: number, body: string, over: { session?: string; meeting?: string; code?: string; headers?: Record<string, string> } = {}) =>
    fetch(
        `${BE}/agent/recorder/chunk?session=${over.session ?? SID}&seq=${seq}&meeting=${over.meeting ?? "ev-weekly"}&code=${over.code ?? "abc-mnop-xyz"}&mime=audio%2Fwebm`,
        { method: "POST", headers: { ...recAuth, "content-type": "audio/webm", ...(over.headers ?? {}) }, body },
    );
const files = () => getDb().open(TENANT, "corporate").listFiles();
const wait = async (cond: () => boolean, ms = 8000) => {
    const t0 = Date.now();
    while (!cond() && Date.now() - t0 < ms) await new Promise((r) => setTimeout(r, 50));
    assert.ok(cond(), "condition not met in time");
};

// ── the token ────────────────────────────────────────────────────────────────────────────────────────────────────────

test("pairing needs a signed-in session; the recorder token is Corporate-only and carries the user's email", async () => {
    assert.equal(pair.status, 200);
    assert.equal(paired.email, "operator@recorder.test");
    const noAuth = await fetch(`${BE}/agent/recorder/pair`, { method: "POST", headers: { "x-shinrai-product": "corporate" } });
    assert.equal(noAuth.status, 401);
    // a recorder token cannot mint another one (it is not a session)
    const again = await fetch(`${BE}/agent/recorder/pair`, { method: "POST", headers: recAuth });
    assert.equal(again.status, 401);
    const status = await fetch(`${BE}/agent/recorder/status`, { headers: recAuth });
    assert.equal(status.status, 200);
    assert.equal(((await status.json()) as { ok: boolean }).ok, true);
});

test("a recorder token is never minted outside Corporate, by the route or by the minting function itself", async () => {
    const { mintRecorderToken } = await import("../../src/middleware/auth.ts");
    const asEducation = await fetch(`${BE}/agent/recorder/pair`, { method: "POST", headers: { ...sessionAuth, "x-shinrai-product": "education" } });
    assert.ok([401, 403].includes(asEducation.status), `education → ${asEducation.status}`);
    const base = { sub: "u", tid: "t", email: "e@x", auth_version: 1, role: "authenticated" as const, displayName: "E" };
    assert.throws(() => mintRecorderToken({ ...base, prd: "education" }), /Corporate/);
    assert.throws(() => mintRecorderToken({ ...base, prd: "factory" }), /Corporate/);
    assert.ok(mintRecorderToken({ ...base, prd: "corporate" }));
});

test("the recorder token works on NO normal route, and a normal session works on no recorder route", async () => {
    for (const path of ["/agent/files", "/agent/inbox/threads", "/agent/calendar/events?from=2026-01-01&to=2026-12-31", "/agent/meetings/x/transcript", "/agent/oauth/google/status"]) {
        const r = await fetch(`${BE}${path}`, { headers: recAuth });
        assert.equal(r.status, 401, `${path} must refuse the recorder token`);
    }
    for (const path of ["/agent/recorder/status", "/agent/recorder/session?session=sess-abcdef0123"]) {
        const r = await fetch(`${BE}${path}`, { headers: sessionAuth });
        assert.equal(r.status, 401, `${path} must refuse a normal session`);
    }
    const garbage = await fetch(`${BE}/agent/recorder/status`, { headers: { Authorization: "Bearer not-a-token", "x-shinrai-product": "corporate" } });
    assert.equal(garbage.status, 401);
});

test("the token dies with the account: a changed auth version (password change, disabled user) revokes it", async () => {
    const { verifyRecorderToken } = await import("../../src/middleware/auth.ts");
    assert.ok(verifyRecorderToken(paired.token));
    const db = getDb();
    const user = db.getUserByEmail("operator@recorder.test")!;
    (db as unknown as { db: { prepare(s: string): { run(...a: unknown[]): void } } }).db
        .prepare("UPDATE users SET auth_version = auth_version + 1 WHERE user_id = ?")
        .run(user.user_id);
    assert.equal(verifyRecorderToken(paired.token), null, "stale version → refused");
    (db as unknown as { db: { prepare(s: string): { run(...a: unknown[]): void } } }).db
        .prepare("UPDATE users SET auth_version = auth_version - 1 WHERE user_id = ?")
        .run(user.user_id);
    assert.ok(verifyRecorderToken(paired.token), "restored for the rest of the tests");
});

// ── the pieces ───────────────────────────────────────────────────────────────────────────────────────────────────────

test("pieces are kept at once, in any order, and a repeated piece is harmless", async () => {
    assert.equal((await piece(0, "AAAA")).status, 202);
    assert.equal((await piece(2, "CCCC")).status, 202);
    assert.equal((await piece(1, "BBBB")).status, 202);
    assert.equal((await piece(1, "BBBB")).status, 202, "a retry");
    const st = rec.sessionState(TENANT, "corporate", SID);
    assert.deepEqual(st.pieces, [0, 1, 2]);
    assert.equal(st.contiguous_to, 2);
    assert.equal(st.meta?.meeting_id, "ev-weekly");
    assert.equal(st.meta?.recorded_by, "operator@recorder.test");
    const info = await (await fetch(`${BE}/agent/recorder/session?session=${SID}`, { headers: recAuth })).json();
    assert.deepEqual(info, { pieces: [0, 1, 2], contiguous_to: 2, finished: false });
});

test("a piece is refused when its numbers, ids or size are not safe — nothing escapes the session folder", async () => {
    assert.equal((await piece(-1, "x")).status, 400);
    assert.equal((await piece(100_000, "x")).status, 400);
    assert.equal((await piece(0, "x", { session: "../../etc" })).status, 400);
    assert.equal((await piece(0, "x", { session: "short" })).status, 400);
    assert.equal((await piece(0, "x", { meeting: "a b/../c" })).status, 400);
    assert.equal((await piece(0, "x", { code: "NOT A CODE" })).status, 400);
    assert.equal((await piece(0, "")).status, 400, "an empty piece");
    const big = await fetch(`${BE}/agent/recorder/chunk?session=sess-big00000&seq=0&meeting=m1&code=abc-mnop-xyz&mime=audio%2Fwebm`, {
        method: "POST",
        headers: { ...recAuth, "content-type": "audio/webm" },
        body: Buffer.alloc(rec.MAX_PIECE_BYTES + 2048),
    });
    assert.ok([413, 400].includes(big.status), `oversized piece → ${big.status}`);
    assert.ok(!existsSync(join(dir, "recorder", "..", "etc")));
});

test("a session over its total size limit stops accepting audio", () => {
    process.env.SHINRAI_RECORDER_MAX_MB = "1";
    try {
        const sid = "sess-limit0001";
        const meta = { meeting_id: "m-limit", meet_code: "abc-mnop-xyz", mime: "audio/webm", recorded_by: "x" };
        rec.putPiece({ tenant: TENANT, product: "corporate", session: sid, seq: 0, bytes: Buffer.alloc(700 * 1024), meta });
        assert.throws(() => rec.putPiece({ tenant: TENANT, product: "corporate", session: sid, seq: 1, bytes: Buffer.alloc(700 * 1024), meta }), /size limit/);
        // replacing a piece does not count twice
        rec.putPiece({ tenant: TENANT, product: "corporate", session: sid, seq: 0, bytes: Buffer.alloc(900 * 1024), meta });
    } finally {
        delete process.env.SHINRAI_RECORDER_MAX_MB;
        rmSync(join(rec.recorderRoot(), TENANT, "corporate", "sess-limit0001"), { recursive: true, force: true });
    }
});

test("one tenant cannot hold more unfinished recordings than allowed; a piece for an open one still lands", () => {
    const tenant = "tenant-cap-test";
    const meta = { meeting_id: "m-cap", meet_code: "abc-mnop-xyz", mime: "audio/webm", recorded_by: "x" };
    const put = (session: string, seq = 0) => rec.putPiece({ tenant, product: "corporate", session, seq, bytes: Buffer.from("a"), meta });
    process.env.SHINRAI_RECORDER_MAX_OPEN = "2";
    try {
        put("sess-cap-0001");
        put("sess-cap-0002");
        assert.throws(() => put("sess-cap-0003"), (e: unknown) => e instanceof rec.RecorderError && e.status === 429);
        put("sess-cap-0001", 1); // more audio for a recording already open is fine
        // another tenant is not affected
        rec.putPiece({ tenant: "tenant-cap-other", product: "corporate", session: "sess-cap-0003", seq: 0, bytes: Buffer.from("a"), meta });
    } finally {
        delete process.env.SHINRAI_RECORDER_MAX_OPEN;
        rmSync(join(rec.recorderRoot(), tenant), { recursive: true, force: true });
        rmSync(join(rec.recorderRoot(), "tenant-cap-other"), { recursive: true, force: true });
    }
});

test("a stray file in the recorder folder never stops the idle sweep or the cleanup", () => {
    const root = join(rec.recorderRoot(), "tenant-stray-test", "corporate");
    rmSync(root, { recursive: true, force: true });
    rec.putPiece({
        tenant: "tenant-stray-test",
        product: "corporate",
        session: "sess-stray-ok01",
        seq: 0,
        bytes: Buffer.from("a"),
        meta: { meeting_id: "m-stray", meet_code: "", mime: "audio/webm", recorded_by: "x" },
    });
    writeFileSync(join(root, "sess-stray-file1"), "not a folder"); // a FILE with a session's name
    writeFileSync(join(root, "notes.txt"), "junk");
    try {
        const idle = rec.idleSessions(0, Date.now() + 60_000);
        assert.ok(idle.some((s) => s.session === "sess-stray-ok01"), "the real session is still found");
        assert.doesNotThrow(() => rec.cleanFinished());
    } finally {
        rmSync(join(rec.recorderRoot(), "tenant-stray-test"), { recursive: true, force: true });
    }
});

// ── finishing ────────────────────────────────────────────────────────────────────────────────────────────────────────

test("finish joins the pieces in order into an ordinary recording marked as the extension's, and a second finish returns the same one", async () => {
    const r = await fetch(`${BE}/agent/recorder/finish?session=${SID}&lang=en`, { method: "POST", headers: recAuth });
    assert.equal(r.status, 202);
    const out = (await r.json()) as { recording_id: string; missing: number[]; already: boolean };
    assert.deepEqual(out.missing, []);
    assert.equal(out.already, false);
    await wait(() => asrCalls.length >= 1);
    assert.equal(asrCalls[0]!.bytes > 12, true, "the recognizer received the joined audio");
    const row = files().find((f) => f.file_id === out.recording_id)!;
    const meta = JSON.parse(row.meta) as Record<string, unknown>;
    assert.equal(row.kind, "recording");
    assert.equal(meta.meeting_id, "ev-weekly");
    assert.equal(meta.source, "extension");
    assert.equal(meta.recorded_by, "operator@recorder.test");
    assert.equal(meta.meet_code, "abc-mnop-xyz");
    assert.match(row.name, /^meet-abc-mnop-xyz-\d{4}-\d{2}-\d{2}\.webm$/);
    await wait(() => files().some((f) => f.kind === "transcript"));
    const transcript = files().find((f) => f.kind === "transcript")!;
    const tmeta = JSON.parse(transcript.meta) as Record<string, unknown>;
    assert.equal(tmeta.source, "extension");
    assert.equal(tmeta.meet_code, "abc-mnop-xyz");
    assert.equal(tmeta.superseded, undefined);

    const again = await fetch(`${BE}/agent/recorder/finish?session=${SID}`, { method: "POST", headers: recAuth });
    const out2 = (await again.json()) as { recording_id: string; already: boolean };
    assert.equal(out2.recording_id, out.recording_id);
    assert.equal(out2.already, true);
    assert.equal(files().filter((f) => f.kind === "recording").length, 1, "no second recording");
    // the pieces are gone once the audio lives in the recording
    assert.equal(rec.sessionState(TENANT, "corporate", SID).pieces.length, 0);
    assert.equal((await piece(3, "late")).status, 409, "a finished meeting takes no more audio");
});

test("a recording with gaps still finishes (the missing pieces are reported); one without its first piece does not", async () => {
    const meta = { meeting_id: "m-gap", meet_code: "abc-mnop-xyz", mime: "audio/webm", recorded_by: "op" };
    const gap = "sess-gap000001";
    for (const n of [0, 1, 3]) rec.putPiece({ tenant: TENANT, product: "corporate", session: gap, seq: n, bytes: Buffer.from(`p${n}p${n}p${n}`), meta });
    const r = finishRecorderSession(TENANT, "corporate", gap);
    assert.equal(r.ok, true);
    assert.deepEqual(r.ok && r.missing, [2]);
    const noFirst = "sess-nofirst01";
    rec.putPiece({ tenant: TENANT, product: "corporate", session: noFirst, seq: 1, bytes: Buffer.from("zzzz"), meta });
    const bad = finishRecorderSession(TENANT, "corporate", noFirst);
    assert.equal(bad.ok, false);
    assert.equal(!bad.ok && bad.error, "first_piece_missing");
    const none = finishRecorderSession(TENANT, "corporate", "sess-nothing01");
    assert.equal(none.ok === false && none.status, 404);
});

test("a meeting the extension abandoned is finished by the sweep after the quiet time — and only then", async () => {
    const meta = { meeting_id: "m-idle", meet_code: "abc-mnop-xyz", mime: "audio/webm", recorded_by: "op" };
    const sid = "sess-idle00001";
    rec.putPiece({ tenant: TENANT, product: "corporate", session: sid, seq: 0, bytes: Buffer.from("idle-audio"), meta });
    const before = files().filter((f) => f.kind === "recording").length;
    assert.equal(finishIdleRecordings({ idleMs: 8 * 60_000 }), 0, "still fresh: left alone");
    assert.equal(finishIdleRecordings({ idleMs: 8 * 60_000, nowMs: Date.now() + 9 * 60_000 }), 1, "quiet for 9 minutes: finished");
    assert.equal(files().filter((f) => f.kind === "recording").length, before + 1);
    assert.equal(finishIdleRecordings({ idleMs: 0, nowMs: Date.now() + 99 * 60_000 }), 0, "nothing is finished twice");
    assert.ok(rec.sessionState(TENANT, "corporate", sid).finished);
});

// ── Google's transcript outranks the extension's ─────────────────────────────────────────────────────────────────────

const googleInput = (meetingId: string) => ({
    tenant: TENANT,
    product: "corporate" as const,
    meetingId,
    title: "Weekly sync",
    language: "en",
    duration_s: 30,
    speakers: ["Taro"],
    segments: [{ start: 0, end: 30, speaker: "Taro", text: "Google's own transcript." }],
    full_text: "Taro: Google's own transcript.",
    source: { conference: "conferenceRecords/c9", transcript: "conferenceRecords/c9/transcripts/t9", meeting_code: "abc-mnop-xyz" },
});

test("Google's transcript of the same meeting supersedes the extension's (kept, not shown); the other order does the same", async () => {
    const w = meetTranscriptWriter(TENANT, "corporate");
    // extension first (the weekly meeting above), Google second
    await w.store(googleInput("ev-weekly"));
    const ext = files().find((f) => f.kind === "transcript" && JSON.parse(f.meta).source === "extension" && JSON.parse(f.meta).meeting_id === "ev-weekly")!;
    assert.equal(JSON.parse(ext.meta).superseded, true, "the extension's transcript steps aside");
    const google = files().find((f) => f.kind === "transcript" && JSON.parse(f.meta).source === "google_meet" && JSON.parse(f.meta).meeting_id === "ev-weekly")!;
    assert.equal(JSON.parse(google.meta).superseded, undefined);

    // Google first, extension second
    await w.store(googleInput("m-google-first"));
    const sid = "sess-gfirst001";
    rec.putPiece({ tenant: TENANT, product: "corporate", session: sid, seq: 0, bytes: Buffer.from("later-audio"), meta: { meeting_id: "m-google-first", meet_code: "abc-mnop-xyz", mime: "audio/webm", recorded_by: "op" } });
    assert.equal(finishRecorderSession(TENANT, "corporate", sid).ok, true);
    await wait(() => files().some((f) => f.kind === "transcript" && JSON.parse(f.meta).meeting_id === "m-google-first" && JSON.parse(f.meta).source === "extension"));
    const late = files().find((f) => f.kind === "transcript" && JSON.parse(f.meta).meeting_id === "m-google-first" && JSON.parse(f.meta).source === "extension")!;
    const lm = JSON.parse(late.meta) as Record<string, unknown>;
    assert.equal(lm.superseded, true);
    assert.equal(lm.brain, "superseded", "and it is not put into the Brain beside Google's");
});

test("the extension's own uploader and URLs work against the real routes: flaky network, then finish, in order", async () => {
    const { createRequire } = await import("node:module");
    const L = createRequire(import.meta.url)("../../../extension/meet-recorder/logic.js");
    const sid = L.newSessionId();
    let hiccups = 2;
    const uploader = new L.PieceUploader({
        sleep: () => Promise.resolve(),
        send: async (seq: number, bytes: Uint8Array) => {
            // the network drops the second piece twice before it gets through
            if (seq === 1 && hiccups-- > 0) return { status: 0 };
            const r = await fetch(L.recorderUrl(BE, "chunk", { session: sid, seq, meeting: "ev-ext-contract", code: "abc-mnop-xyz", mime: "audio/webm" }), {
                method: "POST",
                headers: { ...recAuth, "content-type": "audio/webm" },
                body: Buffer.from(bytes),
            });
            return { status: r.status };
        },
    });
    for (let i = 0; i < 4; i++) uploader.push(new Uint8Array([i, i, i, i, i]));
    assert.equal(await uploader.flush(5000), true);
    uploader.stop();
    assert.deepEqual(rec.sessionState(TENANT, "corporate", sid).pieces, [0, 1, 2, 3]);
    const before = asrCalls.length;
    const fin = await fetch(L.recorderUrl(BE, "finish", { session: sid }), { method: "POST", headers: recAuth });
    assert.equal(fin.status, 202);
    await wait(() => asrCalls.length > before);
    assert.equal(asrCalls[before]!.bytes > 20, true, "all four pieces reached the recognizer joined (20 audio bytes plus form framing)");
    const row = files().find((f) => f.kind === "recording" && JSON.parse(f.meta).meeting_id === "ev-ext-contract")!;
    assert.equal(JSON.parse(row.meta).source, "extension");
});

test("no stray audio is left on disk for finished sessions", () => {
    const root = rec.recorderRoot();
    const left: string[] = [];
    const walk = (d: string) => {
        for (const n of readdirSync(d, { withFileTypes: true })) {
            if (n.isDirectory()) walk(join(d, n.name));
            else if (n.name.endsWith(".part")) left.push(join(d, n.name));
        }
    };
    walk(root);
    // only the deliberately unfinished test sessions (nofirst, big) may still hold pieces
    assert.ok(left.every((p) => /sess-(nofirst01|big00000)/.test(p)), left.join("\n"));
});

test.after(async () => {
    app.close();
    asr.close();
    getDb().close();
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* Windows may still hold a file; the temp folder is cleaned later */
    }
});
