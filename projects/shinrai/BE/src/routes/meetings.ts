/**
 * routes/meetings.ts — meeting audio → ASR sidecar → transcript records
 * (P9·1 slice 3). Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * POST /agent/meetings/:meeting_id/audio?filename=  body = RAW audio bytes.
 * 202 + a files row kind:'recording' meta{meeting_id,status:'transcribing'};
 * background: BE builds the sidecar multipart (ns from the VERIFIED principal),
 * then writes kind:'transcript' (meta: language/speakers/segments) and indexes
 * the transcript text into GBrain under the same ns (Node owns brain writes —
 * the sidecar never touches it). Failures land in meta.status='failed'.
 * The MeetingsView 8s poll surfaces status for free.
 */
import { randomUUID } from "node:crypto";
import { raw, Router } from "express";
import { productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import type { Product } from "../lib/product.ts";

const MAX_UPLOAD_BYTES = 250 * 1024 * 1024;
const ASR_TIMEOUT_MS = 30 * 60 * 1000;
const BRAIN_TIMEOUT_MS = 120_000;
const MAX_META_SEGMENTS = 800;

function asrUrl(): string {
    return (process.env.SHINRAI_ASR_URL || "http://asr:8211").replace(/\/+$/, "");
}

interface AsrSegment {
    start: number;
    end: number;
    text: string;
    speaker: string;
}

async function transcribeJob(opts: {
    tenant: string;
    product: Product;
    meetingId: string;
    recordingId: string;
    filename: string;
    bytes: Buffer;
}): Promise<void> {
    const { tenant, product, meetingId, recordingId, filename, bytes } = opts;
    const h = getDb().open(tenant, product);
    const fail = (reason: string) => {
        try {
            const row = h.getFile(recordingId);
            if (row) {
                h.deleteFile(recordingId);
                h.insertFile({ ...row, meta: JSON.stringify({ meeting_id: meetingId, status: "failed", reason: reason.slice(0, 200) }) });
            }
        } catch {
            /* status best-effort */
        }
    };
    try {
        const form = new FormData();
        form.set("tenant_id", tenant);
        form.set("product", product);
        form.set("language", "auto" as never);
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
            h.insertFile({ ...rec, meta: JSON.stringify({ meeting_id: meetingId, status: "done", duration_s: out.duration_s }) });
        }
        // transcript record (segments capped for meta sanity)
        const transcriptId = `transcript_${randomUUID().replace(/-/g, "").slice(0, 18)}`;
        h.insertFile({
            file_id: transcriptId,
            name: `transcript:${meetingId}`,
            kind: "transcript",
            folder: "/transcripts",
            size_bytes: out.text.length,
            meta: JSON.stringify({
                meeting_id: meetingId,
                language: out.language,
                model: out.model,
                diarization: out.diarization,
                speakers: out.speakers,
                duration_s: out.duration_s,
                segments: out.segments.slice(0, MAX_META_SEGMENTS),
            }),
        });

        // Node-owned brain indexing (honest-skip)
        const brainBase = process.env.SHINRAI_BRAIN_URL;
        if (brainBase && out.text.trim()) {
            // group segments into ~900-char chunks with timestamps preserved
            const chunks: { index: number; content: string; page_start: number; page_end: number; char_start: number; char_end: number }[] = [];
            let buf = "";
            let charPos = 0;
            for (const seg of out.segments) {
                const line = `[${seg.speaker} ${Math.floor(seg.start / 60)}:${String(Math.floor(seg.start % 60)).padStart(2, "0")}] ${seg.text}`;
                if (buf.length + line.length > 900 && buf) {
                    chunks.push({ index: chunks.length, content: buf, page_start: 1, page_end: 1, char_start: charPos - buf.length, char_end: charPos });
                    buf = "";
                }
                buf += (buf ? "\n" : "") + line;
                charPos += line.length + 1;
            }
            if (buf) chunks.push({ index: chunks.length, content: buf, page_start: 1, page_end: 1, char_start: charPos - buf.length, char_end: charPos });
            try {
                await fetch(`${brainBase.replace(/\/+$/, "")}/index`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    signal: AbortSignal.timeout(BRAIN_TIMEOUT_MS),
                    body: JSON.stringify({
                        tenant_id: tenant,
                        product,
                        document_id: transcriptId,
                        title: `Meeting transcript ${meetingId}`,
                        chunks: chunks.slice(0, 400),
                    }),
                });
            } catch (err) {
                // eslint-disable-next-line no-console
                console.warn("[meetings] brain index failed (transcript kept):", err);
            }
        }
        // eslint-disable-next-line no-console
        console.log(`[meetings] transcript ready (${tenant}/${product}/${meetingId}) lang=${out.language} dia=${out.diarization}`);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[meetings] transcribe job failed:", err);
        fail(err instanceof Error ? err.message : "unknown");
    }
}

export function meetingsRouter(): Router {
    const router = Router();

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
            const bytes = req.body as Buffer;
            if (!Buffer.isBuffer(bytes) || bytes.length === 0) {
                res.status(400).json({ error: "bad_request", message: "audio bytes required" });
                return;
            }
            const h = getDb().open(tenant, product);
            const recordingId = `recording_${randomUUID().replace(/-/g, "").slice(0, 18)}`;
            const row = h.insertFile({
                file_id: recordingId,
                name: filename,
                kind: "recording",
                folder: "/recordings",
                size_bytes: bytes.length,
                meta: JSON.stringify({ meeting_id: meetingId, status: "transcribing" }),
            });
            // fire-and-forget; the 8s poll watches meta.status
            void transcribeJob({ tenant, product, meetingId, recordingId, filename, bytes });
            res.status(202).json({ recording: row });
        },
    );

    return router;
}
