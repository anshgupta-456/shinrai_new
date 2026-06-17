/**
 * meetingAudio.ts — FE upload accept list + filename normalization.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 * Keep extensions in sync with BE audioFormats.ts.
 */
const EXTENSIONS = [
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

const EXT_SET = new Set<string>(EXTENSIONS);

export const MEETING_AUDIO_ACCEPT =
    "audio/*,video/quicktime," + EXTENSIONS.join(",");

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

function extOfFilename(filename: string): string {
    const m = /(\.[a-z0-9]{1,8})$/i.exec(filename.trim());
    return m ? m[1].toLowerCase() : "";
}

/** Desktop Voice Memos / Finder drops often lack a usable extension — infer from MIME. */
export function normalizeAudioUploadFile(file: File): { blob: Blob; filename: string } {
    const raw = file.name.trim() || "recording";
    let ext = extOfFilename(raw);
    if (!ext || !EXT_SET.has(ext)) {
        const guessed = MIME_TO_EXT[file.type.split(";")[0]?.trim().toLowerCase() ?? ""];
        ext = guessed && EXT_SET.has(guessed) ? guessed : file.type.startsWith("audio/") ? ".m4a" : ext;
    }
    if (!ext || !EXT_SET.has(ext)) {
        throw new Error("unsupported_format");
    }
    const base = raw.replace(/\.[a-z0-9]{1,8}$/i, "").trim() || "recording";
    const filename = extOfFilename(raw) === ext ? raw : `${base}${ext}`;
    return { blob: file, filename };
}
