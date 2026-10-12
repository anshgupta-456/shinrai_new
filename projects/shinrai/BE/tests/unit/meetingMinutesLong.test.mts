// Minutes of a LONG meeting: nothing the model is never shown can end up in the minutes.
//
// The old generator cut the formatted transcript at 20,000 characters and sent only that. At ordinary speaking rates
// that is the first ~22 minutes of an English meeting (and a bit under an hour of Japanese): a meeting any longer had its
// END silently dropped from the "canonical record" — and the end is where decisions and action items live. A transcript
// that does not fit one call is now read in parts, the parts' working notes are merged, and the minutes are written from
// the merged notes. A part that cannot be read makes the whole result a loud review draft, never a quiet gap.
//
// Run: node --experimental-strip-types --test tests/unit/meetingMinutesLong.test.mts

import assert from "node:assert/strict";
import { test } from "node:test";
import {
    MINUTES_CHUNK_CAP,
    MINUTES_SINGLE_CALL_CAP,
    formatTranscriptForMinutes,
    generateMeetingMinutes,
    planMinutesParts,
    type TranscriptSegment,
} from "../../src/lib/meetingMinutes.ts";

type Msg = { role: "system" | "user"; content: string };
interface Call {
    kind: "notes" | "final";
    user: string;
}
const MARK = /MARK-[A-Z0-9]+/g;

/** A model that is faithful: it writes down every MARK-xxx token it was shown, and says which kind of pass it was. */
function faithful(log: Call[], hooks: { failOn?: (call: Call, n: number) => "throw" | "empty" | undefined } = {}) {
    return async (msgs: Msg[]): Promise<string> => {
        const sys = msgs[0]!.content;
        const user = msgs[1]!.content;
        const call: Call = { kind: /working notes/i.test(sys) ? "notes" : "final", user };
        log.push(call);
        const verdict = hooks.failOn?.(call, log.length);
        if (verdict === "throw") throw new Error("model fell over");
        if (verdict === "empty") return "   ";
        const marks = [...new Set(user.match(MARK) ?? [])];
        return call.kind === "notes"
            ? `## Decisions\n${marks.map((m) => `- ${m}`).join("\n")}\n## Facts\n- notes`
            : `## Summary\nthe minutes\n## Decisions\n${marks.map((m) => `- ${m}`).join("\n")}`;
    };
}

const para = (i: number, extra = "") => `Segment ${i}: ${"we talked about the plant schedule and the vendor. ".repeat(14)}${extra}`;
/** `count` segments of ~700 characters each; the ones named in `marks` carry a unique marker. */
function meeting(count: number, marks: Record<number, string> = {}): TranscriptSegment[] {
    return Array.from({ length: count }, (_, i) => ({
        speaker: i % 2 === 0 ? "Akaksha" : "Kenji",
        start: i * 20,
        end: i * 20 + 15,
        text: para(i, marks[i] ? ` ${marks[i]}` : ""),
    }));
}
const base = { meetingTitle: "Plant review", locale: "en" as const };

test("a meeting that fits one call is still one call with the whole transcript (unchanged behaviour)", async () => {
    const log: Call[] = [];
    const segs = meeting(10, { 9: "MARK-LAST" });
    const out = await generateMeetingMinutes({ ...base, segments: segs, complete: faithful(log) });
    assert.equal(log.length, 1);
    assert.equal(log[0]!.kind, "final");
    assert.ok(log[0]!.user.includes(formatTranscriptForMinutes(segs)));
    assert.match(out, /MARK-LAST/);
});

