/**
 * meetingContext.ts — meetings become a SHINRAI context source (spec §22/§37).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * There is deliberately NO meeting vector database, NO meeting embedding service
 * and NO meeting retrieval path here. This module does one thing: turn a finished
 * meeting into chunks and hand them to the EXISTING `gbrainClient.index()`, the
 * same call the ingest and files lanes already use. Retrieval, embeddings, fusion
 * and reranking are untouched — a meeting is simply another document.
 *
 * Two documents are indexed per meeting, deliberately kept apart (§29/§40):
 *   - the TRANSCRIPT  — canonical, verbatim, speaker+timestamp attributed;
 *   - the NOTES       — derived interpretation, lower evidence precedence.
 * Keeping them separate lets an answer distinguish "what participants said" from
 * "what the summary concluded", instead of blending the two.
 *
 * Indexing is FAIL-SOFT (§44): the transcript and notes are already persisted, so
 * an index failure is logged and retried later — it must never destroy either.
 */
import { brainBaseUrl, index } from "./gbrainClient.ts";
import type { Product } from "./product.ts";
import type { MeetingNotes } from "./meetingNotes.ts";
import type { MeetingSharedFileRow, TranscriptSegmentRow } from "../types/shinraiDb.d.ts";

const INDEX_TIMEOUT_MS = Number(process.env.SHINRAI_MEETING_INDEX_TIMEOUT_MS) || 120_000;
/** Target chunk size in characters — matches the existing meetings lane. */
const CHUNK_CHARS = Number(process.env.SHINRAI_MEETING_CHUNK_CHARS) || 900;

function fmtTime(seconds: number): string {
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
}

/**
 * Group transcript segments into retrievable chunks.
 *
 * Every chunk carries the metadata §24 asks for, so a retrieved passage can say
 * WHERE it came from: which meeting, which speaker, which second. Without that a
 * meeting answer cannot be traced back and the TRUST property is lost.
 */
export function transcriptChunks(
    meetingId: string,
    meetingTitle: string,
    segments: TranscriptSegmentRow[],
): Array<Record<string, unknown>> {
    const chunks: Array<Record<string, unknown>> = [];
    let buf: string[] = [];
    let bufLen = 0;
    let charPos = 0;
    let startTime = segments.length ? segments[0].start_time : 0;
    let endTime = startTime;
    const speakers = new Set<string>();

    const flush = () => {
        if (!buf.length) return;
        const content = buf.join("\n");
        chunks.push({
            index: chunks.length,
            content,
            char_start: charPos - content.length,
            char_end: charPos,
            // The existing lane uses page_start/page_end; keep the shape identical.
            page_start: 1,
            page_end: 1,
            source_type: "meeting",
            meeting_id: meetingId,
            meeting_title: meetingTitle,
            start_time: startTime,
            end_time: endTime,
            speakers: [...speakers],
        });
        buf = [];
        bufLen = 0;
        speakers.clear();
    };

    for (const seg of segments) {
        const speaker = seg.speaker_id ?? "Speaker";
        const line = `[${speaker} ${fmtTime(seg.start_time)}] ${seg.text}`;
        if (bufLen + line.length > CHUNK_CHARS && buf.length) {
            flush();
            startTime = seg.start_time;
        }
        if (!buf.length) startTime = seg.start_time;
        buf.push(line);
        bufLen += line.length + 1;
        charPos += line.length + 1;
        endTime = seg.end_time;
        speakers.add(speaker);
    }
    flush();
    return chunks;
}

