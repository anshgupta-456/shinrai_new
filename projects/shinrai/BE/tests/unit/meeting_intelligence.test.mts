/**
 * meeting_intelligence.test.mts — presence, events, shared files, notes, context.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The promises that make meeting notes trustworthy rather than plausible:
 *   - attendance comes from OBSERVED presence, never from names in the transcript;
 *   - a shared file is a RELATIONSHIP — the file is never duplicated;
 *   - an unclear owner stays "Unassigned"; a missing deadline "Not specified";
 *   - a malformed model answer is REJECTED, not persisted;
 *   - transcript and notes index as SEPARATE documents so "said" ≠ "concluded";
 *   - every indexed chunk carries meeting/speaker/time metadata (§24).
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { openTestPlanes } from "../../src/lib/nsDb.ts";
import { buildMeetingNotes, NotesUngrounded, notesToMarkdown } from "../../src/lib/meetingNotes.ts";
import { notesChunks, transcriptChunks } from "../../src/lib/meetingContext.ts";
import type { TranscriptSegmentRow } from "../../src/types/shinraiDb.d.ts";

const dir = mkdtempSync(join(tmpdir(), "shinrai-mi-"));
const planes = openTestPlanes(join(dir, "core.db"), join(dir, "factory.db"));
const corp = planes.core.open("tenant-corp-0001", "corporate");
const edu = planes.core.open("tenant-corp-0001", "education");
const M = "meeting_notes_test";

function seg(id: string, start: number, end: number, text: string, speaker?: string): TranscriptSegmentRow {
    return {
        tenant_id: "tenant-corp-0001",
        product: "corporate",
        meeting_id: M,
        segment_id: id,
        speaker_id: speaker ?? null,
        participant_id: null,
        text,
        start_time: start,
        end_time: end,
        confidence: null,
        status: "final",
        engine: "sidecar",
        created_at: new Date().toISOString(),
    };
}

/* ── Phase 6: presence + events ─────────────────────────────────────────── */

test("presence is recorded and re-joining does not duplicate an attendee", () => {
    corp.upsertMeetingParticipant({ meeting_id: M, participant_id: "s1", user_id: "u-akaksha", display_name: "Akaksha" });
    corp.upsertMeetingParticipant({ meeting_id: M, participant_id: "s1", left_at: "2026-08-16T10:00:00Z" });
    corp.upsertMeetingParticipant({ meeting_id: M, participant_id: "s1", left_at: null });

    const people = corp.listMeetingParticipants(M);
    assert.equal(people.length, 1, "re-joining must not create a second attendance row");
    assert.equal(people[0].display_name, "Akaksha", "a later update must not blank the name");
    assert.equal(people[0].left_at, null, "re-join clears the leave time");
});

test("an unattributable session stays unknown rather than guessed", () => {
    const row = corp.upsertMeetingParticipant({ meeting_id: M, participant_id: "s-anon" });
    assert.equal(row.user_id, null);
    assert.equal(row.display_name, "");
});

test("only observable event kinds are representable", () => {
    corp.recordMeetingEvent({ meeting_id: M, event_id: "e1", kind: "participant_joined", participant_id: "s1" });
    assert.equal(corp.listMeetingEvents(M).length, 1);
    assert.throws(
        () =>
            corp.recordMeetingEvent({
                meeting_id: M,
                event_id: "e2",
                // @ts-expect-error — the schema must refuse an invented event kind
                kind: "someone_seemed_annoyed",
            }),
        "a fabricated event kind must be refused by the schema",
    );
});

/* ── Phase 7: shared files are a relationship, not a copy ───────────────── */

test("sharing links an existing file without duplicating it", () => {
    const file = corp.insertFile({
        file_id: "file_arch",
        name: "architecture.pdf",
        kind: "doc",
        folder: "/",
        size_bytes: 1234,
    });
    const filesBefore = corp.listFiles().length;

    corp.linkMeetingFile({ meeting_id: M, file_id: file.file_id, participant_id: "s1", at_time: 92 });

    assert.equal(corp.listFiles().length, filesBefore, "sharing must NOT create a second file row");
    const shared = corp.listMeetingSharedFiles(M);
    assert.equal(shared.length, 1);
    assert.equal(shared[0].at_time, 92, "the conversation timestamp is preserved (§36)");
});

