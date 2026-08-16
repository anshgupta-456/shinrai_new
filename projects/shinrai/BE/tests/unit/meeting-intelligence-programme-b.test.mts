/**
 * Programme B — Meeting Intelligence unit tests.
 */
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-mi-b-"));
const prev = { ...process.env };
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SHINRAI_FACTORY_DB_PATH = join(dir, "factory.db");
process.env.SHINRAI_MEETING_INTELLIGENCE = "1";
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = join(dir, "data");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
process.env.SHINRAI_MOAT_SECRET = "b".repeat(48);
delete process.env.SIL_BASE_URL;
delete process.env.SIL_INTEL_TOKEN;

const {
    isMeetingIntelligenceEnabled,
    listMeetingRecipes,
    selectMeetingRecipe,
    parseActionsFromMinutes,
    parseActionsFromTranscript,
    buildTimeline,
    buildTranscriptView,
    extractActions,
    setActionCompleted,
    exportActions,
    bindMeetingToCalendar,
    buildFollowups,
    extractAgenda,
    searchMeetingsIntelligence,
    buildMeetingMemory,
    executeMeetingRecipe,
    addBookmark,
    listBookmarks,
    addHighlight,
    listMeetingWorkspace,
    _resetActionsForTests,
    _resetCalendarForTests,
    _resetTranscriptChromeForTests,
} = await import("../../src/lib/meetingIntelligence/index.ts");

const { buildTranscriptIR, persistTranscriptBlob } = await import(
    "../../src/lib/meetingTranscript.ts"
);
const {
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
} = await import("../../src/lib/localFirst/index.ts");

const tenant = "tenant-mi";
const product = "corporate";
const meetingId = "evt-meeting-1";

function seedTranscript() {
    resetLocalChatStoreCacheForTests();
    const store = openLocalChatStore(tenant, product);
    const fileId = "transcript_mi_1";
    const segments = [
        { start: 0, end: 2, speaker: "Alice", text: "Welcome everyone." },
        { start: 2.5, end: 6, speaker: "Bob", text: "I will send the report by Friday." },
        { start: 6.5, end: 10, speaker: "Alice", text: "Please review design.pdf and confirm." },
    ];
    const ir = buildTranscriptIR({
        meetingId,
        language: "en",
        duration_s: 10,
        diarization: "on",
        asr_model: "test",
        speakers: ["Alice", "Bob"],
        segments,
        full_text: segments.map((s) => s.text).join("\n"),
    });
    const meta = persistTranscriptBlob(tenant, product, fileId, ir);
    store.insertFile({
        file_id: fileId,
        kind: "transcript",
        name: `transcript:${meetingId}`,
        folder: "/transcripts",
        size_bytes: 1,
        created_at: new Date().toISOString(),
        meta: JSON.stringify({ ...meta, meeting_id: meetingId, title: "Design Sync" }),
    });
    store.upsertMeeting({
        meeting_id: meetingId,
        title: "Design Sync",
        starts_at: "2026-08-01T10:00:00Z",
        status: "transcribed",
        has_transcript: 1,
        has_minutes: 0,
        updated_at: new Date().toISOString(),
        meta: "",
    });
}

before(() => {
    _resetActionsForTests();
    _resetCalendarForTests();
    _resetTranscriptChromeForTests();
    seedTranscript();
});

