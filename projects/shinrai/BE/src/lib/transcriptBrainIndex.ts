/**
 * transcriptBrainIndex.ts — meeting recordings and audio files reach the Brain, and stay there through an outage.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A transcript used to be indexed exactly once, the moment transcription finished. If the Brain (or its embedder on
 * the GPU box) was away then, the transcript never reached it and nothing said so: the Assistant could not answer
 * from the meeting and cited nothing. An audio file in Files was even marked `done` BEFORE its index was attempted.
 *
 * Now the row records what the Brain holds — meta.brain = "pending" | "indexed" — and indexTranscriptRow() builds
 * the chunks from the STORED transcript (the TranscriptIR blob, else meta.segments), with the speaker names the
 * operator gave. catchUpTranscriptBrainIndex() runs it for every pending row: right after a transcription, every five
 * minutes (the retry sweep in interruptedJobs.ts), and after speakers are renamed, so "what did Sato say" finds the
 * meeting by the real name. A row from before this existed (no `brain` field) is indexed once as well: re-indexing
 * replaces a document under the same id, so that is safe, and it heals any transcript an earlier outage lost.
 *
 * Two kinds of rows hold a transcript:
 *   - kind "transcript": a meeting recording's transcript (routes/meetings.ts); the recording row itself is not
 *     indexed, its transcript is.
 *   - kind "recording" with no meeting_id: an audio file uploaded to Files (routes/ingest.ts); the file IS the
 *     document, and its transcript is a TranscriptIR blob too (older rows: meta.segments).
 */
import type { FileRow } from "../types/shinraiDb.d.ts";
import type { Product } from "./product.ts";
import { brainBaseUrl, deleteDocument, index, type IndexArgs } from "./gbrainClient.ts";
import { withContextualIndexArgs } from "./contextualPrefix.ts";
import { TRANSCRIPT_CHUNK_MAX_CHARS } from "./transcriptChunks.ts";
import { loadTranscriptIR, segmentsFromTranscriptMeta } from "./meetingTranscript.ts";
import type { TranscriptSegment } from "./meetingMinutes.ts";
import { speakerOverrideNameMap } from "./meetingSpeaker.ts";
import { getDb } from "../db/shinraiDb.ts";
import { isLocalFirst, openMirrorStore } from "./localFirst/index.ts";
import { MAX_INDEX_CHUNKS, brainIndexTimeoutMs } from "./brainIndexLimit.ts";
import { TRANSCRIPT_DOC_VERSION, isMeetingTranscript, transcriptMeeting, writeTranscriptDocument } from "./transcriptDocument.ts";
import { FOLLOW_UP_FRESH_MS, followUpDue, suggestNextMeeting, type FollowUpDeps } from "./meetingFollowUp.ts";

// The Brain's own per-document limit and a wait that grows with the transcript (both shared with Files: brainIndexLimit.ts).
/** Waits between tries after the Brain refused: 5 min, doubling, capped at 6 h. */
const RETRY_BASE_MS = 5 * 60_000;
const RETRY_CAP_MS = 6 * 3600_000;

export type TranscriptRowKind = "meeting" | "audio";

/**
 * Which kind of transcript a row holds, or null when it holds none to index. A superseded one (Google's own transcript
 * of the same meeting replaced it, routes/meetings.ts) is kept but is not the meeting's transcript any more: not indexed.
 * Pure.
 */
export function transcriptRowKind(row: Pick<FileRow, "kind">, meta: Record<string, unknown>): TranscriptRowKind | null {
    if (meta.superseded === true) return null;
    if (row.kind === "transcript") return "meeting";
    if (row.kind === "recording" && !meta.meeting_id && meta.status === "done" && Array.isArray(meta.segments)) {
        return "audio";
    }
    return null;
}

