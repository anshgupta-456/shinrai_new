/**
 * meetingAudio.ts — FE upload accept list (keep in sync with BE audioFormats.ts).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
export const MEETING_AUDIO_ACCEPT =
    "audio/*,video/quicktime," +
    [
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
    ].join(",");