test("a file knows which meetings it was shared in", () => {
    const back = corp.listMeetingsForFile("file_arch");
    assert.equal(back.length, 1);
    assert.equal(back[0].meeting_id, M);
});

test("meeting relationships respect the ns boundary", () => {
    assert.equal(edu.listMeetingSharedFiles(M).length, 0);
    assert.equal(edu.listMeetingParticipants(M).length, 0);
    assert.equal(edu.listMeetingEvents(M).length, 0);
});

/* ── Phase 8: notes are grounded, or they are refused ───────────────────── */

function withModel(answer: string, run: () => Promise<void>): Promise<void> {
    const real = globalThis.fetch;
    process.env.SHINRAI_GENIUS_URL = "http://genius.test/v1";
    globalThis.fetch = (async () =>
        new Response(JSON.stringify({ choices: [{ message: { content: answer } }] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
        })) as typeof fetch;
    return run().finally(() => {
        globalThis.fetch = real;
    });
}

const SEGMENTS = [
    seg("a", 0, 6, "The current architecture has a problem with authentication.", "S1"),
    seg("b", 6, 12, "Rahul, can you take a look at this?", "S2"),
    seg("c", 12, 20, "We will keep authentication inside the existing service.", "S1"),
];

test("notes refuse to generate without a transcript", async () => {
    await assert.rejects(
        () =>
            buildMeetingNotes({
                meetingTitle: "Empty",
                segments: [],
                participants: [],
                events: [],
                sharedFiles: [],
            }),
        (err: unknown) => err instanceof NotesUngrounded,
        "no transcript means nothing to ground notes in",
    );
});

test("a malformed model answer is rejected, never persisted", async () => {
    await withModel("I'm sorry, I cannot do that.", async () => {
        await assert.rejects(
            () =>
                buildMeetingNotes({
                    meetingTitle: "Backend",
                    segments: SEGMENTS,
                    participants: [],
                    events: [],
                    sharedFiles: [],
                }),
            (err: unknown) => err instanceof NotesUngrounded,
        );
    });
});

test("an unclear owner stays Unassigned and a missing deadline Not specified", async () => {
    // The model returns an owner it inferred from "Rahul, can you take a look" —
    // exactly the §41 trap. Our normalizer must not let a blank/unknown through.
    const answer = JSON.stringify({
        summary_short: "The team discussed authentication.",
        summary_detailed: "Longer discussion of the service boundary.",
        topics: [{ topic: "Authentication", summary: "Where auth should live.", start_time: 0 }],
        decisions: [{ decision: "Keep authentication in the existing service.", start_time: 12 }],
        action_items: [
            { task: "Review the auth boundary", owner: "", deadline: "" },
            { task: "Update the API design", owner: "unknown", deadline: "unknown" },
        ],
        open_questions: ["Should the ASR service support Japanese?"],
    });
    await withModel(answer, async () => {
        const notes = await buildMeetingNotes({
            meetingTitle: "Backend",
            segments: SEGMENTS,
            participants: [],
            events: [],
            sharedFiles: [],
        });
        assert.equal(notes.action_items.length, 2);
        for (const a of notes.action_items) {
            assert.equal(a.owner, "Unassigned", "an unclear owner must never read as assigned");
            assert.equal(a.deadline, "Not specified");
            assert.equal(a.status, "open");
        }
        assert.equal(notes.decisions.length, 1);
        assert.equal(notes.open_questions.length, 1);
    });
});

test("participants and shared files come from evidence, NOT from the model", async () => {
    // The model tries to invent an attendee and a file. Both must be ignored:
    // attendance comes from observed presence and files from the link table.
    const answer = JSON.stringify({
        summary_short: "Discussion.",
        summary_detailed: "",
        topics: [{ topic: "T", summary: "S" }],
        decisions: [],
        action_items: [],
        open_questions: [],
        participants: [{ display_name: "Someone Who Was Never There" }],
        shared_files: [{ name: "invented.pdf" }],
    });
    await withModel(answer, async () => {
        const notes = await buildMeetingNotes({
            meetingTitle: "Backend",
            segments: SEGMENTS,
            participants: [
                {
                    tenant_id: "t", product: "corporate", meeting_id: M,
                    participant_id: "s1", user_id: "u1", display_name: "Akaksha",
                    joined_at: "2026-08-16T09:00:00Z", left_at: null,
                },
            ],
            events: [],
            sharedFiles: [{ file_id: "file_arch", name: "architecture.pdf", at_time: 92 }],
        });
        assert.deepEqual(notes.participants.map((p) => p.display_name), ["Akaksha"]);
        assert.deepEqual(notes.shared_files.map((f) => f.name), ["architecture.pdf"]);
    });
});

test("notes render to markdown with the honest defaults visible", async () => {
    const answer = JSON.stringify({
        summary_short: "Short summary.",
        summary_detailed: "Detail.",
        topics: [{ topic: "Auth", summary: "Where auth lives.", start_time: 12 }],
        decisions: [{ decision: "Keep auth in the existing service.", start_time: 12 }],
        action_items: [{ task: "Review boundary", owner: "", deadline: "" }],
        open_questions: ["Do we support Japanese?"],
    });
    await withModel(answer, async () => {
        const notes = await buildMeetingNotes({
            meetingTitle: "Backend",
            segments: SEGMENTS,
            participants: [],
            events: [],
            sharedFiles: [],
        });
        const md = notesToMarkdown("Backend Architecture", notes);
        assert.match(md, /# Backend Architecture/);
        assert.match(md, /## Decisions/);
        assert.match(md, /Unassigned/, "an unassigned owner must be visible, not hidden");
        assert.match(md, /Not specified/);
        assert.match(md, /0:12/, "timestamps make a decision traceable");
    });
});

/* ── Phase 9: context chunks carry their provenance ─────────────────────── */

test("transcript chunks carry meeting, speaker and time metadata (§24)", () => {
    const chunks = transcriptChunks(M, "Backend Architecture", SEGMENTS);
    assert.ok(chunks.length >= 1);
    const c = chunks[0] as Record<string, unknown>;
    assert.equal(c.source_type, "meeting");
    assert.equal(c.meeting_id, M);
    assert.equal(c.meeting_title, "Backend Architecture");
    assert.equal(typeof c.start_time, "number");
    assert.ok(Array.isArray(c.speakers) && (c.speakers as string[]).includes("S1"));
    assert.match(String(c.content), /\[S1 0:00\]/, "speaker + timestamp stay in the text");
});

test("notes index as a SEPARATE source_type from the transcript", () => {
    const t = transcriptChunks(M, "Backend", SEGMENTS)[0] as Record<string, unknown>;
    const n = notesChunks(
        M,
        "Backend",
        {
            summary_short: "s", summary_detailed: "", topics: [], decisions: [],
            action_items: [], open_questions: [], participants: [], shared_files: [],
            shared_links: [], generated_at: new Date().toISOString(),
        },
        [],
    )[0] as Record<string, unknown>;
    assert.equal(t.source_type, "meeting");
    assert.equal(n.source_type, "meeting_notes");
    assert.notEqual(
        t.source_type,
        n.source_type,
        "said-vs-concluded must stay distinguishable at retrieval (§46)",
    );
});

test("an unknown speaker renders as Speaker, never as an invented name", () => {
    const chunks = transcriptChunks(M, "T", [seg("x", 0, 2, "who am I")]) as Array<Record<string, unknown>>;
    assert.match(String(chunks[0].content), /\[Speaker 0:00\]/);
});