function clock(seconds: number): string {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/**
 * Pack transcript lines into ~1500-char chunks: `[Speaker m:ss] text`, with the speaker's operator-given name when
 * there is one. Each chunk carries its character span and its time span, so a citation can say where in the
 * recording the words were spoken. Pure.
 */
export function transcriptIndexChunks(
    segments: TranscriptSegment[],
    names: Record<string, string> = {},
): Array<Record<string, unknown>> {
    const chunks: Array<Record<string, unknown>> = [];
    let buf = "";
    let charPos = 0;
    let tStart = 0;
    let tEnd = 0;
    let firstSpeaker = "";
    const flush = () => {
        if (!buf) return;
        chunks.push({
            index: chunks.length,
            content: buf,
            page_start: 1,
            page_end: 1,
            char_start: charPos - buf.length,
            char_end: charPos,
            t_start: tStart,
            t_end: tEnd,
            speaker: firstSpeaker || null,
        });
        buf = "";
    };
    for (const seg of segments) {
        const text = String(seg.text ?? "").trim();
        if (!text) continue;
        const speaker = names[seg.speaker] ?? seg.speaker ?? "UNKNOWN";
        const line = `[${speaker} ${clock(seg.start)}] ${text}`;
        if (buf && buf.length + line.length + 1 > TRANSCRIPT_CHUNK_MAX_CHARS) flush();
        if (!buf) {
            tStart = Number(seg.start) || 0;
            firstSpeaker = speaker;
        }
        tEnd = Number(seg.end) || tStart;
        // charPos counts the joined text: a newline joins lines inside a chunk.
        if (buf) {
            buf += "\n";
            charPos += 1;
        }
        buf += line;
        charPos += line.length;
    }
    flush();
    return chunks.slice(0, MAX_INDEX_CHUNKS);
}

/**
 * The title a citation shows. A meeting is named as its document in Files names it (`meetingTitle`: its calendar event's
 * title, else its recording's name — lib/transcriptDocument.ts `transcriptMeeting`), so a citation and the document it
 * opens agree; it showed "recording-1793339589309" beside a document called "meeting test". Without one: the recording's
 * name, then the meeting id. An audio file is named after its file.
 */
export function transcriptTitle(
    row: Pick<FileRow, "name">,
    meta: Record<string, unknown>,
    kind: TranscriptRowKind,
    meetingTitle?: string,
): string {
    if (kind === "audio") return row.name;
    const named = typeof meta.title === "string" && meta.title.trim() ? meta.title.trim() : "";
    const meeting = typeof meta.meeting_id === "string" ? meta.meeting_id : "";
    return `Meeting transcript: ${meetingTitle?.trim() || named || meeting || row.name}`.slice(0, 240);
}

function parseMeta(raw: string | null | undefined): Record<string, unknown> {
    try {
        const v = JSON.parse(raw || "{}");
        return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
    } catch {
        return {};
    }
}

/** Merge into a row's meta (the files table has no update; delete + insert keeps created_at). */
function patchRowMeta(tenant: string, product: Product, fileId: string, patch: Record<string, unknown>): void {
    const h = openMirrorStore(tenant, product);
    const current = h.getFile(fileId);
    if (!current) return;
    h.deleteFile(fileId);
    h.insertFile({ ...current, meta: JSON.stringify({ ...parseMeta(current.meta), ...patch }) });
}

/** The Brain write for one transcript row, or null when it holds nothing to index. */
export function transcriptIndexArgs(
    tenant: string,
    product: Product,
    row: Pick<FileRow, "file_id" | "name" | "kind" | "meta"> & { created_at?: string },
): IndexArgs | null {
    const meta = parseMeta(row.meta);
    const kind = transcriptRowKind(row, meta);
    if (kind === null) return null;
    // The stored transcript: the full TranscriptIR blob when there is one, else the segments kept in meta.
    const segments: TranscriptSegment[] | null = segmentsFromTranscriptMeta(tenant, product, meta);
    if (!segments || segments.length === 0) return null;
    const ir = loadTranscriptIR(tenant, product, meta);
    const names = speakerOverrideNameMap(
        ir?.speaker_overrides ?? (meta.speaker_overrides as Parameters<typeof speakerOverrideNameMap>[0]),
    );
    const chunks = transcriptIndexChunks(segments, names);
    if (chunks.length === 0) return null;
    return {
        document_id: row.file_id,
        title: transcriptTitle(
            row,
            meta,
            kind,
            kind === "meeting" && row.created_at ? transcriptMeeting(tenant, product, { created_at: row.created_at }, meta).title : undefined,
        ),
        source_kind: kind === "meeting" ? "meeting_transcript" : "audio_transcript",
        chunks: chunks as unknown as IndexArgs["chunks"],
    };
}

export type IndexOutcome = "indexed" | "brain_down" | "nothing" | "off";

/**
 * Index one transcript row and record the outcome on it: `brain: "indexed"`, or `brain: "pending"` with the next
 * try time when the Brain refused. Never throws.
 */
export async function indexTranscriptRow(
    tenant: string,
    product: Product,
    fileId: string,
    opts: { now?: number; followUpDeps?: FollowUpDeps } = {},
): Promise<IndexOutcome> {
    // The transcript's document in Files first (lib/transcriptDocument.ts): it exists whether or not the Brain is there,
    // and it is rewritten here whenever what the Brain is given changes (a rename, a restored transcript).
    writeTranscriptDocument(tenant, product, fileId);
    // An agreed next meeting becomes a calendar draft in Approvals (lib/meetingFollowUp.ts): once per transcript text,
    // in the background, never holding up the index.
    void suggestNextMeeting(tenant, product, fileId, opts.followUpDeps).catch(() => undefined);
    if (brainBaseUrl(product) === null || (isLocalFirst() && product !== "factory")) return "off";
    // One index per transcript at a time. A request that arrives meanwhile (speakers renamed while the first index
    // is still running) is not dropped: the running one goes once more when it finishes, with what the row says
    // then — otherwise the older names could land last.
    const key = rowKey(tenant, product, fileId);
    const running = inFlight.get(key);
    if (running) {
        running.again = true;
        return running.done;
    }
    const entry: { again: boolean; done: Promise<IndexOutcome> } = { again: false, done: Promise.resolve("nothing") };
    entry.done = (async () => {
        let outcome: IndexOutcome;
        do {
            entry.again = false;
            outcome = await indexOnce(tenant, product, fileId, opts.now ?? Date.now());
        } while (entry.again && outcome !== "brain_down");
        return outcome;
    })().finally(() => inFlight.delete(key));
    inFlight.set(key, entry);
    return entry.done;
}

const inFlight = new Map<string, { again: boolean; done: Promise<IndexOutcome> }>();
const rowKey = (tenant: string, product: Product, fileId: string) => `${tenant}\u0000${product}\u0000${fileId}`;

/** True while this transcript is being indexed by this process (the catch-up leaves it to that run). */
export function transcriptIndexInFlight(tenant: string, product: Product, fileId: string): boolean {
    return inFlight.has(rowKey(tenant, product, fileId));
}

async function indexOnce(tenant: string, product: Product, fileId: string, now: number): Promise<IndexOutcome> {
    try {
        const row = openMirrorStore(tenant, product).getFile(fileId);
        if (!row) return "nothing";
        const args = transcriptIndexArgs(tenant, product, row);
        if (args === null) {
            patchRowMeta(tenant, product, fileId, { brain: "nothing" });
            return "nothing";
        }
        const done = await index(tenant, product, await withContextualIndexArgs(args), {
            warnTag: "transcript-brain",
            keptNoun: "transcript kept",
            timeoutMs: brainIndexTimeoutMs(args.chunks.length),
        });
        if (done === null) {
            const tries = Number(parseMeta(row.meta).brain_tries) || 0;
            patchRowMeta(tenant, product, fileId, {
                brain: "pending",
                brain_tries: tries + 1,
                brain_retry_at: new Date(now + Math.min(RETRY_BASE_MS * 2 ** tries, RETRY_CAP_MS)).toISOString(),
            });
            return "brain_down";
        }
        // Deleted, or replaced by Google's transcript, while the Brain was writing it: take it back out, or the
        // Assistant would go on citing a transcript nobody can see any more.
        const after = openMirrorStore(tenant, product).getFile(fileId);
        if (!after || parseMeta(after.meta).superseded === true) {
            deleteDocument(tenant, product, fileId);
            return "nothing";
        }
        patchRowMeta(tenant, product, fileId, {
            brain: "indexed",
            brain_indexed_at: new Date(now).toISOString(),
            brain_tries: 0,
            brain_retry_at: null,
            // What Files' viewer reads to offer the Brain's text of a document (FileViewer fileHasExtractedView).
            chunks_indexed: done.chunks_indexed,
        });
        return "indexed";
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[transcript-brain] index of ${fileId} failed for ${tenant}/${product}:`, err);
        return "brain_down";
    }
}

/** Mark a transcript for re-indexing (its text or its speaker names changed). */
export function markTranscriptBrainPending(tenant: string, product: Product, fileId: string): void {
    try {
        patchRowMeta(tenant, product, fileId, { brain: "pending", brain_tries: 0, brain_retry_at: null });
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[transcript-brain] could not mark ${fileId} pending:`, err);
    }
}

