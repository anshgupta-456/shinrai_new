/**
 * transcriptDocument.ts — every meeting transcript is also a document in Files: Markdown, with who said what and when.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A meeting's transcript was a row the Files page hid (`kind: "transcript"`, named `transcript:<meeting id>`): it was in
 * the Brain, but there was nothing to open, read or download. Now the same row carries a rendered Markdown original
 * (`<id>.md` beside its TranscriptIR `<id>.json`) and a readable name, so Files shows it in its Transcripts folder, the
 * viewer opens it, and the Brain's copy and its citations stay the ONE row they already were — a second, separate document
 * would have put every passage in the Brain twice.
 *
 * Written from the STORED transcript with the speaker names the person gave, and written again whenever those change
 * (`doc_hash`). Only a meeting's own transcript (not one set aside for a fuller one, not an audio file's).
 */
import { createHash } from "node:crypto";
import type { Product } from "./product.ts";
import type { TranscriptSegment } from "./meetingMinutes.ts";
import { loadTranscriptIR, segmentsFromTranscriptMeta } from "./meetingTranscript.ts";
import { speakerOverrideNameMap } from "./meetingSpeaker.ts";
import { putBlob } from "./blobStore.ts";
import { openMirrorStore } from "./localFirst/index.ts";
import { openNs } from "./nsDb.ts";
import { userTimeZone } from "./relativeDates.ts";

export const TRANSCRIPT_DOC_EXT = ".md";

/**
 * Raised whenever what a document says about its meeting changes for transcripts already written (`doc_version` on the
 * row): the catch-up rewrites, and re-indexes, every transcript written under an older one. 2: a Meet recording with no
 * calendar event is called "Google Meet <code>", not by its file name.
 */
export const TRANSCRIPT_DOC_VERSION = 2;

/** A Meet recording's file name (`meet-<code>-<day>`) or meeting id (`gmeet-<code>-<day>`). */
const MEET_STEM = /^g?meet-([a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4})-\d{4}-\d{2}-\d{2}$/;

/**
 * A meeting's name as a person would say it: a Meet recording that matched no calendar event is named only by its file
 * name, `meet-tcg-jbwk-bqv-2026-11-23`, and that name then headed its document, its Brain copy and the title of a
 * follow-up meeting drafted from it. It becomes "Google Meet tcg-jbwk-bqv" (the recorder's own name for it; the day is
 * in the document's name already). Anything else is kept as it is. Pure.
 */
export function readableMeetingTitle(title: string): string {
    const m = MEET_STEM.exec(title.trim());
    return m ? `Google Meet ${m[1]}` : title.trim();
}