after(() => {
    for (const [k, v] of Object.entries(prev)) {
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
    try {
        rmSync(dir, { recursive: true, force: true });
    } catch {
        /* */
    }
});

test("flag exact match", () => {
    assert.equal(isMeetingIntelligenceEnabled({ SHINRAI_MEETING_INTELLIGENCE: "1" }), true);
    assert.equal(isMeetingIntelligenceEnabled({}), false);
});

test("recipe catalogue closed deterministic set", () => {
    const recipes = listMeetingRecipes().map((r) => r.recipe_id);
    assert.deepEqual(
        recipes.sort(),
        [
            "meeting.actions_v1",
            "meeting.followup_v1",
            "meeting.search_v1",
            "meeting.summary_v1",
            "meeting.timeline_v1",
        ].sort(),
    );
});

test("recipe selection", () => {
    assert.equal(selectMeetingRecipe({ utterance: "show timeline" }).recipe_id, "meeting.timeline_v1");
    assert.equal(selectMeetingRecipe({ utterance: "action items" }).recipe_id, "meeting.actions_v1");
    assert.equal(selectMeetingRecipe({ recipe_id: "meeting.search_v1" }).recipe_id, "meeting.search_v1");
});

test("workspace lists seeded meeting", () => {
    const list = listMeetingWorkspace(tenant, product, { limit: 20 });
    assert.ok(list.some((m) => m.meeting_id === meetingId));
});

test("transcript view + timeline", () => {
    const view = buildTranscriptView(tenant, product, meetingId);
    assert.equal(view.ok, true);
    assert.ok(view.speakers.some((s) => s.id === "Alice"));
    const tl = buildTimeline(tenant, product, meetingId);
    assert.equal(tl.ok, true);
    assert.ok(tl.timeline.some((e) => e.kind === "speech"));
    assert.ok(tl.timeline.some((e) => e.kind === "gap"));
});

test("action parse from minutes + transcript", () => {
    const md = [
        "## Action Items",
        "| Owner | Action | Due |",
        "| --- | --- | --- |",
        "| Alice | Ship design | 2026-08-10 |",
        "| Bob | Urgent fix ASAP | [TBD] |",
    ].join("\n");
    const fromMd = parseActionsFromMinutes(meetingId, md);
    assert.equal(fromMd.length, 2);
    assert.equal(fromMd[1].priority, "high");
    const fromTr = parseActionsFromTranscript(meetingId, [
        { speaker: "Bob", text: "I will send the report by Friday." },
    ]);
    assert.ok(fromTr.length >= 1);
});

test("actions extract complete export", () => {
    const actions = extractActions(tenant, product, meetingId);
    assert.ok(actions.length >= 1);
    const first = actions[0];
    setActionCompleted(tenant, meetingId, first.action_id, true);
    const csv = exportActions(tenant, meetingId, "csv");
    assert.match(csv, /action_id,owner/);
});

test("calendar binding + agenda + followups", () => {
    const actions = extractActions(tenant, product, meetingId);
    const binding = bindMeetingToCalendar(
        tenant,
        meetingId,
        {
            event_id: meetingId,
            title: "Design Sync",
            description: "- Review mocks\n- Decide ship date",
            starts_at: "2026-08-01T10:00:00Z",
        },
        actions,
    );
    assert.ok(binding.agenda.length >= 1);
    assert.ok(Array.isArray(buildFollowups(actions)));
    assert.equal(extractAgenda("- A\n- B").length, 2);
});

test("memory + search", () => {
    const mem = buildMeetingMemory(tenant, product, meetingId);
    assert.equal(mem.meeting_id, meetingId);
    assert.ok(mem.referenced_documents.some((d) => d.name.includes("design.pdf")));
    const hits = searchMeetingsIntelligence(tenant, product, "report", { meeting_id: meetingId });
    assert.ok(hits.some((h) => h.kind === "transcript" || h.kind === "action"));
});

test("bookmarks + highlights", () => {
    addBookmark(tenant, meetingId, { start_s: 2.5, label: "report" });
    assert.equal(listBookmarks(tenant, meetingId).length, 1);
    addHighlight(tenant, meetingId, { start_s: 0, end_s: 2, text: "Welcome" });
});

test("pipeline integration: timeline recipe", async () => {
    const out = await executeMeetingRecipe({
        tenantId: tenant,
        product,
        recipe_id: "meeting.timeline_v1",
        meeting_id: meetingId,
    });
    assert.equal(out.ok, true);
    assert.equal(out.pipeline?.ok, true);
    assert.ok(out.pipeline?.stages.some((s) => s.stage === "load_meetings_runtime"));
    assert.ok(Array.isArray(out.result?.timeline));
});

test("pipeline recovery: missing transcript", async () => {
    const out = await executeMeetingRecipe({
        tenantId: tenant,
        product,
        recipe_id: "meeting.timeline_v1",
        meeting_id: "missing-meeting",
    });
    assert.equal(out.ok, false);
    assert.equal(out.recovery?.reason, "transcript_missing");
});

test("architecture fence: no Spark/SIL/WR pipeline imports", () => {
    const root = join(process.cwd(), "src/lib/meetingIntelligence");
    const offenders = [];
    for (const f of readdirSync(root).filter((x) => x.endsWith(".ts"))) {
        const text = readFileSync(join(root, f), "utf8");
        if (/silClient|sparkClient|from\s+['"]node:child_process['"]/.test(text)) {
            offenders.push(f);
        }
        if (/lib\/workspace\/(pipeline|scheduler|toolRuntime)/.test(text)) offenders.push(f);
    }
    assert.deepEqual(offenders, []);
});