test("a long meeting: every part reaches the model, the END included, and the minutes are written from all of it", async () => {
    const log: Call[] = [];
    const segs = meeting(120, { 0: "MARK-FIRST", 59: "MARK-MIDDLE", 119: "MARK-LAST" });
    assert.ok(formatTranscriptForMinutes(segs).length === MINUTES_SINGLE_CALL_CAP, "this meeting is over the old cap");
    const out = await generateMeetingMinutes({ ...base, segments: segs, complete: faithful(log) });
    const notes = log.filter((c) => c.kind === "notes");
    const finals = log.filter((c) => c.kind === "final");
    assert.ok(notes.length >= 5, `read in parts (${notes.length})`);
    assert.equal(finals.length, 1, "one final pass");
    assert.equal(log[log.length - 1]!.kind, "final", "the final pass comes last");
    for (const m of ["MARK-FIRST", "MARK-MIDDLE", "MARK-LAST"]) {
        assert.equal(notes.filter((c) => c.user.includes(m)).length, 1, `${m} is read in exactly one part`);
        assert.ok(finals[0]!.user.includes(m), `${m} reaches the final pass`);
        assert.match(out, new RegExp(m), `${m} is in the minutes`);
    }
});

test("parts are cut between segments, none is over the cap, and together they hold every segment exactly once", () => {
    const segs = meeting(120);
    const parts = planMinutesParts(segs);
    assert.ok(parts.length > 1);
    for (const p of parts) assert.ok(p.length <= MINUTES_CHUNK_CAP, `part is ${p.length} chars`);
    const lines = parts.flatMap((p) => p.split("\n"));
    assert.equal(lines.length, 120, "no segment was split or lost");
    for (let i = 0; i < 120; i += 1) {
        assert.equal(lines.filter((l) => l.includes(`Segment ${i}:`)).length, 1, `segment ${i} appears once`);
    }
    assert.equal(planMinutesParts(meeting(10)).length, 1);
});

test("one segment longer than a part is still read, in pieces", () => {
    const parts = planMinutesParts([{ speaker: "S1", start: 0, end: 1, text: `MARK-HEAD ${"x".repeat(40_000)} MARK-TAIL` }]);
    assert.ok(parts.length >= 3);
    for (const p of parts) assert.ok(p.length <= MINUTES_CHUNK_CAP);
    assert.ok(parts[0]!.includes("MARK-HEAD") && parts[parts.length - 1]!.includes("MARK-TAIL"), "head and tail both survive");
});

test("each part is told which part it is, and the notes are merged in order", async () => {
    const log: Call[] = [];
    await generateMeetingMinutes({ ...base, segments: meeting(120, { 5: "MARK-A1", 110: "MARK-Z9" }), complete: faithful(log) });
    const notes = log.filter((c) => c.kind === "notes");
    notes.forEach((c, i) => assert.match(c.user, new RegExp(`part: ${i + 1} of ${notes.length}`)));
    const final = log[log.length - 1]!.user;
    assert.ok(final.indexOf("MARK-A1") < final.indexOf("MARK-Z9"), "earlier parts come first in the merged notes");
});

test("the final pass is told that early action items count as much as late ones", async () => {
    const log: Call[] = [];
    await generateMeetingMinutes({ ...base, segments: meeting(120), complete: faithful(log) });
    const final = log[log.length - 1]!.user;
    assert.match(final, /Carry EVERY action item/);
    assert.match(final, /early parts count exactly as much as late ones/);
    // ...and a meeting that fits one call is not told any of it.
    const short: Call[] = [];
    await generateMeetingMinutes({ ...base, segments: meeting(10), complete: faithful(short) });
    assert.ok(!/Carry EVERY action item/.test(short[0]!.user));
});

test("meeting notes taken during the call go to the final pass, once", async () => {
    const log: Call[] = [];
    await generateMeetingMinutes({ ...base, segments: meeting(120), notes: "MARK-NOTE kenji owns the vendor call", complete: faithful(log) });
    assert.equal(log.filter((c) => c.user.includes("MARK-NOTE")).length, 1);
    assert.ok(log[log.length - 1]!.user.includes("MARK-NOTE"));
});

