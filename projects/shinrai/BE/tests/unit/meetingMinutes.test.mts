import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { formatTranscriptForMinutes } from "../../src/lib/meetingMinutes.ts";

describe("formatTranscriptForMinutes", () => {
    it("preserves speaker labels and timestamps", () => {
        const out = formatTranscriptForMinutes([
            { speaker: "S1", start: 65, end: 70, text: "Hello team." },
            { speaker: "S2", start: 70, end: 75, text: "Thanks." },
        ]);
        assert.match(out, /\[S1 1:05\] Hello team\./);
        assert.match(out, /\[S2 1:10\] Thanks\./);
    });

    it("caps very long transcripts", () => {
        const long = "x".repeat(25_000);
        const out = formatTranscriptForMinutes([
            { speaker: "S1", start: 0, end: 1, text: long },
        ]);
        assert.equal(out.length, 20_000);
    });
});
