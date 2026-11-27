/**
 * meetingFollowUp.test.mts — a next meeting agreed in a transcript becomes a calendar DRAFT, and only one the
 * transcript itself supports.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * 2026-11-27: "Let's meet again next Tuesday at 3 pm" was in the transcript and nowhere else.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-followup-"));
process.env.SHINRAI_DB_PATH = join(dir, "f.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const SECRET = "follow-up-test-moat-secret-".padEnd(48, "x");
process.env.SHINRAI_MOAT_SECRET = SECRET;
delete process.env.SHINRAI_MOAT_MINT_EXTERNAL;
delete process.env.SHINRAI_MEETING_FOLLOW_UP;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { buildTranscriptIR, persistTranscriptBlob } = await import("../../src/lib/meetingTranscript.ts");
const { verifiedDraftBody } = await import("../../src/lib/moat.ts");
const F = await import("../../src/lib/meetingFollowUp.ts");

const ZONE = "Asia/Kolkata";
// The meeting: Thursday 26 Nov 2026, 18:00–19:00 in India (12:30–13:30 UTC). Tuesday 1 Dec is "next Tuesday".
const MEETING_START = new Date("2026-11-26T12:30:00Z");
const MEETING_END = new Date("2026-11-26T13:30:00Z");
const NOW = new Date("2026-11-26T13:35:00Z");
const LINES = [
    { start: 0, end: 5, speaker: "S1", text: "Thanks everyone, that covers the budget." },
    { start: 5, end: 9, speaker: "S2", text: "Shall we meet again to close the open items?" },
    { start: 9, end: 14, speaker: "S1", text: "Yes, let's meet again next Tuesday at 3 pm." },
    { start: 14, end: 18, speaker: "S2", text: "Works for me." },
];
const TEXT = LINES.map((l) => l.text).join("\n");
const ctx = { transcriptText: TEXT, meetingTitle: "Budget review", meetingAt: MEETING_START, meetingEnd: MEETING_END, zone: ZONE, now: NOW };
const GOOD = { found: true, title: "Budget review — open items", date: "2026-12-01", time: "15:00", duration_minutes: 30, quote: "let's meet again next Tuesday at 3 pm" };

test("only the lines that name a day or a time are shown, each with its neighbours", () => {
    const lines = F.schedulingLines(LINES);
    assert.deepEqual(lines, ["[0:05] S2: Shall we meet again to close the open items?", "[0:09] S1: Yes, let's meet again next Tuesday at 3 pm.", "[0:14] S2: Works for me."]);
    assert.deepEqual(F.schedulingLines([{ start: 0, end: 1, speaker: "S1", text: "No dates here at all." }]), []);
    assert.ok(F.DAY_OR_TIME.test("see you on Wednesday"), "full weekday names");
    assert.ok(F.DAY_OR_TIME.test("来週の火曜日の15時で"));
    assert.ok(F.DAY_OR_TIME.test("on 3rd December"));
});

test("clock times and weekdays are read from the quote itself", () => {
    assert.equal(F.quotedClockTime("next Tuesday at 3 pm"), "15:00");
    assert.equal(F.quotedClockTime("at 3:30 p.m."), "15:30");
    assert.equal(F.quotedClockTime("at 12 am"), "00:00");
    assert.equal(F.quotedClockTime("at 15:00 sharp"), "15:00");
    assert.equal(F.quotedClockTime("午後3時から"), "15:00");
    assert.equal(F.quotedClockTime("10時半に"), "10:30");
    assert.equal(F.quotedClockTime("next Tuesday"), null);
    assert.equal(F.quotedWeekday("next Tuesday at 3"), 2);
    assert.equal(F.quotedWeekday("on Wednesday"), 3);
    assert.equal(F.quotedWeekday("火曜日の15時"), 2);
    assert.equal(F.quotedWeekday("Monday or Tuesday"), null, "two days name none");
});

test("a local wall time becomes the right instant, across time zones and a DST change", () => {
    assert.equal(F.zonedWallToUtc("2026-12-01", "15:00", "Asia/Kolkata")!.toISOString(), "2026-12-01T09:30:00.000Z");
    assert.equal(F.zonedWallToUtc("2026-12-01", "15:00", "Asia/Tokyo")!.toISOString(), "2026-12-01T06:00:00.000Z");
    assert.equal(F.zonedWallToUtc("2026-03-09", "15:00", "America/New_York")!.toISOString(), "2026-03-09T19:00:00.000Z");
    assert.equal(F.zonedWallToUtc("2026-03-06", "15:00", "America/New_York")!.toISOString(), "2026-03-06T20:00:00.000Z");
    assert.equal(F.zonedWallToUtc("2026-12-01", "25:00", ZONE), null);
    assert.equal(F.zonedWallToUtc("1 Dec", "15:00", ZONE), null);
    const cal = F.calendarLines(MEETING_START, ZONE);
    assert.equal(cal.length, 15);
    assert.match(cal[0]!, /^Thursday,? 26 Nov 2026 = 2026-11-26 \(the meeting's day\)$/);
    assert.match(cal[5]!, /^Tuesday,? 1 Dec 2026 = 2026-12-01$/);
});

test("an answer the transcript supports becomes a candidate at the right instant", () => {
    const v = F.judgeFollowUp(GOOD, ctx);
    assert.ok(v.ok, JSON.stringify(v));
    assert.equal(v.candidate.starts_at, "2026-12-01T09:30:00.000Z");
    assert.equal(v.candidate.ends_at, "2026-12-01T10:00:00.000Z");
    assert.equal(v.candidate.title, "Budget review — follow-up", "named after the meeting, never by the model");
    const ja = F.judgeFollowUp(GOOD, { ...ctx, japanese: true });
    assert.ok(ja.ok && ja.candidate.title === "Budget review（次回）");
    // Live: the model quoted "3pm" for the transcript's "3 pm"; spacing and punctuation do not make it another quote.
    assert.ok(F.judgeFollowUp({ ...GOOD, quote: "Let's meet again, next Tuesday at 3pm" }, ctx).ok);
    // Live: it copied the line's label too ("S1: Right, let's meet…").
    const labelled = F.judgeFollowUp({ ...GOOD, quote: "[0:09] S1: Yes, let's meet again next Tuesday at 3 pm." }, ctx);
    assert.ok(labelled.ok && labelled.quote === "Yes, let's meet again next Tuesday at 3 pm.", JSON.stringify(labelled));
    assert.equal(F.spokenWords("S1: Right, let's meet"), "Right, let's meet");
    assert.equal(F.spokenWords("佐藤 太郎： 来週の火曜日"), "来週の火曜日");
    assert.equal(F.spokenWords("佐藤太郎：来週の火曜日"), "来週の火曜日");
    assert.equal(F.spokenWords("at 10:30 we meet"), "at 10:30 we meet", "a time inside the words is kept");
});

test("anything the transcript does not support is refused, with the reason", () => {
    const why = (a: Record<string, unknown>) => {
        const v = F.judgeFollowUp({ ...GOOD, ...a }, ctx);
        return v.ok ? "ok" : v.reason;
    };
    assert.equal(why({ found: false }), "no next meeting agreed");
    assert.equal(why({ quote: "let's meet next Wednesday at 3 pm" }), "the quote is not in the transcript");
    assert.equal(why({ date: "2026-12-02" }), "the date is not the weekday the quote names");
    assert.equal(why({ time: "14:00" }), "the quote says 15:00, the answer 14:00");
    assert.equal(why({ quote: "Shall we meet again to close the open items" }), "the quote names no day or time");
    const past = F.judgeFollowUp({ ...GOOD, quote: "let's meet again next Tuesday at 3 pm" }, { ...ctx, now: new Date("2026-12-05T00:00:00Z") });
    assert.equal(past.ok ? "ok" : past.reason, "the time has already passed");
    const tomorrow = { ...ctx, transcriptText: "Let's continue tomorrow at 10:00." };
    const tm = F.judgeFollowUp({ ...GOOD, quote: "continue tomorrow at 10:00", date: "2026-11-28", time: "10:00" }, tomorrow);
    assert.equal(tm.ok ? "ok" : tm.reason, "'tomorrow' is not the day after the meeting");
    assert.ok(F.judgeFollowUp({ ...GOOD, quote: "continue tomorrow at 10:00", date: "2026-11-27", time: "10:00" }, tomorrow).ok);
});

/* ── the whole look, with a stand-in model, the real signer and the real store ─────────────────────────────── */

