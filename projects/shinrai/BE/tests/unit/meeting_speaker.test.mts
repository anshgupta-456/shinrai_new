/**
 * meeting_speaker.test.mts — named-speaker helpers for captions and minutes.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { test } from "node:test";

import { applySpeakerNames, formatTranscriptForMinutes } from "../../src/lib/meetingMinutes.ts";
import {
    humanizeSpeakerName,
    mergeSpeakerOverrides,
    namedSegmentsForMinutes,
    speakerOverrideNameMap,
    speakerNameSuggestions,
    speakerIsSaying,
} from "../../src/lib/meetingSpeaker.ts";
import {
    applySpeakerOverridesToIR,
    buildTranscriptIR,
    loadTranscriptIR,
    persistSpeakerOverrides,
    persistTranscriptBlob,
} from "../../src/lib/meetingTranscript.ts";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("humanizeSpeakerName uses display name, else email local-part", () => {
    assert.equal(humanizeSpeakerName("Akaksha Gupta"), "Akaksha Gupta");
    assert.equal(humanizeSpeakerName("akaksha@example.com"), "akaksha");
    assert.equal(humanizeSpeakerName("  "), "");
});

test("speakerIsSaying is bilingual and does not invent a name", () => {
    assert.equal(speakerIsSaying("Akaksha", "en"), "Akaksha is saying");
    assert.equal(speakerIsSaying("Akaksha", "ja"), "Akaksha が話しています");
    assert.equal(speakerIsSaying("", "en"), "Speaker");
});

test("applySpeakerNames rewrites transcript labels without inventing missing maps", () => {
    const named = applySpeakerNames(
        [
            { speaker: "S1", start: 65, end: 70, text: "Hello team." },
            { speaker: "S2", start: 70, end: 75, text: "Thanks." },
        ],
        { S1: "Akaksha" },
    );
    const out = formatTranscriptForMinutes(named);
    assert.match(out, /\[Akaksha 1:05\] Hello team\./);
    assert.match(out, /\[S2 1:10\] Thanks\./);
});

test("mergeSpeakerOverrides keeps only known speakers and never invents people", () => {
    const merged = mergeSpeakerOverrides(
        ["S1", "S2"],
        { S1: { display_name: null }, S2: { display_name: null } },
        { S1: "Akaksha", S9: "Invented", SPEAKER_00: "Nope" },
    );
    assert.deepEqual(merged, {
        S1: { display_name: "Akaksha" },
        S2: { display_name: null },
    });
    assert.equal("S9" in merged, false);
});

test("mergeSpeakerOverrides treats blank or identity labels as no mapping", () => {
    const merged = mergeSpeakerOverrides(["S1", "S2"], { S1: { display_name: "Akaksha" } }, {
        S1: "  ",
        S2: "S2",
    });
    assert.equal(merged.S1.display_name, null);
    assert.equal(merged.S2.display_name, null);
});

test("mergeSpeakerOverrides strips control characters and caps length", () => {
    const merged = mergeSpeakerOverrides(["S1"], {}, { S1: "Aka\u0000ksha" + "x".repeat(200) });
    assert.equal(merged.S1.display_name?.includes("\u0000"), false);
    assert.ok((merged.S1.display_name?.length ?? 0) <= 80);
    assert.match(merged.S1.display_name ?? "", /^Akaksha/);
});

test("applySpeakerOverridesToIR does not rewrite ASR segment labels", () => {
    const ir = buildTranscriptIR({
        meetingId: "mtg_map",
        language: "en",
        duration_s: 10,
        diarization: "on",
        asr_model: "test",
        speakers: ["S1", "S2"],
        segments: [
            { speaker: "S1", start: 0, end: 1, text: "Hello." },
            { speaker: "S2", start: 1, end: 2, text: "Hi." },
        ],
        full_text: "Hello.\nHi.",
    });
    const next = applySpeakerOverridesToIR(ir, { S1: { display_name: "Akaksha" }, S2: { display_name: null } });
    assert.equal(next.segments[0].speaker, "S1");
    assert.equal(next.segments[1].speaker, "S2");
    assert.equal(next.speaker_overrides.S1.display_name, "Akaksha");
    assert.equal(next.speakers[0], "S1");
});

test("namedSegmentsForMinutes uses overrides only where the operator mapped a name", () => {
    const segs = namedSegmentsForMinutes(
        [
            { speaker: "S1", start: 65, end: 70, text: "Hello team." },
            { speaker: "S2", start: 70, end: 75, text: "Thanks." },
        ],
        { S1: { display_name: "Akaksha" }, S2: { display_name: null } },
    );
    const out = formatTranscriptForMinutes(segs);
    assert.match(out, /\[Akaksha 1:05\] Hello team\./);
    assert.match(out, /\[S2 1:10\] Thanks\./);
    assert.equal(speakerOverrideNameMap({ S1: { display_name: "Akaksha" }, S2: { display_name: null } }).S2, undefined);
});

test("speakerNameSuggestions humanizes emails and drops empties without inventing", () => {
    assert.deepEqual(speakerNameSuggestions(["Akaksha Gupta", "bob@example.com", "  ", "Akaksha Gupta"]), [
        "Akaksha Gupta",
        "bob",
    ]);
});

test("persistSpeakerOverrides stores names on the blob without rewriting ASR labels", () => {
    const prev = process.env.SHINRAI_DB_PATH;
    const dir = mkdtempSync(join(tmpdir(), "shinrai-spk-"));
    process.env.SHINRAI_DB_PATH = join(dir, "core.db");
    try {
        const ir = buildTranscriptIR({
            meetingId: "mtg_persist",
            language: "en",
            duration_s: 4,
            diarization: "on",
            asr_model: "test",
            speakers: ["S1", "S2"],
            segments: [
                { speaker: "S1", start: 0, end: 1, text: "Hello." },
                { speaker: "S2", start: 1, end: 2, text: "Hi." },
            ],
            full_text: "Hello.\nHi.",
        });
        const meta = persistTranscriptBlob("tenant-spk", "corporate", "transcript_spk01", ir);
        const saved = persistSpeakerOverrides("tenant-spk", "corporate", meta, { S1: "Akaksha" });
        assert.ok(saved);
        assert.equal(saved.ir.segments[0].speaker, "S1");
        assert.equal(saved.ir.speaker_overrides.S1.display_name, "Akaksha");
        assert.equal(saved.meta.speaker_overrides.S1.display_name, "Akaksha");
        const loaded = loadTranscriptIR("tenant-spk", "corporate", saved.meta);
        assert.equal(loaded?.speaker_overrides.S1.display_name, "Akaksha");
        assert.equal(loaded?.segments[1].speaker, "S2");
    } finally {
        if (prev === undefined) delete process.env.SHINRAI_DB_PATH;
        else process.env.SHINRAI_DB_PATH = prev;
    }
});
