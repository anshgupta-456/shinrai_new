/**
 * audioFormats.ts — meeting / ingest audio extension doctrine (single source).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Includes Apple QuickTime Audio (.qta) from iPhone 16 Pro+ Voice Memos (iOS 18.2+).
 * Exotic containers are accepted for upload + ASR; browser playback uses the
 * /agent/files/:id/audio transcode lane when not natively playable.
 */
export const MEETING_AUDIO_EXTENSIONS = [
    ".m4a",
    ".mp3",
    ".wav",
    ".webm",
    ".ogg",
    ".opus",
    ".aac",
    ".flac",
    ".qta",
    ".caf",
    ".aiff",
    ".aif",
    ".amr",
    ".3gp",
    ".wma",
    ".mov",
    ".mp4",
    ".mkv",
    ".mpeg",
    ".mpga",
    ".weba",
] as const;

export const MEETING_AUDIO_EXT_SET = new Set<string>(MEETING_AUDIO_EXTENSIONS);

/** File-input accept string (broad + explicit extensions for iOS QTA). */
export const MEETING_AUDIO_ACCEPT =
    "audio/*,video/quicktime," + MEETING_AUDIO_EXTENSIONS.join(",");

/** Formats reliably playable via HTML5 <audio> without server transcode. */
export const BROWSER_NATIVE_AUDIO = new Set([
    ".mp3",
    ".wav",
    ".webm",
    ".ogg",
    ".m4a",
    ".aac",
    ".mp4",
]);

export function isMeetingAudioExt(ext: string): boolean {
    return MEETING_AUDIO_EXT_SET.has(ext.toLowerCase());
}

export function isBrowserNativeAudio(ext: string): boolean {
    return BROWSER_NATIVE_AUDIO.has(ext.toLowerCase());
}

/** Cached ffmpeg output alongside the original blob (`<file_id>.mp3`). */
export const PLAYBACK_CACHE_EXT = ".mp3";