let seq = 0;
function transcript(segments = LINES, product: "corporate" | "education" = "corporate") {
    const tenant = `tenant-fu-${++seq}`;
    const id = `transcript_fu${seq}`;
    const ir = buildTranscriptIR({ meetingId: `adhoc-${seq}`, language: "en", duration_s: 3600, diarization: "pyannote", asr_model: "w", speakers: ["S1", "S2"], segments, full_text: "" });
    const meta = persistTranscriptBlob(tenant, product, id, ir);
    getDb().open(tenant, product).insertFile({ file_id: id, name: `transcript:adhoc-${seq}`, kind: "transcript", folder: "/transcripts", size_bytes: 1, meta: JSON.stringify({ ...meta, title: "Budget review" }) });
    // created_at is when the row was written: the meeting ended just before.
    return { tenant, id, product };
}
function deps(answer: unknown, asked: { n: number }) {
    return {
        ask: async () => {
            asked.n += 1;
            if (answer instanceof Error) throw answer;
            return JSON.stringify(answer);
        },
        now: () => new Date(Date.now() + 60_000),
        zone: ZONE,
    };
}
function nextTuesdayAt3() {
    // The test runs on any day: name the Tuesday after the row's own day, in the zone.
    const today = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
    const [y, m, d] = today.split("-").map(Number);
    for (let i = 1; i <= 7; i++) {
        const day = new Date(Date.UTC(y!, m! - 1, d! + i));
        if (day.getUTCDay() === 2) return day.toISOString().slice(0, 10);
    }
    throw new Error("unreachable");
}