/** Notes render as their own small document — derived, and labelled as such. */
export function notesChunks(
    meetingId: string,
    meetingTitle: string,
    notes: MeetingNotes,
    sharedFiles: MeetingSharedFileRow[],
): Array<Record<string, unknown>> {
    const parts: string[] = [];
    if (notes.summary_short) parts.push(`Summary: ${notes.summary_short}`);
    if (notes.summary_detailed) parts.push(notes.summary_detailed);
    for (const t of notes.topics) parts.push(`Topic — ${t.topic}: ${t.summary}`);
    for (const d of notes.decisions) {
        parts.push(`Decision: ${d.decision}${d.start_time !== undefined ? ` (at ${fmtTime(d.start_time)})` : ""}`);
    }
    for (const a of notes.action_items) {
        parts.push(`Action: ${a.task} — owner ${a.owner}, deadline ${a.deadline}`);
    }
    for (const q of notes.open_questions) parts.push(`Open question: ${q}`);
    if (notes.participants.length) {
        parts.push(`Participants present: ${notes.participants.map((p) => p.display_name).join(", ")}`);
    }
    if (notes.shared_files.length) {
        parts.push(`Files shared: ${notes.shared_files.map((f) => f.name).join(", ")}`);
    }

    const chunks: Array<Record<string, unknown>> = [];
    let buf: string[] = [];
    let len = 0;
    let pos = 0;
    const flush = () => {
        if (!buf.length) return;
        const content = buf.join("\n\n");
        chunks.push({
            index: chunks.length,
            content,
            char_start: pos - content.length,
            char_end: pos,
            page_start: 1,
            page_end: 1,
            source_type: "meeting_notes",
            meeting_id: meetingId,
            meeting_title: meetingTitle,
            // Files are named on the chunk so "which file did we discuss" can match.
            shared_file_ids: sharedFiles.map((f) => f.file_id),
        });
        buf = [];
        len = 0;
    };
    for (const p of parts) {
        if (len + p.length > CHUNK_CHARS && buf.length) flush();
        buf.push(p);
        len += p.length + 2;
        pos += p.length + 2;
    }
    flush();
    return chunks;
}

export interface IndexMeetingInput {
    tenant: string;
    product: Product;
    meetingId: string;
    meetingTitle: string;
    segments: TranscriptSegmentRow[];
    notes?: MeetingNotes | null;
    sharedFiles?: MeetingSharedFileRow[];
}

export interface IndexMeetingResult {
    transcript_chunks: number;
    notes_chunks: number;
    indexed: boolean;
}

/**
 * Index a meeting into the existing context system. Never throws: the caller has
 * already persisted the canonical record, and a retrieval index is rebuildable.
 */
export async function indexMeeting(input: IndexMeetingInput): Promise<IndexMeetingResult> {
    const out: IndexMeetingResult = { transcript_chunks: 0, notes_chunks: 0, indexed: false };
    if (brainBaseUrl(input.product) === null) return out; // grounding off — honest no-op

    const tChunks = transcriptChunks(input.meetingId, input.meetingTitle, input.segments);
    if (tChunks.length) {
        const res = await index(
            input.tenant,
            input.product,
            {
                document_id: `meeting_transcript_${input.meetingId}`,
                title: `Meeting transcript — ${input.meetingTitle}`,
                source_kind: "meeting",
                chunks: tChunks,
            },
            { warnTag: "meetings", keptNoun: "transcript kept", timeoutMs: INDEX_TIMEOUT_MS },
        );
        out.transcript_chunks = res?.chunks_indexed ?? 0;
        out.indexed = Boolean(res?.ok);
    }

    if (input.notes) {
        const nChunks = notesChunks(
            input.meetingId,
            input.meetingTitle,
            input.notes,
            input.sharedFiles ?? [],
        );
        if (nChunks.length) {
            const res = await index(
                input.tenant,
                input.product,
                {
                    document_id: `meeting_notes_${input.meetingId}`,
                    title: `Meeting notes — ${input.meetingTitle}`,
                    source_kind: "meeting_notes",
                    chunks: nChunks,
                },
                { warnTag: "meetings", keptNoun: "notes kept", timeoutMs: INDEX_TIMEOUT_MS },
            );
            out.notes_chunks = res?.chunks_indexed ?? 0;
        }
    }
    return out;
}
