/**
 * meet_transcripts.test.mts — Google Meet's own transcripts are imported as SHINRAI meeting transcripts.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The real importer against a fake Meet REST API that counts its calls; the real writer against a temporary store.
 * Pinned: who said what and when survives; the transcript lands on the calendar event of the same Meet code; a meeting
 * still running, a transcript still being made, or one already imported is left alone; missing permission, a disabled API
 * and other refusals become a status the page can explain — never an exception.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-meet-"));
process.env.SHINRAI_DB_PATH = join(dir, "m.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_BLOB_DIR = join(dir, "blobs");
process.env.SHINRAI_GBRAIN_URL = "http://127.0.0.1:9";

// ── fake Meet API ────────────────────────────────────────────────────────────────────────────────────────────────────
const calls: string[] = [];
let refuse: { status: number; body: unknown } | null = null;
const T0 = "2026-10-27T05:00:00.000Z";
const at = (s: number) => new Date(Date.parse(T0) + s * 1000).toISOString();
const routes: Record<string, (q: URLSearchParams) => unknown> = {
    "/v2/conferenceRecords": () => ({
        conferenceRecords: [
            { name: "conferenceRecords/running", startTime: at(0), space: "spaces/s1" }, // no endTime: still going
            { name: "conferenceRecords/c1", startTime: T0, endTime: at(1800), space: "spaces/s1" },
        ],
    }),
    "/v2/conferenceRecords/c1/transcripts": () => ({
        transcripts: [
            { name: "conferenceRecords/c1/transcripts/t1", state: "FILE_GENERATED" },
            { name: "conferenceRecords/c1/transcripts/t-live", state: "STARTED" },
        ],
    }),
    "/v2/conferenceRecords/c1/participants": () => ({
        participants: [
            { name: "conferenceRecords/c1/participants/p1", signedinUser: { displayName: "佐藤 太郎", user: "users/1" } },
            { name: "conferenceRecords/c1/participants/p2", anonymousUser: { displayName: "Guest Mei" } },
        ],
    }),
    "/v2/spaces/s1": () => ({ meetingCode: "abc-mnop-xyz", meetingUri: "https://meet.google.com/abc-mnop-xyz" }),
    "/v2/conferenceRecords/c1/transcripts/t1/entries": (q) =>
        q.get("pageToken") === "p2"
            ? { transcriptEntries: [{ participant: "conferenceRecords/c1/participants/p3", text: "I will send the minutes.", languageCode: "en-US", startTime: at(70), endTime: at(75) }] }
            : {
                  transcriptEntries: [
                      { participant: "conferenceRecords/c1/participants/p2", text: "Can we move the launch to Friday?", languageCode: "en-US", startTime: at(30), endTime: at(34) },
                      { participant: "conferenceRecords/c1/participants/p1", text: "はい、金曜日で大丈夫です。", languageCode: "ja-JP", startTime: at(10), endTime: at(14) },
                      { participant: "conferenceRecords/c1/participants/p1", text: "   ", startTime: at(40) },
                  ],
                  nextPageToken: "p2",
              },
};
const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    calls.push(`${url.pathname}${url.search}`);
    const send = (code: number, o: unknown) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(o));
    };
    if (req.headers.authorization !== "Bearer tok") return send(401, { error: { message: "no token" } });
    if (refuse) return send(refuse.status, refuse.body);
    const r = routes[url.pathname];
    return r ? send(200, r(url.searchParams)) : send(404, { error: { code: 404, message: "not found" } });
});
await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
process.env.SHINRAI_MEET_API_BASE = `http://127.0.0.1:${(server.address() as { port: number }).port}`;

const meet = await import("../../src/lib/google/meetTranscripts.ts");
const { GOOGLE_SCOPES } = await import("../../src/lib/google/config.ts");
const NOW = new Date("2026-10-27T09:00:00.000Z");
const EVENTS = [
    { event_id: "ev-weekly-old", title: "Weekly sync (last week)", starts_at: "2026-10-20T05:00:00.000Z", meet_url: "https://meet.google.com/abc-mnop-xyz" },
    { event_id: "ev-weekly", title: "Weekly sync", starts_at: "2026-10-27T05:00:00.000Z", meet_url: "https://meet.google.com/abc-mnop-xyz?authuser=0" },
    { event_id: "ev-other", title: "Other", starts_at: "2026-10-27T05:00:00.000Z", meet_url: "https://meet.google.com/zzz-zzzz-zzz" },
];
function deps(over: Partial<import("../../src/lib/google/meetTranscripts.ts").MeetImportDeps> = {}) {
    const stored: import("../../src/lib/google/meetTranscripts.ts").StoredTranscriptInput[] = [];
    const imported = new Set<string>();
    return {
        stored,
        imported,
        d: {
            token: async () => "tok",
            scopes: () => `openid email ${meet.MEET_SCOPE}`,
            calendarEvents: () => EVENTS,
            alreadyImported: (n: string) => imported.has(n),
            store: async (i: import("../../src/lib/google/meetTranscripts.ts").StoredTranscriptInput) => {
                stored.push(i);
                imported.add(i.source.transcript);
                return { meeting_id: i.meetingId };
            },
            now: () => NOW,
            ...over,
        },
    };
}

// ── pure parts ───────────────────────────────────────────────────────────────────────────────────────────────────────

test("entries become timed, named segments in time order; unnamed speakers are numbered; blanks are dropped", () => {
    const names = meet.participantNames([{ name: "p/1", signedinUser: { displayName: "Taro" } }, { name: "p/2" }]);
    const out = meet.segmentsFromEntries(
        [
            { participant: "p/2", text: "second", startTime: at(20), endTime: at(22), languageCode: "en-US" },
            { participant: "p/1", text: "first", startTime: at(5), endTime: at(9), languageCode: "en-US" },
            { participant: "p/x", text: "third", startTime: at(30), languageCode: "ja-JP" },
            { participant: "p/1", text: "  ", startTime: at(1) },
        ],
        names,
        T0,
    );
    assert.deepEqual(out.segments.map((s) => [s.start, s.speaker, s.text]), [[5, "Taro", "first"], [20, "Speaker 1", "second"], [30, "Speaker 2", "third"]]);
    assert.deepEqual(out.speakers, ["Taro", "Speaker 1", "Speaker 2"]);
    assert.equal(out.language, "en", "the language most of the speech is in");
    assert.equal(out.duration_s, 30);
    assert.match(out.full_text, /^Taro: first\nSpeaker 1: second/);
});

test("the Meet code is read from a link, and a conference is matched to the calendar event with that code closest in time", () => {
    assert.equal(meet.meetingCodeOf("https://meet.google.com/abc-mnop-xyz?authuser=0"), "abc-mnop-xyz");
    assert.equal(meet.meetingCodeOf("https://zoom.us/j/1"), "");
    assert.equal(meet.matchCalendarEvent("abc-mnop-xyz", T0, EVENTS)?.event_id, "ev-weekly", "a weekly meeting reuses its code");
    assert.equal(meet.matchCalendarEvent("abc-mnop-xyz", "2026-11-10T05:00:00.000Z", EVENTS), null, "no event that day");
    assert.equal(meet.matchCalendarEvent("", T0, EVENTS), null);
});

test("the permission is asked for at connect time", () => {
    assert.ok(GOOGLE_SCOPES.split(" ").includes(meet.MEET_SCOPE));
});

// ── the import ───────────────────────────────────────────────────────────────────────────────────────────────────────

test("an ended meeting's transcript is imported onto its calendar event — speakers named, pages followed, running ones left", async () => {
    calls.length = 0;
    const { d, stored } = deps();
    const r = await meet.importMeetTranscriptsWith(d);
    assert.equal(r.state, "ok");
    assert.equal(r.imported, 1);
    assert.equal(stored.length, 1, "only the finished transcript of the finished meeting");
    const s = stored[0]!;
    assert.equal(s.meetingId, "ev-weekly");
    assert.equal(s.title, "Weekly sync");
    assert.deepEqual(s.segments.map((x) => x.speaker), ["佐藤 太郎", "Guest Mei (guest)", "Speaker 1"]);
    assert.equal(s.segments[0]!.start, 10);
    assert.equal(s.segments.length, 3, "the second page of entries was read");
    assert.equal(s.source.transcript, "conferenceRecords/c1/transcripts/t1");
    assert.equal(s.source.meeting_code, "abc-mnop-xyz");
    assert.ok(calls[0]!.includes(encodeURIComponent('end_time>="2026-10-20T09:00:00.000Z"')), calls[0]);
    assert.ok(!calls.some((c) => c.includes("running/transcripts")), "a running meeting is not read");
    assert.ok(!calls.some((c) => c.includes("t-live/entries")), "a transcript still being made is not read");

    // the next check imports nothing more
    const again = await meet.importMeetTranscriptsWith(d);
    assert.equal(again.imported, 0);
    assert.equal(stored.length, 1);
});

test("no matching event: still imported, under its own meeting id", async () => {
    const { d, stored } = deps({ calendarEvents: () => [] });
    await meet.importMeetTranscriptsWith(d);
    assert.equal(stored[0]!.meetingId, "gmeet-abc-mnop-xyz-2026-10-27");
    assert.match(stored[0]!.title, /Google Meet abc-mnop-xyz 2026-10-27/);
});

test("not connected, or connected without the Meet permission: a status, and no call to Google", async () => {
    calls.length = 0;
    assert.equal((await meet.importMeetTranscriptsWith(deps({ scopes: () => null }).d)).state, "not_connected");
    assert.equal((await meet.importMeetTranscriptsWith(deps({ scopes: () => "openid email gmail.modify" }).d)).state, "needs_permission");
    assert.equal(calls.length, 0);
});

test("Google's refusals become a status: API not enabled, scope missing, anything else", async () => {
    refuse = { status: 403, body: { error: { code: 403, message: "Google Meet REST API has not been used in project 1 before or it is disabled.", status: "PERMISSION_DENIED", details: [{ reason: "SERVICE_DISABLED" }] } } };
    assert.equal((await meet.importMeetTranscriptsWith(deps().d)).state, "api_disabled");
    refuse = { status: 403, body: { error: { code: 403, message: "Request had insufficient authentication scopes.", details: [{ reason: "ACCESS_TOKEN_SCOPE_INSUFFICIENT" }] } } };
    assert.equal((await meet.importMeetTranscriptsWith(deps().d)).state, "needs_permission");
    refuse = { status: 500, body: { error: { message: "backend error" } } };
    const r = await meet.importMeetTranscriptsWith(deps().d);
    assert.equal(r.state, "unavailable");
    assert.match(r.message ?? "", /500/);
    refuse = null;
    const noToken = await meet.importMeetTranscriptsWith(deps({ token: async () => { throw new Error("expired login"); } }).d);
    assert.equal(noToken.state, "unavailable");
});

// ── the writer: stored like a transcript SHINRAI made itself ─────────────────────────────────────────────────────────

test("the writer stores a transcript row the Meetings page reads, marked with its Google source, and never twice", async () => {
    const { meetTranscriptWriter } = await import("../../src/routes/meetings.ts");
    const { segmentsFromTranscriptMeta } = await import("../../src/lib/meetingTranscript.ts");
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    const w = meetTranscriptWriter("tenant-meet", "corporate");
    const segments = [{ start: 10, end: 14, speaker: "佐藤 太郎", text: "はい、金曜日で大丈夫です。" }];
    assert.equal(w.alreadyImported("conferenceRecords/c1/transcripts/t1"), false);
    await w.store({
        tenant: "tenant-meet",
        product: "corporate",
        meetingId: "ev-weekly",
        title: "Weekly sync",
        language: "ja",
        duration_s: 14,
        speakers: ["佐藤 太郎"],
        segments,
        full_text: "佐藤 太郎: はい、金曜日で大丈夫です。",
        source: { conference: "conferenceRecords/c1", transcript: "conferenceRecords/c1/transcripts/t1", meeting_code: "abc-mnop-xyz", started_at: T0 },
    });
    const row = getDb().open("tenant-meet", "corporate").listFiles().find((f) => f.kind === "transcript")!;
    const metaObj = JSON.parse(row.meta) as Record<string, unknown>;
    // A document in Files since 2026-11-27 (lib/transcriptDocument.ts): its name is the meeting, the kind and the day.
    assert.match(row.name, /^Weekly sync — 文字起こし（\d{4}年\d{1,2}月\d{1,2}日）\.md$/);
    assert.equal(metaObj.blob_ext, ".md");
    assert.equal(metaObj.meeting_id, "ev-weekly");
    assert.equal(metaObj.source, "google_meet");
    assert.equal(metaObj.title, "Weekly sync");
    assert.deepEqual(segmentsFromTranscriptMeta("tenant-meet", "corporate", metaObj)?.map((s) => s.text), ["はい、金曜日で大丈夫です。"]);
    assert.equal(w.alreadyImported("conferenceRecords/c1/transcripts/t1"), true);
});

test("the paced import: corporate only, honours SHINRAI_MEET_IMPORT=0, and reports the last status", async () => {
    meet.forgetMeetImportState();
    const writer = { alreadyImported: () => false, store: async () => ({ meeting_id: "x" }) };
    assert.equal((await meet.importMeetTranscripts("t", "education", writer)).state, "off");
    process.env.SHINRAI_MEET_IMPORT = "0";
    assert.equal((await meet.importMeetTranscripts("t", "corporate", writer)).state, "off");
    delete process.env.SHINRAI_MEET_IMPORT;
    // a mailbox with no Google account: checked once, then the status is kept until the next interval
    const first = await meet.importMeetTranscripts("tenant-none", "corporate", writer, { now: () => NOW });
    assert.equal(first.state, "not_connected");
    assert.equal(meet.meetImportStatus("tenant-none", "corporate").state, "not_connected");
});

test.after(async () => {
    server.close();
    const { getDb } = await import("../../src/db/shinraiDb.ts");
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
