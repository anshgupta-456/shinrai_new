/**
 * routes/meetings.ts — meeting audio → ASR sidecar → transcript records
 * (P9·1 slice 3 + M5 TranscriptIR blob). Producer: SHRISTYVERSE G.K (JAPAN)
 *
 * POST /agent/meetings/:meeting_id/audio?filename=  body = RAW audio bytes.
 * 202 + a files row kind:'recording' meta{meeting_id,status:'transcribing'};
 * background: BE builds the sidecar multipart (ns from the VERIFIED principal),
 * then writes kind:'transcript' + TranscriptIR blob (meta: pointer + preview)
 * and indexes the transcript text into GBrain under the same ns (Node owns
 * brain writes — the sidecar never touches it). Failures land in
 * meta.status='failed'. The MeetingsView 8s poll surfaces status for free.
 * GET /agent/meetings/:id/transcript — dual-read blob or legacy inline.
 */
import { randomUUID } from "node:crypto";
import { raw, Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { openNs } from "../lib/nsDb.ts";
import type { Product } from "../lib/product.ts";
import { putBlob } from "../lib/blobStore.ts";
import { MEETING_AUDIO_EXT_SET, resolveMeetingAudioExt, extOfFilename } from "../lib/audioFormats.ts";
import { warmPlaybackCache } from "../lib/audioPlayback.ts";
import { brainBaseUrl, index } from "../lib/gbrainClient.ts";
import { generateMeetingMinutes, type TranscriptSegment } from "../lib/meetingMinutes.ts";
import {
    buildTranscriptIR,
    loadTranscriptIR,
    persistTranscriptBlob,
    segmentsFromTranscriptMeta,
} from "../lib/meetingTranscript.ts";
import { parseUiLocale } from "../lib/google/triage.ts";
import { touchMeetingCatalog } from "../lib/meetingCatalog.ts";
import {
    isLocalFirst,
    openLocalChatStore,
    type LocalChatStore,
} from "../lib/localFirst/index.ts";

const MAX_UPLOAD_BYTES = 250 * 1024 * 1024;
const ASR_TIMEOUT_MS = 30 * 60 * 1000;
const BRAIN_TIMEOUT_MS = 120_000;

type FilesHandle = LocalChatStore | ReturnType<typeof openNs>;

function filesHandle(tenant: string, product: Product): FilesHandle {
    if (isLocalFirst() && product !== "factory") {
        return openLocalChatStore(tenant, product);
    }
    return openNs(tenant, product);
}

function asrUrl(): string {
    // Host-side default (:8211). Compose overrides to http://asr:8211 on shinrai-net.
    return (process.env.SHINRAI_ASR_URL || "http://127.0.0.1:8211").replace(/\/+$/, "");
}

interface AsrSegment {
    start: number;
    end: number;
    text: string;
    speaker: string;
}

function asrLanguageParam(raw: unknown): "ja" | "en" | undefined {
    if (raw === "ja" || raw === "en") return raw;
    return undefined; // auto-detect on the ASR sidecar
}

function recordingMetaPatch(row: { meta: string }, patch: Record<string, unknown>): string {
    let base: Record<string, unknown> = {};
    try {
        base = JSON.parse(row.meta || "{}") as Record<string, unknown>;
    } catch {
        base = {};
    }
    return JSON.stringify({ ...base, ...patch });
}

async function transcribeJob(opts: {
    tenant: string;
    product: Product;
    meetingId: string;
    recordingId: string;
    filename: string;
    bytes: Buffer;
    language?: "ja" | "en";
}): Promise<void> {
    const { tenant, product, meetingId, recordingId, filename, bytes, language } = opts;
    const h = filesHandle(tenant, product);
    const fail = (reason: string) => {
        try {
            const row = h.getFile(recordingId);
            if (row) {
                h.deleteFile(recordingId);
                h.insertFile({
                    ...row,
                    meta: recordingMetaPatch(row, {
                        meeting_id: meetingId,
                        status: "failed",
                        reason: reason.slice(0, 200),
                    }),
                });
            }
        } catch {
            /* status best-effort */
        }
        touchMeetingCatalog({
            tenant,
            product,
            meetingId,
            status: "failed",
            title: meetingId,
        });
    };
    try {
        const form = new FormData();
        form.set("tenant_id", tenant);
        form.set("product", product);
        if (language) form.set("language", language);
        form.set("diarize", "1");
        form.set("file", new Blob([new Uint8Array(bytes)]), filename);
        const r = await fetch(`${asrUrl()}/transcribe`, {
            method: "POST",
            body: form,
            signal: AbortSignal.timeout(ASR_TIMEOUT_MS),
        });
        if (!r.ok) {
            fail(`asr ${r.status}: ${(await r.text()).slice(0, 150)}`);
            return;
        }
        const out = (await r.json()) as {
            language: string;
            duration_s: number;
            model: string;
            diarization: string;
            speakers: string[];
            text: string;
            segments: AsrSegment[];
        };

        // recording row → done
        const rec = h.getFile(recordingId);
        if (rec) {
            h.deleteFile(recordingId);
            h.insertFile({
                ...rec,
                meta: recordingMetaPatch(rec, {
                    meeting_id: meetingId,
                    status: "done",
                    duration_s: out.duration_s,
                }),
            });
        }
        // TranscriptIR blob (full segments) + meta pointer/preview (architecture M1 additive)
        const transcriptId = `transcript_${randomUUID().replace(/-/g, "").slice(0, 18)}`;
        const segments: TranscriptSegment[] = (out.segments || []).map((s) => ({
            start: Number(s.start) || 0,
            end: Number(s.end) || 0,
            speaker: String(s.speaker || "UNKNOWN"),
            text: String(s.text || ""),
        }));
        const ir = buildTranscriptIR({
            meetingId,
            language: out.language,
            duration_s: out.duration_s,
            diarization: out.diarization,
            asr_model: out.model,
            speakers: Array.isArray(out.speakers) ? out.speakers.map(String) : [],
            segments,
            full_text: out.text || "",
        });
        const transcriptMeta = persistTranscriptBlob(tenant, product, transcriptId, ir);
        h.insertFile({
            file_id: transcriptId,
            name: `transcript:${meetingId}`,
            kind: "transcript",
            folder: "/transcripts",
            size_bytes: out.text.length,
            meta: JSON.stringify(transcriptMeta),
        });

        touchMeetingCatalog({
            tenant,
            product,
            meetingId,
            title: meetingId,
            status: "transcribed",
            has_transcript: true,
        });

        // Node-owned brain indexing (honest-skip; index() owns the base-off no-op)
        if (brainBaseUrl(product) !== null && out.text.trim()) {
            // group segments into ~900-char chunks with timestamps/speakers preserved
            const chunks: Record<string, unknown>[] = [];
            let buf = "";
            let charPos = 0;
            let chunkStart = 0;
            let chunkEnd = 0;
            let chunkSpeaker = "";
            for (const seg of segments) {
                const line = `[${seg.speaker} ${Math.floor(seg.start / 60)}:${String(Math.floor(seg.start % 60)).padStart(2, "0")}] ${seg.text}`;
                if (buf.length + line.length > 900 && buf) {
                    chunks.push({
                        index: chunks.length,
                        content: buf,
                        page_start: 1,
                        page_end: 1,
                        char_start: charPos - buf.length,
                        char_end: charPos,
                        t_start: chunkStart,
                        t_end: chunkEnd,
                        speaker: chunkSpeaker || null,
                    });
                    buf = "";
                    chunkSpeaker = "";
                }
                if (!buf) {
                    chunkStart = seg.start;
                    chunkSpeaker = seg.speaker;
                }
                chunkEnd = seg.end;
                buf += (buf ? "\n" : "") + line;
                charPos += line.length + 1;
            }
            if (buf) {
                chunks.push({
                    index: chunks.length,
                    content: buf,
                    page_start: 1,
                    page_end: 1,
                    char_start: charPos - buf.length,
                    char_end: charPos,
                    t_start: chunkStart,
                    t_end: chunkEnd,
                    speaker: chunkSpeaker || null,
                });
            }
            await index(
                tenant,
                product,
                {
                    document_id: transcriptId,
                    title: `Meeting transcript ${meetingId}`,
                    source_kind: "meeting_transcript",
                    chunks: chunks.slice(0, 400),
                },
                { warnTag: "meetings", keptNoun: "transcript kept", timeoutMs: BRAIN_TIMEOUT_MS },
            );
        }
        // eslint-disable-next-line no-console
        console.log(`[meetings] transcript ready (${tenant}/${product}/${meetingId}) lang=${out.language} dia=${out.diarization}`);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[meetings] transcribe job failed:", err);
        fail(err instanceof Error ? err.message : "unknown");
    }
}

function transcriptRowForMeeting(
    h: FilesHandle,
    tenant: string,
    product: Product,
    meetingId: string,
): { file_id: string; segments: TranscriptSegment[]; meta: Record<string, unknown> } | null {
    const rows = h.listFiles().filter((f) => f.kind === "transcript");
    for (const row of rows) {
        try {
            const meta = JSON.parse(row.meta || "{}") as Record<string, unknown>;
            if (meta.meeting_id !== meetingId) continue;
            const segments = segmentsFromTranscriptMeta(tenant, product, meta);
            if (segments && segments.length > 0) {
                return { file_id: row.file_id, segments, meta };
            }
        } catch {
            /* skip malformed */
        }
    }
    return null;
}

export function meetingsRouter(): Router {
    const router = Router();

    router.post(
        "/meetings/:meeting_id/minutes/generate",
        requireAuth,
        async (req, res) => {
            const product = productOf(req, res);
            if (product === null) return;
            res.setHeader("Cache-Control", "no-store");
            const tenant = tenantOf(res);
            const meetingId = req.params.meeting_id.slice(0, 120);
            const locale = parseUiLocale(req.query.locale ?? req.query.lang);
            const template =
                typeof req.query.template === "string" ? req.query.template.trim().slice(0, 40) : "";
            const notes =
                typeof req.query.notes === "string" ? req.query.notes.trim().slice(0, 4000) : "";
            const title =
                (typeof req.query.title === "string" && req.query.title.trim()) ||
                (typeof (req.body as { title?: string })?.title === "string" &&
                    (req.body as { title: string }).title.trim()) ||
                meetingId;
            const h = filesHandle(tenant, product);
            const found = transcriptRowForMeeting(h, tenant, product, meetingId);
            if (!found) {
                res.status(404).json({ error: "not_found", message: "transcript not ready" });
                return;
            }
            try {
                const minutes_md = await generateMeetingMinutes({
                    meetingTitle: title.slice(0, 200),
                    segments: found.segments,
                    locale,
                    template: template || undefined,
                    notes: notes || undefined,
                });
                res.json({ minutes_md, meeting_id: meetingId });
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[meetings] minutes generate failed:", err);
                res.status(503).json({ error: "genius_unavailable", message: "minutes generation failed" });
            }
        },
    );

    /** TranscriptIR (blob) or legacy inline segments — dual-read. */
    router.get("/meetings/:meeting_id/transcript", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        const meetingId = req.params.meeting_id.slice(0, 120);
        const h = filesHandle(tenant, product);
        const found = transcriptRowForMeeting(h, tenant, product, meetingId);
        if (!found) {
            res.status(404).json({ error: "not_found", message: "transcript not ready" });
            return;
        }
        const ir = loadTranscriptIR(tenant, product, found.meta);
        if (ir) {
            res.json(ir);
            return;
        }
        res.json({
            schema_version: "shinrai.transcript_ir/v1",
            meeting_id: meetingId,
            run_id: null,
            language: found.meta.language || "und",
            duration_s: found.meta.duration_s || 0,
            diarization: found.meta.diarization || "unavailable",
            asr_model: found.meta.model || "unknown",
            speaker_model: null,
            speakers: found.meta.speakers || [],
            segments: found.segments,
            full_text: found.segments.map((s) => s.text).join("\n"),
            speaker_overrides: {},
            legacy_inline: true,
        });
    });

    router.post(
        "/meetings/:meeting_id/audio",
        requireAuth,
        raw({ type: () => true, limit: MAX_UPLOAD_BYTES }),
        (req, res) => {
            const product = productOf(req, res);
            if (product === null) return;
            res.setHeader("Cache-Control", "no-store");
            const tenant = tenantOf(res);
            const meetingId = req.params.meeting_id.slice(0, 120);
            const filename =
                typeof req.query.filename === "string" && req.query.filename.trim()
                    ? req.query.filename.trim().slice(0, 200)
                    : "recording.webm";
            const language = asrLanguageParam(req.query.lang);
            const bytes = req.body as Buffer;
            if (!Buffer.isBuffer(bytes) || bytes.length === 0) {
                res.status(400).json({ error: "bad_request", message: "audio bytes required" });
                return;
            }
            const h = filesHandle(tenant, product);
            const recordingId = `recording_${randomUUID().replace(/-/g, "").slice(0, 18)}`;
            const ext = resolveMeetingAudioExt(
                filename,
                typeof req.headers["content-type"] === "string" ? req.headers["content-type"] : undefined,
            );
            if (!MEETING_AUDIO_EXT_SET.has(ext)) {
                res.status(415).json({
                    error: "unsupported_format",
                    message: `unsupported audio format ${ext || "(none)"} — use m4a, mp3, wav, webm, qta, mov, or another common audio type`,
                });
                return;
            }
            const baseName = filename.replace(/\.[a-z0-9]{1,8}$/i, "").trim() || "recording";
            const storedFilename = extOfFilename(filename) === ext ? filename : `${baseName}${ext}`;
            let blobOk = false;
            try {
                putBlob(tenant, product, recordingId, ext, bytes);
                blobOk = true;
                warmPlaybackCache(tenant, product, recordingId, ext);
            } catch {
                /* transcript still lands; playback may be unavailable */
            }
            const row = h.insertFile({
                file_id: recordingId,
                name: storedFilename,
                kind: "recording",
                folder: "/recordings",
                size_bytes: bytes.length,
                meta: JSON.stringify({
                    meeting_id: meetingId,
                    status: "transcribing",
                    ...(blobOk ? { blob_ext: ext } : {}),
                }),
            });
            touchMeetingCatalog({
                tenant,
                product,
                meetingId,
                title: baseName.slice(0, 240) || meetingId,
                status: "recording",
            });
            // fire-and-forget; the 8s poll watches meta.status
            void transcribeJob({ tenant, product, meetingId, recordingId, filename: storedFilename, bytes, language });
            res.status(202).json({ recording: row });
        },
    );

    return router;
}
