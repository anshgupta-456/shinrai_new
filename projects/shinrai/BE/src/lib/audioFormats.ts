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
    ".aifc",
    ".m4r",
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

const MIME_TO_EXT: Record<string, string> = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/x-caf": ".caf",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/flac": ".flac",
    "audio/aac": ".aac",
    "audio/amr": ".amr",
    "audio/x-aiff": ".aiff",
    "audio/aiff": ".aiff",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
};

/** Extension from filename tail (matches blobStore.extOf). */
export function extOfFilename(filename: string): string {
    const m = /(\.[a-z0-9]{1,8})$/i.exec(filename.trim());
    return m ? m[1].toLowerCase() : "";
}

/** Resolve a supported audio extension from filename and/or browser MIME type. */
export function resolveMeetingAudioExt(filename: string, mimeType?: string): string {
    const fromName = extOfFilename(filename);
    if (fromName && MEETING_AUDIO_EXT_SET.has(fromName)) return fromName;
    const mime = mimeType?.split(";")[0]?.trim().toLowerCase();
    if (mime && MIME_TO_EXT[mime] && MEETING_AUDIO_EXT_SET.has(MIME_TO_EXT[mime])) {
        return MIME_TO_EXT[mime];
    }
    // Voice Memos / Finder drag with no extension but audio/* MIME
    if (mime?.startsWith("audio/")) return ".m4a";
    return fromName;
}