test("an agreed next meeting leaves ONE signed calendar draft that invites nobody, a note, and a record on the transcript", async () => {
    const t = transcript();
    const asked = { n: 0 };
    const out = await F.suggestNextMeeting(t.tenant, "corporate", t.id, deps({ ...GOOD, date: nextTuesdayAt3() }, asked));
    assert.equal(out, "draft");
    const h = getDb().open(t.tenant, "corporate");
    const drafts = h.listDrafts("pending");
    assert.equal(drafts.length, 1);
    assert.equal(drafts[0]!.action_kind, "calendar_create_event");
    const body = verifiedDraftBody(drafts[0]!.token, { secret: SECRET });
    assert.ok(body, "the token verifies under the moat secret: approving it can land");
    assert.equal(body.attendees, "");
    assert.equal(body.title, "Budget review — follow-up");
    assert.match(body.notes, /meeting "Budget review".*"let's meet again next Tuesday at 3 pm"/s);
    assert.match(body.notes, /会議「Budget review」/);
    assert.ok(Date.parse(drafts[0]!.expires_at) > Date.now() + 3600_000, "it does not expire before anyone opens Approvals");
    const meta = JSON.parse(h.getFile(t.id)!.meta);
    assert.equal(meta.follow_up.result, "draft");
    assert.equal(meta.follow_up.draft_id, drafts[0]!.draft_id);
    const note = h.listTurns("dock-calendar");
    assert.equal(note.at(-1)!.role, "assistant");
    assert.match(note.at(-1)!.content, /Approvals/);
    // Once per transcript text: looking again asks nothing and mints nothing.
    assert.equal(await F.suggestNextMeeting(t.tenant, "corporate", t.id, deps(GOOD, asked)), "skipped");
    assert.equal(asked.n, 1);
    assert.equal(h.listDrafts("pending").length, 1);
});

test("no day or time in the transcript: the model is not asked; a refused answer is stored and nothing is minted", async () => {
    const quiet = transcript([{ start: 0, end: 3, speaker: "S1", text: "Thanks, that is all for now." }]);
    const asked = { n: 0 };
    assert.equal(await F.suggestNextMeeting(quiet.tenant, "corporate", quiet.id, deps(GOOD, asked)), "none");
    assert.equal(asked.n, 0);
    const t = transcript();
    assert.equal(await F.suggestNextMeeting(t.tenant, "corporate", t.id, deps({ ...GOOD, quote: "see you on Friday at 9 am" }, asked)), "refused");
    const h = getDb().open(t.tenant, "corporate");
    assert.equal(h.listDrafts("pending").length, 0);
    assert.equal(JSON.parse(h.getFile(t.id)!.meta).follow_up.reason, "the quote is not in the transcript");
});

test("when the model is away nothing is stored, so the next look tries again; Education and the off switch never look", async () => {
    const t = transcript();
    const asked = { n: 0 };
    assert.equal(await F.suggestNextMeeting(t.tenant, "corporate", t.id, deps(new Error("down"), asked)), "failed");
    assert.equal(JSON.parse(getDb().open(t.tenant, "corporate").getFile(t.id)!.meta).follow_up, undefined);
    assert.equal(await F.suggestNextMeeting(t.tenant, "corporate", t.id, deps({ ...GOOD, date: nextTuesdayAt3() }, asked)), "draft");
    const edu = transcript(LINES, "education");
    assert.equal(await F.suggestNextMeeting(edu.tenant, "education", edu.id, deps(GOOD, asked)), "skipped");
    process.env.SHINRAI_MEETING_FOLLOW_UP = "0";
    try {
        const off = transcript();
        assert.equal(await F.suggestNextMeeting(off.tenant, "corporate", off.id, deps(GOOD, asked)), "skipped");
    } finally {
        delete process.env.SHINRAI_MEETING_FOLLOW_UP;
    }
});