function parseMeta(raw: string | null | undefined): Record<string, unknown> {
    try {
        const v = JSON.parse(raw || "{}");
        return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

function clock(seconds: number): string {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const ss = String(s % 60).padStart(2, "0");
    return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** One line of text for the document: no line breaks, no Markdown that could restyle what follows. */
function inline(s: string): string {
    return s
        .replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]+/g, " ")
        .replace(/\s+/g, " ")
        .trim();
}

/** A title fit for a file name: no path separators or characters Windows refuses, at most 120 characters. */
export function fileSafeTitle(title: string): string {
    const t = inline(title).replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim();
    return (t || "Meeting").slice(0, 120).trim();
}

function localDay(iso: string, zone: string, ja: boolean): string {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
    return ja
        ? new Intl.DateTimeFormat("ja-JP", { timeZone: zone, year: "numeric", month: "long", day: "numeric" }).format(d)
        : new Intl.DateTimeFormat("en-GB", { timeZone: zone, day: "numeric", month: "short", year: "numeric" }).format(d);
}

function localDateTime(iso: string, zone: string, ja: boolean): string {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return ja
        ? new Intl.DateTimeFormat("ja-JP", { timeZone: zone, dateStyle: "full", timeStyle: "short" }).format(d)
        : new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "long", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(d);
}

const isJa = (language: string) => language.toLowerCase().startsWith("ja");

/** The document's file name: `<title> — transcript (26 Nov 2026).md` / `<title> — 文字起こし（2026年11月26日）.md`. Pure. */
export function transcriptDocumentName(title: string, at: string, language: string, zone: string): string {
    const ja = isJa(language);
    const day = localDay(at, zone, ja);
    return ja ? `${fileSafeTitle(title)} — 文字起こし（${day}）${TRANSCRIPT_DOC_EXT}` : `${fileSafeTitle(title)} — transcript (${day})${TRANSCRIPT_DOC_EXT}`;
}

export interface TranscriptDocumentInput {
    title: string;
    /** When the transcript was made (the meeting had just ended). */
    at: string;
    language: string;
    duration_s: number;
    segments: TranscriptSegment[];
    /** Speaker id → the name the person gave it. */
    names: Record<string, string>;
    zone: string;
}

/**
 * The transcript as Markdown: a header (when, how long, who spoke, the language), then one paragraph per turn — the
 * consecutive lines of one speaker joined — each opened by its time and speaker. Pure.
 */
export function transcriptMarkdown(input: TranscriptDocumentInput): string {
    const ja = isJa(input.language);
    const who = (id: string) => inline(input.names[id] || id || "?");
    const turns: Array<{ start: number; speaker: string; text: string[] }> = [];
    for (const seg of input.segments) {
        const text = inline(String(seg.text ?? ""));
        if (!text) continue;
        const speaker = who(String(seg.speaker ?? ""));
        const last = turns.at(-1);
        if (last && last.speaker === speaker) last.text.push(text);
        else turns.push({ start: Number(seg.start) || 0, speaker, text: [text] });
    }
    const speakers = [...new Set(turns.map((t) => t.speaker))];
    const minutes = Math.max(1, Math.round((Number(input.duration_s) || 0) / 60));
    const head = ja
        ? [
              `# ${inline(input.title)} — 文字起こし`,
              "",
              `- **日時:** ${localDateTime(input.at, input.zone, true)}`,
              `- **長さ:** 約${minutes}分`,
              `- **話者:** ${speakers.join("、") || "—"}`,
              `- **言語:** ${input.language || "—"}`,
          ]
        : [
              `# ${inline(input.title)} — transcript`,
              "",
              `- **Date:** ${localDateTime(input.at, input.zone, false)}`,
              `- **Length:** about ${minutes} min`,
              `- **Speakers:** ${speakers.join(", ") || "—"}`,
              `- **Language:** ${input.language || "—"}`,
          ];
    const body = turns.map((t) => `**[${clock(t.start)}] ${t.speaker}:** ${t.text.join(" ")}`);
    return [...head, "", "---", "", ...(body.length ? body.join("\n\n").split("\n") : [ja ? "（発言はありません）" : "(nothing was said)"]), ""].join("\n");
}

/** The calendar event of a scheduled meeting (a meeting's id is its event's id), or null. */
function scheduledEvent(tenant: string, product: Product, meetingId: string, at: string): { title: string; starts_at: string } | null {
    if (!meetingId) return null;
    try {
        const t = Date.parse(at);
        const day = 86_400_000;
        const from = new Date((Number.isFinite(t) ? t : Date.now()) - 3 * day).toISOString();
        const to = new Date((Number.isFinite(t) ? t : Date.now()) + day).toISOString();
        const ev = openNs(tenant, product).listCalendarEvents(from, to).find((e) => e.event_id === meetingId);
        return ev ? { title: ev.title?.trim() ?? "", starts_at: ev.starts_at } : null;
    } catch {
        return null;
    }
}

/**
 * What a transcript's meeting is called and when it started: its calendar event's title and start when it was scheduled;
 * otherwise the recording's name, and the transcript's own time less the recording's length.
 */
export function transcriptMeeting(
    tenant: string,
    product: Product,
    row: { created_at: string },
    meta: Record<string, unknown>,
): { title: string; started_at: string } {
    const meetingId = typeof meta.meeting_id === "string" ? meta.meeting_id : "";
    const ev = scheduledEvent(tenant, product, meetingId, row.created_at);
    const made = Date.parse(row.created_at);
    const recorded = Number.isFinite(made) ? new Date(made - (Number(meta.duration_s) || 0) * 1000).toISOString() : row.created_at;
    const started = ev && Number.isFinite(Date.parse(ev.starts_at)) ? new Date(Date.parse(ev.starts_at)).toISOString() : recorded;
    return {
        title: ev?.title || readableMeetingTitle((typeof meta.title === "string" && meta.title.trim()) || meetingId) || "Meeting",
        started_at: started,
    };
}

/** The meeting's own transcript: not one set aside for a fuller transcript of the same meeting. Pure. */
export function isMeetingTranscript(row: { kind: string }, meta: Record<string, unknown>): boolean {
    return row.kind === "transcript" && meta.superseded !== true;
}

export type DocumentOutcome = "written" | "unchanged" | "nothing";

/**
 * Write (or refresh) the Markdown document of one transcript row: the `.md` original, the row's readable name, and
 * `blob_ext` / `doc_hash` / `status` in its meta. Unchanged text is not written again. Never throws.
 */
export function writeTranscriptDocument(tenant: string, product: Product, fileId: string, zone: string = userTimeZone()): DocumentOutcome {
    try {
        const h = openMirrorStore(tenant, product);
        const row = h.getFile(fileId);
        if (!row) return "nothing";
        const meta = parseMeta(row.meta);
        if (!isMeetingTranscript(row, meta)) return "nothing";
        const segments = segmentsFromTranscriptMeta(tenant, product, meta);
        if (!segments || segments.length === 0) return "nothing";
        const ir = loadTranscriptIR(tenant, product, meta);
        const names = speakerOverrideNameMap(ir?.speaker_overrides ?? (meta.speaker_overrides as Parameters<typeof speakerOverrideNameMap>[0]));
        const language = typeof meta.language === "string" ? meta.language : ir?.language ?? "";
        const meeting = transcriptMeeting(tenant, product, row, meta);
        const title = meeting.title;
        const md = transcriptMarkdown({
            title,
            at: meeting.started_at,
            language,
            duration_s: Number(meta.duration_s) || ir?.duration_s || 0,
            segments,
            names,
            zone,
        });
        const hash = createHash("sha256").update(md).digest("hex").slice(0, 32);
        const name = transcriptDocumentName(title, meeting.started_at, language, zone);
        if (meta.doc_hash === hash && meta.blob_ext === TRANSCRIPT_DOC_EXT && row.name === name && meta.doc_version === TRANSCRIPT_DOC_VERSION) {
            return "unchanged";
        }
        const bytes = Buffer.from(md, "utf8");
        putBlob(tenant, product, fileId, TRANSCRIPT_DOC_EXT, bytes);
        // The files table has no update: delete + insert keeps created_at.
        const current = h.getFile(fileId);
        if (!current) return "nothing";
        h.deleteFile(fileId);
        h.insertFile({
            ...current,
            name,
            size_bytes: bytes.length,
            meta: JSON.stringify({
                ...parseMeta(current.meta),
                blob_ext: TRANSCRIPT_DOC_EXT,
                doc_hash: hash,
                doc_version: TRANSCRIPT_DOC_VERSION,
                status: "done",
            }),
        });
        return "written";
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[transcript-doc] could not write the document of ${fileId} for ${tenant}/${product}:`, err);
        return "nothing";
    }
}