/** Whether a row is waiting for the Brain at `now`. Pure. */
export function transcriptNeedsIndex(row: Pick<FileRow, "kind" | "meta">, now: number): boolean {
    const meta = parseMeta(row.meta);
    if (transcriptRowKind(row, meta) === null) return false;
    // No field at all: a transcript from before this existed. Index it once.
    if (meta.brain === undefined) return true;
    if (meta.brain !== "pending") return false;
    const at = typeof meta.brain_retry_at === "string" ? Date.parse(meta.brain_retry_at) : NaN;
    return !Number.isFinite(at) || at <= now;
}

let sweeping = false;

/**
 * Index every transcript the Brain does not hold yet, oldest first, across all Core namespaces. Stops at the first
 * refusal (the Brain is down; the rows keep their place for the next sweep). One sweep at a time. Never throws.
 */
export async function catchUpTranscriptBrainIndex(opts: { now?: number; limit?: number; followUpDeps?: FollowUpDeps } = {}): Promise<{
    indexed: number;
    brain_down: boolean;
}> {
    const result = { indexed: 0, brain_down: false };
    if (sweeping || isLocalFirst()) return result;
    sweeping = true;
    try {
        const now = opts.now ?? Date.now();
        // Transcripts made before they had a document, or written under an older version of it, get it (again). The
        // Brain copy is named after the same meeting, so one the Brain holds is indexed again with it: a citation and the
        // document it opens must agree. (No Brain: the document alone — it is a file of its own.)
        for (const r of getDb().listTranscriptRowsWithoutDocument(TRANSCRIPT_DOC_VERSION)) {
            if (!isMeetingTranscript(r, parseMeta(r.meta))) continue;
            const before = parseMeta(r.meta).brain;
            const written = writeTranscriptDocument(r.tenant_id, r.product, r.file_id);
            if (written === "written" && before === "indexed" && !transcriptIndexInFlight(r.tenant_id, r.product, r.file_id)) {
                const outcome = await indexTranscriptRow(r.tenant_id, r.product, r.file_id, { now, followUpDeps: opts.followUpDeps });
                if (outcome === "indexed") result.indexed += 1;
                if (outcome === "brain_down") {
                    result.brain_down = true;
                    break;
                }
            }
        }
        const rows = getDb()
            .listTranscriptRows()
            .filter((r) => transcriptNeedsIndex(r, now) && !transcriptIndexInFlight(r.tenant_id, r.product, r.file_id))
            .slice(0, opts.limit ?? 20);
        for (const row of result.brain_down ? [] : rows) {
            const outcome = await indexTranscriptRow(row.tenant_id, row.product, row.file_id, { now, followUpDeps: opts.followUpDeps });
            if (outcome === "indexed") result.indexed += 1;
            if (outcome === "brain_down") {
                result.brain_down = true;
                break;
            }
        }
        // A transcript never looked at for a next meeting (indexed before that look existed, or the fast model was away
        // when it was indexed — nothing is stored then) is looked at now, one at a time; the look keeps its own rules.
        for (const r of getDb()
            .listTranscriptRowsWithoutFollowUp(new Date(now - FOLLOW_UP_FRESH_MS).toISOString())
            .filter((x) => x.product === "corporate" && followUpDue(x, now))) {
            await suggestNextMeeting(r.tenant_id, r.product, r.file_id, opts.followUpDeps).catch(() => undefined);
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[transcript-brain] catch-up failed:", err);
    } finally {
        sweeping = false;
    }
    if (result.indexed > 0 || result.brain_down) {
        // eslint-disable-next-line no-console
        console.log(
            `[transcript-brain] ${result.indexed} transcript(s) indexed${result.brain_down ? "; the Brain refused, retrying later" : ""}`,
        );
    }
    return result;
}

const CATCH_UP_START_MS = 30_000;
const CATCH_UP_EVERY_MS = 5 * 60_000;

/**
 * Startup hook (server.ts): the catch-up shortly after start (the Brain may come up after Core at logon), then every
 * five minutes. SHINRAI_TRANSCRIPT_BRAIN_CATCHUP=0 turns it off. Returns false when off.
 */
export function scheduleTranscriptBrainCatchUp(env: NodeJS.ProcessEnv = process.env): boolean {
    if (env.SHINRAI_TRANSCRIPT_BRAIN_CATCHUP === "0") return false;
    const run = () => {
        void catchUpTranscriptBrainIndex();
    };
    setTimeout(run, CATCH_UP_START_MS).unref?.();
    setInterval(run, CATCH_UP_EVERY_MS).unref?.();
    return true;
}
