/**
 * meeting_caption_transcript.test.mts — live captions become the meeting's transcript, and stopping keeps the last words.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Real app, real store, real routes; a fake speech recognizer that answers /vad, /transcribe/window and /transcribe.
 * Pinned: the page's "stop" (DELETE /audio/session) waits for the caption loop to transcribe what is left and close the
 * last caption — sent on the caption stream before the DELETE answers — and only then releases the audio; the captions are
 * kept as ONE transcript row of the meeting (shown, minutes can be written from it, renamed speakers survive a rebuild);
 * a recording's transcript of the same meeting replaces it, and deleting that brings it back; deleting the captions'
 * transcript deletes the captions, so the next session does not bring them back.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-caption-transcript-"));
const pwFile = join(dir, "operator-password");
const PASSWORD = "caption-transcript-operator-password-32+";
writeFileSync(pwFile, PASSWORD, { mode: 0o600 });
process.env.SHINRAI_DB_PATH = join(dir, "c.db");
process.env.SHINRAI_BLOB_DIR = join(dir, "blobs");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SUPABASE_JWT_SECRET = "c".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "caption-transcript-moat-secret-0123456789";
process.env.SHINRAI_OPERATOR_BOOTSTRAP_EMAIL = "operator@captions.test";
process.env.SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE = pwFile;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_CAPTION_TICK_MS = "60";
process.env.SHINRAI_CAPTION_SEGMENT_MAX_MS = "60000";
delete process.env.SHINRAI_SPARK_URL;
delete process.env.SHINRAI_ASR_ENGINE;
delete process.env.SHINRAI_BRAIN_URL;
delete process.env.SHINRAI_MOAT_MINT_EXTERNAL;

const listen = async (srv: ReturnType<typeof createServer>) => {
    await new Promise<void>((r) => srv.listen(0, "127.0.0.1", () => r()));
    return `http://127.0.0.1:${(srv.address() as { port: number }).port}`;
};
const drain = async (req: import("node:http").IncomingMessage) => {
    for await (const _ of req) void _;
};

// ── fake speech recognizer ──────────────────────────────────────────────────────────────────────────────────────────
/** What the next caption windows say; the LAST window can be held until the test lets it go. */
let windowText = "We should ship";
let holdWindow: Promise<void> | null = null;
let windowsAsked = 0;
const asr = createServer(async (req, res) => {
    await drain(req);
    res.writeHead(200, { "content-type": "application/json" });
    if (req.url === "/vad") {
        res.end(JSON.stringify({ has_speech: true, duration_s: 1, speech_s: 1, speech_ratio: 1, trailing_silence_s: 0, segments: [{ start: 0, end: 1 }] }));
        return;
    }
    if (req.url === "/transcribe/window") {
        windowsAsked += 1;
        // What this window says is fixed when it is asked (the audio it carries), not when it is answered.
        const said = windowText;
        if (holdWindow) await holdWindow;
        res.end(JSON.stringify({ language: "en", model: "fake-window", text: said, segments: [{ start: 0, end: 2, text: said }] }));
        return;
    }
    // a whole recording
    res.end(
        JSON.stringify({
            language: "en",
            duration_s: 4,
            model: "fake-asr",
            diarization: "none",
            speakers: ["S1"],
            text: "The recording says we ship on Friday.",
            segments: [{ start: 0, end: 4, speaker: "S1", text: "The recording says we ship on Friday." }],
        }),
    );
});
process.env.SHINRAI_ASR_URL = await listen(asr);

const genius = createServer(async (req, res) => {
    await drain(req);
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ choices: [{ message: { content: "## Summary\n- Ship on Friday." } }] }));
});
process.env.SHINRAI_GENIUS_URL = `${await listen(genius)}/v1`;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { buildApp } = await import("../../src/app.ts");
const { captionTranscriptId, segmentsFromCaptions } = await import("../../src/routes/meetings.ts");