/* ── transcripts made before the look existed ─────────────────────────────────────────────────────────────────── */

test("a recent meeting transcript nobody looked at is due; one looked at, set aside, a week old or a recording is not", () => {
    const now = Date.parse("2026-11-27T10:00:00Z");
    const row = (meta: Record<string, unknown>, created_at = "2026-11-23T16:10:27.502Z", kind = "transcript") => ({ kind, created_at, meta: JSON.stringify(meta) });
    assert.equal(F.followUpDue(row({ brain: "indexed" }), now), true);
    assert.equal(F.followUpDue(row({ follow_up: { result: "none" } }), now), false);
    assert.equal(F.followUpDue(row({ superseded: true }), now), false);
    assert.equal(F.followUpDue(row({}, "2026-11-20T09:59:00Z"), now), false, "more than a week old");
    assert.equal(F.followUpDue(row({}, "2026-11-20T10:01:00Z"), now), true, "just under a week");
    assert.equal(F.followUpDue(row({}, "2026-11-23T16:10:27.502Z", "recording"), now), false);
    assert.equal(F.followUpDue(row({}, "not a date"), now), false);
});

test("the catch-up looks at a transcript the Brain held before the look existed; one older than a week is left alone", async () => {
    // 2026-11-27: the 23 Nov transcript was indexed before the look existed, and nothing ever looked at it — the look ran
    // only when a transcript was first indexed, and the catch-up only listed transcripts the Brain did not hold.
    delete process.env.SHINRAI_BRAIN_URL; // no Brain: what the Brain holds is not what decides this
    const { catchUpTranscriptBrainIndex } = await import("../../src/lib/transcriptBrainIndex.ts");
    const { writeTranscriptDocument } = await import("../../src/lib/transcriptDocument.ts");
    const indexed = (segments: typeof LINES, created_at?: string) => {
        const t = transcript(segments);
        const h = getDb().open(t.tenant, "corporate");
        const row = h.getFile(t.id)!;
        h.deleteFile(t.id);
        h.insertFile({ ...row, ...(created_at ? { created_at } : {}), meta: JSON.stringify({ ...JSON.parse(row.meta), brain: "indexed" }) });
        // Its document is current too, so nothing but the look itself has a reason to touch it.
        assert.equal(writeTranscriptDocument(t.tenant, "corporate", t.id, ZONE), "written");
        return t;
    };
    const quiet = indexed([{ start: 0, end: 3, speaker: "S1", text: "Hello, how are you?" }]);
    const old = indexed([{ start: 0, end: 3, speaker: "S1", text: "Hello again." }], new Date(Date.now() - 8 * 86_400_000).toISOString());
    const timed = indexed([{ start: 0, end: 4, speaker: "S1", text: "TIMED-MARKER let's meet again on Friday at 11 am." }]);
    const since = new Date(Date.now() - F.FOLLOW_UP_FRESH_MS).toISOString();
    assert.equal(getDb().listTranscriptRowsWithoutFollowUp(since).some((r) => r.file_id === old.id), false, "a week old: not even listed");
    // A stand-in model, away: the quiet transcript is decided without it, the one naming a time asks it and stores nothing.
    const askedAbout: string[] = [];
    const away = {
        ask: async (messages: unknown) => {
            askedAbout.push(JSON.stringify(messages));
            throw new Error("away");
        },
        now: () => new Date(Date.now() + 60_000),
        zone: ZONE,
    };
    await catchUpTranscriptBrainIndex({ followUpDeps: away });
    const metaOf = (t: { tenant: string; id: string }) => JSON.parse(getDb().open(t.tenant, "corporate").getFile(t.id)!.meta);
    assert.equal(metaOf(quiet).follow_up?.result, "none", "looked at: nothing in it names a day or a time");
    assert.equal(metaOf(old).follow_up, undefined);
    assert.ok(askedAbout.some((m) => m.includes("TIMED-MARKER")), "the model the catch-up was given is the one asked");
    assert.equal(askedAbout.some((m) => m.includes("Hello")), false, "nothing to ask about the others");
    assert.equal(metaOf(timed).follow_up, undefined, "the model was away: the next sweep asks again");
    assert.equal(getDb().listTranscriptRowsWithoutFollowUp(since).some((r) => r.file_id === quiet.id), false);
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
