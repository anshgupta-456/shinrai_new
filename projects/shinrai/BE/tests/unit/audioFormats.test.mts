import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { isBrowserNativeAudio, isMeetingAudioExt, resolveMeetingAudioExt } from "../../src/lib/audioFormats.ts";

describe("audioFormats", () => {
    it("accepts QTA and common meeting formats", () => {
        assert.equal(isMeetingAudioExt(".qta"), true);
        assert.equal(isMeetingAudioExt(".flac"), true);
        assert.equal(isMeetingAudioExt(".exe"), false);
    });

    it("marks QTA as needing server transcode for playback", () => {
        assert.equal(isBrowserNativeAudio(".mp3"), true);
        assert.equal(isBrowserNativeAudio(".qta"), false);
        assert.equal(isBrowserNativeAudio(".flac"), false);
    });

    it("infers extension from MIME when filename has none", () => {
        assert.equal(resolveMeetingAudioExt("Voice Memo", "audio/mp4"), ".m4a");
        assert.equal(resolveMeetingAudioExt("memo.qta", ""), ".qta");
    });
});