const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${(app.address() as { port: number }).port}`;
const TENANT = "tenant-corp-0001";

const login = await fetch(`${BE}/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-shinrai-product": "corporate" },
    body: JSON.stringify({ email: "operator@captions.test", password: PASSWORD, product: "corporate" }),
});
assert.equal(login.status, 200);
const corp = { Authorization: `Bearer ${((await login.json()) as { token: string }).token}`, "x-shinrai-product": "corporate" };
const ns = () => getDb().open(TENANT, "corporate");
const metaOf = (row: { meta: string }) => JSON.parse(row.meta || "{}") as Record<string, unknown>;
const until = async (cond: () => boolean, what: string, ms = 8000) => {
    const t0 = Date.now();
    while (!cond() && Date.now() - t0 < ms) await new Promise((r) => setTimeout(r, 20));
    assert.ok(cond(), `timed out waiting for: ${what}`);
};

/** Open a caption stream and collect its frames. */
function openCaptions(meetingId: string, session: string) {
    const frames: Record<string, unknown>[] = [];
    const ctrl = new AbortController();
    const ready = fetch(`${BE}/agent/meetings/${meetingId}/captions?session=${session}&lang=en`, { headers: corp, signal: ctrl.signal }).then(async (res) => {
        assert.equal(res.status, 200);
        const reader = res.body!.getReader();
        const dec = new TextDecoder();
        let buf = "";
        void (async () => {
            try {
                for (;;) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    buf += dec.decode(value, { stream: true });
                    let cut: number;
                    while ((cut = buf.indexOf("\n\n")) !== -1) {
                        const line = buf.slice(0, cut).split("\n").find((l) => l.startsWith("data: "));
                        buf = buf.slice(cut + 2);
                        if (line) frames.push(JSON.parse(line.slice(6)) as Record<string, unknown>);
                    }
                }
            } catch {
                /* aborted */
            }
        })();
    });
    return { frames, ready, close: () => ctrl.abort() };
}

let seq = 0;
async function sendAudio(meetingId: string, session: string, n = 3) {
    for (let i = 0; i < n; i++) {
        const r = await fetch(`${BE}/agent/meetings/${meetingId}/audio/chunk?session=${session}&seq=${seq++}`, {
            method: "POST",
            headers: { ...corp, "content-type": "application/octet-stream" },
            body: Buffer.alloc(3200, 7),
        });
        assert.equal(r.status, 202);
    }
}
const stopSession = (meetingId: string, session: string) =>
    fetch(`${BE}/agent/meetings/${meetingId}/audio/session?session=${session}&lang=en`, { method: "DELETE", headers: corp });

test("stopping waits for the last words: the final caption arrives before the stop answers, and nothing is lost", async () => {
    const M = "ev-captions-1";
    const S = "session-capt-0001";
    windowText = "We should ship";
    const cap = openCaptions(M, S);
    await cap.ready;
    await sendAudio(M, S);
    await until(() => cap.frames.some((f) => f.type === "caption_partial"), "a partial caption");
    // A window is still being transcribed when the person says the last words and presses Stop. Those words arrive while
    // the loop is busy: the stop must wait for it, then transcribe them, before the audio is released.
    let release!: () => void;
    holdWindow = new Promise<void>((r) => (release = r));
    const asked = windowsAsked;
    await sendAudio(M, S);
    await until(() => windowsAsked > asked, "a window is being transcribed");
    windowText = "We should ship on Friday";
    await sendAudio(M, S); // the last words, sent while that window is still out
    const stopping = stopSession(M, S);
    await new Promise((r) => setTimeout(r, 100));
    holdWindow = null;
    release();
    const r = await stopping;
    assert.equal(r.status, 200);
    // The stream is still open after the stop answered, so the final sent before that answer reaches it.
    await until(() => cap.frames.some((f) => f.type === "caption_final"), "the final caption on the open stream");
    const finals = cap.frames.filter((f) => f.type === "caption_final");
    assert.equal(finals.length, 1, "one final, on the stream that was still open");
    assert.equal(finals[0]!.text, "We should ship on Friday", "the last words are in it");
    cap.close();

    // ...and the captions are now the meeting's transcript.
    const row = ns().getFile(captionTranscriptId(M));
    assert.ok(row, "a transcript row for the meeting");
    const m = metaOf(row);
    assert.equal(m.meeting_id, M);
    assert.equal(m.source, "live_captions");
    assert.equal(m.superseded, undefined);
    assert.deepEqual((m.segments as { text: string }[]).map((s) => s.text), ["We should ship on Friday"]);
    // the transcript route and minutes both find it
    const t = await fetch(`${BE}/agent/meetings/${M}/transcript`, { headers: corp });
    assert.equal(t.status, 200);
    assert.equal(((await t.json()) as { source: string }).source, "recording", "served from the stored transcript row");
    const g = await fetch(`${BE}/agent/meetings/${M}/minutes/generate`, {
        method: "POST",
        headers: { ...corp, "content-type": "application/json" },
        body: JSON.stringify({ title: "Captions only", locale: "en" }),
    });
    assert.equal(g.status, 200, "minutes can be written from a captioned meeting");
    // stopping twice is harmless and makes no second row
    assert.equal((await stopSession(M, S)).status, 200);
    assert.equal(ns().listFiles().filter((f) => f.kind === "transcript" && metaOf(f).meeting_id === M).length, 1);
});