test("a part the model cannot read makes a loud review draft, not a quiet gap — and stops there", async () => {
    const log: Call[] = [];
    const out = await generateMeetingMinutes({
        ...base,
        segments: meeting(120, { 100: "MARK-LATE" }),
        complete: faithful(log, { failOn: (c, n) => (c.kind === "notes" && n === 3 ? "throw" : undefined) }),
    });
    assert.match(out, /\[TBD\]/, "it is the review draft");
    assert.match(out, /part 3/i, "and it says which part failed");
    assert.equal(log.length, 3, "no further calls after the failure");
});

test("an empty answer for a part is a failure too", async () => {
    const log: Call[] = [];
    const out = await generateMeetingMinutes({
        ...base,
        segments: meeting(120),
        complete: faithful(log, { failOn: (c, n) => (c.kind === "notes" && n === 2 ? "empty" : undefined) }),
    });
    assert.match(out, /\[TBD\]/);
    assert.match(out, /part 2/i);
});

test("the final pass failing is a review draft as well", async () => {
    const out = await generateMeetingMinutes({
        ...base,
        segments: meeting(120),
        complete: faithful([], { failOn: (c) => (c.kind === "final" ? "throw" : undefined) }),
    });
    assert.match(out, /\[TBD\]/);
});

test("a very long meeting is merged in rounds so no call is over the cap, and nothing is lost on the way", async () => {
    const log: Call[] = [];
    // Each part's notes are made bulky (a reduce round writes compact notes again), so the notes of all the parts
    // cannot fit one call and a reduce round is forced.
    const faithfulModel = faithful(log);
    const complete = async (msgs: Msg[]) => {
        const text = await faithfulModel(msgs);
        const isPart = /part: \d+ of \d+/.test(msgs[1]!.content);
        return isPart ? `${text}\n${"padding line of notes. ".repeat(250)}` : text;
    };
    const segs = meeting(480, { 0: "MARK-ONE", 240: "MARK-TWO", 479: "MARK-THREE" });
    const out = await generateMeetingMinutes({ ...base, segments: segs, complete });
    const finals = log.filter((c) => c.kind === "final");
    assert.equal(finals.length, 1);
    for (const c of log) assert.ok(c.user.length <= MINUTES_SINGLE_CALL_CAP + 600, `a call carried ${c.user.length} chars`);
    for (const m of ["MARK-ONE", "MARK-TWO", "MARK-THREE"]) assert.match(out, new RegExp(m), `${m} survived the merge rounds`);
    const parts = planMinutesParts(segs).length;
    assert.ok(log.filter((c) => c.kind === "notes").length > parts, "there was at least one reduce round");
});

test("notes bigger than half a call still merge, two at a time — the merging always finishes", async () => {
    const log: Call[] = [];
    const faithfulModel = faithful(log);
    // Part notes of ~10,000 characters: two of them already exceed a part. A merge that waited for them to "fit" would
    // never merge anything and never end.
    const complete = async (msgs: Msg[]) => {
        const text = await faithfulModel(msgs);
        return /part: \d+ of \d+/.test(msgs[1]!.content) ? `${text}\n${"padding line of notes. ".repeat(450)}` : text;
    };
    const segs = meeting(480, { 0: "MARK-ONE", 479: "MARK-TWO" });
    const out = await generateMeetingMinutes({ ...base, segments: segs, complete });
    assert.ok(!/\[TBD\]/.test(out), "it finished with real minutes, not the review draft");
    for (const m of ["MARK-ONE", "MARK-TWO"]) assert.match(out, new RegExp(m));
    assert.equal(log.filter((c) => c.kind === "final").length, 1);
});

test("the transcript helper itself is unchanged: it still caps at 20,000 characters", () => {
    const out = formatTranscriptForMinutes([{ speaker: "S1", start: 0, end: 1, text: "x".repeat(25_000) }]);
    assert.equal(out.length, MINUTES_SINGLE_CALL_CAP);
});