test("a second caption session of the meeting replaces the row (one transcript), keeping renamed speakers", async () => {
    const M = "ev-captions-1";
    const id = captionTranscriptId(M);
    const speaker = (metaOf(ns().getFile(id)!).speakers as string[])[0]!;
    const p = await fetch(`${BE}/agent/meetings/${M}/speakers`, {
        method: "PATCH",
        headers: { ...corp, "content-type": "application/json" },
        body: JSON.stringify({ overrides: { [speaker]: "Sato" } }),
    });
    assert.equal(p.status, 200);
    const S = "session-capt-0002";
    windowText = "Next we review the budget";
    const cap = openCaptions(M, S);
    await cap.ready;
    await sendAudio(M, S);
    await until(() => cap.frames.some((f) => f.type === "caption_partial"), "a partial in the second session");
    assert.equal((await stopSession(M, S)).status, 200);
    cap.close();
    const rows = ns().listFiles().filter((f) => f.kind === "transcript" && metaOf(f).meeting_id === M);
    assert.equal(rows.length, 1, "still one transcript row");
    const m = metaOf(rows[0]!);
    const texts = (m.segments as { text: string; start: number }[]).map((s) => s.text);
    assert.deepEqual(texts, ["We should ship on Friday", "Next we review the budget"], "sessions laid end to end, in order");
    const starts = (m.segments as { start: number }[]).map((s) => s.start);
    assert.ok(starts[1]! >= starts[0]!, "the second session does not start before the first");
    assert.equal((m.speaker_overrides as Record<string, { display_name: string | null }>)[speaker]?.display_name, "Sato", "the name given before is kept");
});

test("a recording of the same meeting replaces the captions' transcript; deleting it brings the captions back", async () => {
    const M = "ev-captions-1";
    const id = captionTranscriptId(M);
    const up = await fetch(`${BE}/agent/meetings/${M}/audio?filename=meeting.webm`, {
        method: "POST",
        headers: { ...corp, "content-type": "audio/webm" },
        body: Buffer.alloc(4096, 1),
    });
    assert.equal(up.status, 202);
    await until(() => metaOf(ns().getFile(id)!).superseded === true, "the captions' transcript is set aside");
    const shown = ns()
        .listFiles()
        .filter((f) => f.kind === "transcript" && metaOf(f).meeting_id === M && metaOf(f).superseded !== true);
    assert.equal(shown.length, 1);
    assert.notEqual(shown[0]!.file_id, id, "the recording's transcript is the one shown");

    const del = await fetch(`${BE}/agent/files/${shown[0]!.file_id}`, { method: "DELETE", headers: corp });
    assert.equal(del.status, 204);
    await until(() => metaOf(ns().getFile(id)!).superseded !== true, "the captions' transcript is shown again");
});

test("captions of a meeting that already has a recording's transcript are kept, but set aside", async () => {
    const M = "ev-captions-2";
    const up = await fetch(`${BE}/agent/meetings/${M}/audio?filename=meeting.webm`, {
        method: "POST",
        headers: { ...corp, "content-type": "audio/webm" },
        body: Buffer.alloc(4096, 1),
    });
    assert.equal(up.status, 202);
    await until(() => ns().listFiles().some((f) => f.kind === "transcript" && metaOf(f).meeting_id === M), "the recording's transcript");
    const S = "session-capt-0003";
    windowText = "Captions during a recorded meeting";
    const cap = openCaptions(M, S);
    await cap.ready;
    await sendAudio(M, S);
    await until(() => cap.frames.some((f) => f.type === "caption_partial"), "a partial");
    assert.equal((await stopSession(M, S)).status, 200);
    cap.close();
    const row = ns().getFile(captionTranscriptId(M));
    assert.ok(row);
    assert.equal(metaOf(row).superseded, true);
    assert.equal(metaOf(row).brain, "superseded");
});

test("deleting the captions' transcript deletes the captions: the next session starts from nothing", async () => {
    const M = "ev-captions-1";
    const id = captionTranscriptId(M);
    assert.ok(ns().listTranscriptSegments(M).length > 0);
    const del = await fetch(`${BE}/agent/files/${id}`, { method: "DELETE", headers: corp });
    assert.equal(del.status, 204);
    assert.equal(ns().listTranscriptSegments(M).length, 0, "the caption lines went with it");
    const S = "session-capt-0004";
    windowText = "A fresh start";
    const cap = openCaptions(M, S);
    await cap.ready;
    await sendAudio(M, S);
    await until(() => cap.frames.some((f) => f.type === "caption_partial"), "a partial");
    assert.equal((await stopSession(M, S)).status, 200);
    cap.close();
    const m = metaOf(ns().getFile(id)!);
    assert.deepEqual((m.segments as { text: string }[]).map((s) => s.text), ["A fresh start"]);
});

test("closing the caption stream without a stop still keeps the captions as the transcript", async () => {
    const M = "ev-captions-3";
    const S = "session-capt-0005";
    windowText = "Tab closed mid meeting";
    const cap = openCaptions(M, S);
    await cap.ready;
    await sendAudio(M, S);
    await until(() => cap.frames.some((f) => f.type === "caption_partial"), "a partial");
    cap.close();
    await until(() => ns().getFile(captionTranscriptId(M)) !== null, "the transcript row after the stream closed");
    assert.deepEqual((metaOf(ns().getFile(captionTranscriptId(M))!).segments as { text: string }[]).map((s) => s.text), ["Tab closed mid meeting"]);
});

test("caption lines of several sessions are laid end to end by when each session began", () => {
    const row = (session: string, start: number, end: number, text: string, at: string) => ({
        tenant_id: TENANT,
        product: "corporate" as const,
        meeting_id: "m",
        segment_id: `${session}-${start}`,
        speaker_id: null,
        participant_id: session,
        text,
        start_time: start,
        end_time: end,
        confidence: null,
        status: "final" as const,
        engine: "",
        created_at: at,
    });
    const segs = segmentsFromCaptions([
        row("b", 0, 3, "second session", "2026-11-13T10:05:00Z"),
        row("a", 4, 6, "first, later", "2026-11-13T10:00:05Z"),
        row("a", 0, 2, "first", "2026-11-13T10:00:01Z"),
        row("a", 7, 7, "   ", "2026-11-13T10:00:09Z"),
    ]);
    assert.deepEqual(
        segs.map((s) => [s.text, s.start, s.end, s.speaker]),
        [
            ["first", 0, 2, "S1"],
            ["first, later", 4, 6, "S1"],
            ["second session", 7, 10, "S1"],
        ],
    );
});

test.after(() => {
    app.closeAllConnections();
    app.close();
    asr.closeAllConnections();
    asr.close();
    genius.close();
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
