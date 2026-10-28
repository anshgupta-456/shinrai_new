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
 * PATCH /agent/meetings/:id/speakers — persist S1→name map (does not rewrite ASR labels).
 */
import { randomUUID } from "node:crypto";
import { raw, Router } from "express";
import { principalOf, productOf, requireAuth, tenantOf } from "../middleware/auth.ts";
import { getDb } from "../db/shinraiDb.ts";
import { openNs } from "../lib/nsDb.ts";
import type { Product } from "../lib/product.ts";
import { putBlob } from "../lib/blobStore.ts";
import { MEETING_AUDIO_EXT_SET, resolveMeetingAudioExt, extOfFilename } from "../lib/audioFormats.ts";
import { warmPlaybackCache } from "../lib/audioPlayback.ts";
import { postTranscription } from "../lib/asrTranscribe.ts";
import { describeTransportError, isTransientStatus, retryableFailureMeta } from "../lib/jobRetry.ts";
import { indexTranscriptRow, markTranscriptBrainPending } from "../lib/transcriptBrainIndex.ts";
import { generateMeetingMinutes, type TranscriptSegment } from "../lib/meetingMinutes.ts";
import { namedSegmentsForMinutes } from "../lib/meetingSpeaker.ts";
import {
    buildTranscriptIR,
    loadTranscriptIR,
    persistSpeakerOverrides,
    persistTranscriptBlob,
    segmentsFromTranscriptMeta,
    TRANSCRIPT_IR_SCHEMA,
} from "../lib/meetingTranscript.ts";
import { parseUiLocale } from "../lib/google/triage.ts";
import {
    AudioSessionError,
    closeSession,
    ingestChunk,
    sessionStats,
    type AudioSessionKey,
} from "../lib/meetingAudioSession.ts";
import { startCaptionLoop } from "../lib/meetingCaptions.ts";
import { humanizeSpeakerName } from "../lib/meetingSpeaker.ts";
import { buildMeetingNotes, notesToMarkdown, type MeetingNotes } from "../lib/meetingNotes.ts";
import { indexMeeting } from "../lib/meetingContext.ts";
import { sse } from "../events/emitter.ts";
import { touchMeetingCatalog } from "../lib/meetingCatalog.ts";
import { importMeetTranscripts, meetImportStatus, type MeetTranscriptWriter } from "../lib/google/meetTranscripts.ts";
import {
    isLocalFirst,
    openLocalChatStore,
    type LocalChatStore,
} from "../lib/localFirst/index.ts";

const MAX_UPLOAD_BYTES = 250 * 1024 * 1024;
/** Live-caption chunks are ~100–500 ms of PCM; the express cap is a coarse outer
 *  bound and meetingAudioSession applies the real (env-tunable) per-chunk ceiling. */
const MAX_CHUNK_BYTES = 2 * 1024 * 1024;
const SESSION_ID_RE = /^[A-Za-z0-9_-]{8,64}$/;
const ASR_TIMEOUT_MS = 30 * 60 * 1000;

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
    /** Set by the retry sweep (lib/interruptedJobs.ts): which try this is. */
    retryCount?: number;
}): Promise<void> {
    const { tenant, product, meetingId, recordingId, filename, bytes, language, retryCount } = opts;
    const h = filesHandle(tenant, product);
    // A transcriber that was DOWN, BUSY or TIMED OUT says nothing about the recording: `retryable` makes the sweep run
    // this job again from the stored original. One the transcriber READ and refused (a 4xx) is final.
    const fail = (reason: string, retryable = false) => {
        try {
            const row = h.getFile(recordingId);
            if (row) {
                h.deleteFile(recordingId);
                h.insertFile({
                    ...row,
                    meta: recordingMetaPatch(
                        row,
                        retryable
                            ? { meeting_id: meetingId, ...retryableFailureMeta(reason, retryCount) }
                            : { meeting_id: meetingId, status: "failed", reason: reason.slice(0, 200), retryable: false },
                    ),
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
        let r: Response;
        try {
            r = await postTranscription(
                `${asrUrl()}/transcribe`,
                () => {
                    const form = new FormData();
                    form.set("tenant_id", tenant);
                    form.set("product", product);
                    if (language) form.set("language", language);
                    form.set("diarize", "1");
                    form.set("file", new Blob([new Uint8Array(bytes)]), filename);
                    return form;
                },
                ASR_TIMEOUT_MS,
            );
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error("[meetings] transcriber unreachable:", err);
            fail(describeTransportError(err), true);
            return;
        }
        if (!r.ok) {
            fail(`asr ${r.status}: ${(await r.text()).slice(0, 150)}`, isTransientStatus(r.status));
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
            meta: JSON.stringify({
                ...transcriptMeta,
                // What a citation is titled: the recording's name, not the meeting id ("adhoc-workspace" for every
                // recording made without a calendar event).
                title: filename.replace(/\.[a-z0-9]{1,8}$/i, "").trim().slice(0, 200) || meetingId,
                // Not in the Brain until the index below (or the catch-up after an outage) lands it.
                brain: "pending",
            }),
        });

        touchMeetingCatalog({
            tenant,
            product,
            meetingId,
            title: meetingId,
            status: "transcribed",
            has_transcript: true,
        });

        // Into the Brain from the STORED transcript (lib/transcriptBrainIndex.ts), with the speaker names when there
        // are any. If the Brain is away, the row stays `brain: "pending"` and the retry sweep lands it later — it used
        // to be one try, and a transcript made during an outage never reached the Assistant.
        await indexTranscriptRow(tenant, product, transcriptId);
        // eslint-disable-next-line no-console
        console.log(`[meetings] transcript ready (${tenant}/${product}/${meetingId}) lang=${out.language} dia=${out.diarization}`);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[meetings] transcribe job failed:", err);
        fail(err instanceof Error ? err.message : "unknown");
    }
}

/** Run again a meeting recording's transcription that a restart cut off (lib/interruptedJobs.ts). Ends with the job. */
export function resumeMeetingTranscription(opts: Parameters<typeof transcribeJob>[0]): Promise<void> {
    return transcribeJob(opts);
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

function rewriteFileMeta(h: FilesHandle, fileId: string, meta: Record<string, unknown>): void {
    const row = h.getFile(fileId);
    if (!row) return;
    h.deleteFile(fileId);
    h.insertFile({ ...row, meta: JSON.stringify(meta) });
}

/**
 * Build the live-audio session key from the VERIFIED principal + validated params.
 * The tenant/product never come from the body (invariant #3), and the ids are
 * charset-bounded so they cannot forge a registry key. Returns null after writing
 * the error response — fail-closed like every other route helper here.
 */
function audioSessionKey(
    req: Parameters<Parameters<Router["post"]>[1]>[0],
    res: Parameters<Parameters<Router["post"]>[1]>[1],
    tenant: string,
    product: Product,
): AudioSessionKey | null {
    const sessionId = typeof req.query.session === "string" ? req.query.session.trim() : "";
    if (!SESSION_ID_RE.test(sessionId)) {
        res.status(400).json({
            error: "bad_request",
            message: "session must be 8-64 chars of [A-Za-z0-9_-]",
        });
        return null;
    }
    const meetingId = req.params.meeting_id.slice(0, 120);
    if (!meetingId) {
        res.status(400).json({ error: "bad_request", message: "meeting id required" });
        return null;
    }
    return { tenant, product, meetingId, sessionId };
}

function captionSourceSpeaker(userId: string): string | undefined {
    try {
        const user = getDb().getUserById(userId);
        return humanizeSpeakerName(user?.display_name || user?.email || "") || undefined;
    } catch {
        return undefined;
    }
}

/**
 * Where Google Meet transcripts are written (lib/google/meetTranscripts.ts): the same store, row shape and Brain path as a
 * recording SHINRAI transcribed itself, so the Meetings page, minutes and the Assistant treat both alike. Marked with their
 * Google source so the same transcript is never imported twice.
 */
export function meetTranscriptWriter(tenant: string, product: Product): MeetTranscriptWriter {
    const h = filesHandle(tenant, product);
    return {
        alreadyImported: (name) =>
            h.listFiles().some((r) => {
                if (r.kind !== "transcript") return false;
                try {
                    return (JSON.parse(r.meta || "{}") as { google_transcript?: string }).google_transcript === name;
                } catch {
                    return false;
                }
            }),
        store: async (input) => {
            const transcriptId = `transcript_${randomUUID().replace(/-/g, "").slice(0, 18)}`;
            const ir = buildTranscriptIR({
                meetingId: input.meetingId,
                language: input.language,
                duration_s: input.duration_s,
                // Google named the speakers itself (signed-in participants): no diarisation was needed.
                diarization: "google_meet",
                asr_model: "google-meet-transcript",
                speakers: input.speakers,
                segments: input.segments,
                full_text: input.full_text,
            });
            const transcriptMeta = persistTranscriptBlob(tenant, product, transcriptId, ir);
            h.insertFile({
                file_id: transcriptId,
                name: `transcript:${input.meetingId}`,
                kind: "transcript",
                folder: "/transcripts",
                size_bytes: input.full_text.length,
                meta: JSON.stringify({
                    ...transcriptMeta,
                    title: input.title.slice(0, 200),
                    brain: "pending",
                    source: "google_meet",
                    google_transcript: input.source.transcript,
                    google_conference: input.source.conference,
                    ...(input.source.meeting_code ? { meet_code: input.source.meeting_code } : {}),
                    ...(input.source.started_at ? { started_at: input.source.started_at } : {}),
                }),
            });
            touchMeetingCatalog({
                tenant,
                product,
                meetingId: input.meetingId,
                title: input.title,
                status: "transcribed",
                has_transcript: true,
                ...(input.source.started_at ? { starts_at: input.source.started_at } : {}),
            });
            // Into the Brain like any transcript; if it is away, the catch-up lands it later (brain: "pending").
            void indexTranscriptRow(tenant, product, transcriptId).catch(() => undefined);
            return { meeting_id: input.meetingId };
        },
    };
}

export function meetingsRouter(): Router {
    const router = Router();

    // ── Google Meet transcripts (lib/google/meetTranscripts.ts) ─────────────────────────────────────────────────────
    // The background sync imports them every ~10 minutes; these let the Meetings page show the state and import now.
    router.get("/google-meet/status", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        res.json(meetImportStatus(tenantOf(res), product));
    });
    router.post("/google-meet/import", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        res.json(await importMeetTranscripts(tenant, product, meetTranscriptWriter(tenant, product), { force: true }));
    });

    // ── live captions, Phase 1: upstream audio transport ─────────────────────
    // Upstream is POST chunks (SSE is server→client only, and SHINRAI has no
    // WebSocket — introducing one purely for audio would add a second realtime
    // system). Downstream captions ride the existing SseEmitter in a later phase.
    router.post(
        "/meetings/:meeting_id/audio/chunk",
        requireAuth,
        raw({ type: () => true, limit: MAX_CHUNK_BYTES }),
        (req, res) => {
            const product = productOf(req, res);
            if (product === null) return;
            res.setHeader("Cache-Control", "no-store");
            const key = audioSessionKey(req, res, tenantOf(res), product);
            if (key === null) return;

            const seq = Number(req.query.seq);
            const bytes = req.body as Buffer;
            if (!Buffer.isBuffer(bytes)) {
                res.status(400).json({ error: "bad_request", message: "audio bytes required" });
                return;
            }
            try {
                const result = ingestChunk(key, seq, bytes);
                // Never log audio or its contents — only the accounting (§privacy).
                res.status(202).json(result);
            } catch (err) {
                if (err instanceof AudioSessionError) {
                    res.status(err.status).json({ error: err.code, message: err.message });
                    return;
                }
                throw err;
            }
        },
    );

    // ── presence, events, shared files (Phases 6–7) ──────────────────────────

    /** Observed presence + the event timeline + linked files for one meeting. */
    router.get("/meetings/:meeting_id/overview", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const meetingId = req.params.meeting_id.slice(0, 120);
        const tenant = tenantOf(res);
        const ns = openNs(tenant, product);
        const files = filesHandle(tenant, product);
        const shared = ns.listMeetingSharedFiles(meetingId);
        res.json({
            meeting_id: meetingId,
            participants: ns.listMeetingParticipants(meetingId),
            events: ns.listMeetingEvents(meetingId),
            shared_files: shared.map((s) => ({ ...s, name: files.getFile(s.file_id)?.name ?? s.file_id })),
            transcript_segments: ns.listTranscriptSegments(meetingId).length,
        });
    });

    /**
     * Link an EXISTING file to a meeting (§32/§33). The file is NOT copied — it
     * already lives in the SHINRAI document system and keeps its own indexing.
     * We record only the relationship, which is what makes "what did we discuss
     * when architecture.pdf was shared" answerable.
     */
    router.post("/meetings/:meeting_id/files/:file_id/share", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const meetingId = req.params.meeting_id.slice(0, 120);
        const fileId = req.params.file_id.slice(0, 120);
        const tenant = tenantOf(res);
        const ns = openNs(tenant, product);
        const file = filesHandle(tenant, product).getFile(fileId);
        if (!file) {
            // Fail closed: never invent a file relationship for something the ns
            // does not actually hold.
            res.status(404).json({ error: "not_found", message: "no such file in this namespace" });
            return;
        }
        const atTime = Number(req.query.at_time);
        const participantId =
            typeof req.query.participant === "string" ? req.query.participant.slice(0, 120) : null;
        const link = ns.linkMeetingFile({
            meeting_id: meetingId,
            file_id: fileId,
            participant_id: participantId,
            at_time: Number.isFinite(atTime) ? atTime : null,
        });
        ns.recordMeetingEvent({
            meeting_id: meetingId,
            event_id: `file_${fileId}`,
            kind: "file_shared",
            participant_id: participantId,
            payload: JSON.stringify({ file_id: fileId, name: file.name }),
        });
        res.status(201).json({ shared: link, name: file.name });
    });

    /** Record a link shared in the meeting (§35). Stored, never fetched. */
    router.post("/meetings/:meeting_id/links", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const meetingId = req.params.meeting_id.slice(0, 120);
        const url = typeof (req.body as { url?: string })?.url === "string" ? (req.body as { url: string }).url.trim() : "";
        if (!/^https?:\/\//i.test(url) || url.length > 2000) {
            res.status(400).json({ error: "bad_request", message: "http(s) url required" });
            return;
        }
        const at = Number((req.body as { at?: number })?.at);
        const event = openNs(tenantOf(res), product).recordMeetingEvent({
            meeting_id: meetingId,
            event_id: `link_${Buffer.from(url).toString("base64url").slice(0, 40)}`,
            kind: "link_shared",
            payload: JSON.stringify({ url, at: Number.isFinite(at) ? at : undefined }),
        });
        res.status(201).json({ event });
    });

    // ── meeting notes (Phase 8) + context indexing (Phase 9) ─────────────────

    /**
     * Generate structured notes from the meeting's OWN evidence and index the
     * meeting into the existing context system.
     *
     * Ordering is deliberate: notes are attempted first, but an indexing failure
     * never rolls back notes and a notes failure never blocks indexing the
     * transcript (§44). The transcript is already safe either way.
     */
    router.post("/meetings/:meeting_id/notes/build", requireAuth, async (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        const meetingId = req.params.meeting_id.slice(0, 120);
        const locale = parseUiLocale(req.query.locale ?? req.query.lang);
        const title =
            (typeof req.query.title === "string" && req.query.title.trim()) || meetingId;

        const ns = openNs(tenant, product);
        const files = filesHandle(tenant, product);
        const segments = ns.listTranscriptSegments(meetingId);
        if (segments.length === 0) {
            res.status(404).json({ error: "not_found", message: "no final transcript for this meeting" });
            return;
        }
        const sharedRows = ns.listMeetingSharedFiles(meetingId);

        let notes: MeetingNotes | null = null;
        let notesError: string | null = null;
        try {
            notes = await buildMeetingNotes({
                meetingTitle: title,
                // Namespace comes from the verified session, never the body — the
                // seam binds Spark identity to exactly this (tenant, product).
                ns: { tenantId: tenant, product, userId: principalOf(res) },
                segments,
                participants: ns.listMeetingParticipants(meetingId),
                events: ns.listMeetingEvents(meetingId),
                sharedFiles: sharedRows.map((s) => ({
                    file_id: s.file_id,
                    name: files.getFile(s.file_id)?.name ?? s.file_id,
                    at_time: s.at_time,
                })),
                locale,
            });
            // Derived artefact → the existing document store, not a new one.
            files.insertFile({
                file_id: `meeting_notes_${meetingId}`.slice(0, 120),
                name: `Meeting notes — ${title}`,
                kind: "meeting_notes",
                folder: "/meetings",
                size_bytes: JSON.stringify(notes).length,
                meta: JSON.stringify({ meeting_id: meetingId, notes }),
            });
        } catch (err) {
            // Notes are derived; the meeting stays usable and this is retryable.
            notesError = err instanceof Error ? err.message : "notes generation failed";
            // eslint-disable-next-line no-console
            console.error(`[meetings] notes build failed (${meetingId}):`, err);
        }

        let indexed = { transcript_chunks: 0, notes_chunks: 0, indexed: false };
        try {
            indexed = await indexMeeting({
                tenant,
                product,
                meetingId,
                meetingTitle: title,
                segments,
                notes,
                sharedFiles: sharedRows,
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error(`[meetings] context indexing failed (${meetingId}):`, err);
        }

        res.json({
            meeting_id: meetingId,
            notes,
            notes_error: notesError,
            markdown: notes ? notesToMarkdown(title, notes) : null,
            indexed,
        });
    });

    /** Read previously generated notes (regenerate via the build route). */
    router.get("/meetings/:meeting_id/notes", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const meetingId = req.params.meeting_id.slice(0, 120);
        const row = filesHandle(tenantOf(res), product).getFile(`meeting_notes_${meetingId}`.slice(0, 120));
        if (!row) {
            res.status(404).json({ error: "not_found", message: "notes not generated yet" });
            return;
        }
        try {
            const meta = JSON.parse(row.meta) as { notes?: MeetingNotes };
            res.json({ meeting_id: meetingId, notes: meta.notes ?? null });
        } catch {
            res.status(500).json({ error: "internal_error", message: "notes record unreadable" });
        }
    });

    // Live captions ride the EXISTING SseEmitter — no second realtime system.
    // The browser POSTs audio to the chunk route above and holds this stream open
    // for partial/final captions keyed by a stable segment_id.
    router.get("/meetings/:meeting_id/captions", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        const key = audioSessionKey(req, res, tenantOf(res), product);
        if (key === null) return;
        const lang = req.query.lang;
        const language = lang === "ja" || lang === "en" ? lang : undefined;

        // Opening a caption stream IS an observable join, and closing it is an
        // observable leave (§22) — these are recorded, never inferred from the
        // transcript. The SHINRAI principal is the identity; when we cannot
        // attribute a session it stays unknown rather than guessed.
        const ns = openNs(tenantOf(res), product);
        const principal = principalOf(res);
        const sourceSpeaker = captionSourceSpeaker(principal);
        try {
            ns.upsertMeetingParticipant({
                meeting_id: key.meetingId,
                participant_id: key.sessionId,
                user_id: principal,
                display_name: sourceSpeaker || principal,
                left_at: null,
            });
            ns.recordMeetingEvent({
                meeting_id: key.meetingId,
                event_id: `join_${key.sessionId}`,
                kind: "participant_joined",
                participant_id: key.sessionId,
            });
        } catch (err) {
            // Presence is valuable but must never block captioning.
            // eslint-disable-next-line no-console
            console.error("[meetings] presence join failed:", err);
        }

        const emitter = sse(res);
        const loop = startCaptionLoop({ key, emitter, language, sourceSpeaker });
        // A closed socket ends captioning for THIS session only — the meeting and
        // every other session keep running.
        req.on("close", () => {
            void loop.stop().finally(() => {
                try {
                    const leftAt = new Date().toISOString();
                    ns.upsertMeetingParticipant({
                        meeting_id: key.meetingId,
                        participant_id: key.sessionId,
                        user_id: principal,
                        left_at: leftAt,
                    });
                    ns.recordMeetingEvent({
                        meeting_id: key.meetingId,
                        event_id: `leave_${key.sessionId}`,
                        kind: "participant_left",
                        at: leftAt,
                        participant_id: key.sessionId,
                    });
                } catch {
                    /* presence is best-effort on teardown */
                }
                emitter.close();
            });
        });
    });

    // Session accounting — lets a reconnecting client learn which sequence numbers
    // the server actually holds instead of guessing what to retransmit.
    router.get("/meetings/:meeting_id/audio/session", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const key = audioSessionKey(req, res, tenantOf(res), product);
        if (key === null) return;
        const stats = sessionStats(key);
        if (!stats) {
            res.status(404).json({ error: "not_found", message: "no such audio session" });
            return;
        }
        res.json(stats);
    });

    // End a live session and release its buffered audio. Idempotent.
    router.delete("/meetings/:meeting_id/audio/session", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const key = audioSessionKey(req, res, tenantOf(res), product);
        if (key === null) return;
        res.json({ closed: true, session: closeSession(key) });
    });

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
                const ir = loadTranscriptIR(tenant, product, found.meta);
                const minutes_md = await generateMeetingMinutes({
                    meetingTitle: title.slice(0, 200),
                    segments: namedSegmentsForMinutes(found.segments, ir?.speaker_overrides),
                    locale,
                    template: template || undefined,
                    notes: notes || undefined,
                    ns: { tenantId: tenant, product, userId: principalOf(res) },
                });
                res.json({ minutes_md, meeting_id: meetingId });
            } catch (err) {
                // eslint-disable-next-line no-console
                console.error("[meetings] minutes generate failed:", err);
                res.status(503).json({ error: "genius_unavailable", message: "minutes generation failed" });
            }
        },
    );

    /**
     * The meeting's transcript, whichever way it was made, in one shape, with `source` saying which: an uploaded
     * recording's TranscriptIR (the blob, or legacy inline meta) when there is one, else the live-caption
     * segments (the canonical live transcript — separate from the context index by design, so rebuilding the
     * index never touches it, §29). Two handlers used to share this path and the live one, registered first,
     * always answered: a recording's transcript was unreachable here, and a meeting with nothing came back 200.
     */
    router.get("/meetings/:meeting_id/transcript", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        const meetingId = req.params.meeting_id.slice(0, 120);
        const h = filesHandle(tenant, product);
        const found = transcriptRowForMeeting(h, tenant, product, meetingId);
        if (found) {
            const ir = loadTranscriptIR(tenant, product, found.meta);
            if (ir) {
                res.json({ ...ir, source: "recording" });
                return;
            }
            res.json({
                schema_version: TRANSCRIPT_IR_SCHEMA,
                meeting_id: meetingId,
                source: "recording",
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
            return;
        }
        const live = openNs(tenant, product).listTranscriptSegments(meetingId);
        if (live.length === 0) {
            res.status(404).json({ error: "not_found", message: "transcript not ready" });
            return;
        }
        // An unattributed segment stays UNKNOWN (as an uploaded one does) and names no speaker.
        const speakers = [...new Set(live.map((s) => s.speaker_id).filter((s): s is string => Boolean(s)))];
        res.json({
            schema_version: TRANSCRIPT_IR_SCHEMA,
            meeting_id: meetingId,
            source: "live_captions",
            run_id: null,
            language: "und",
            duration_s: live[live.length - 1].end_time,
            diarization: speakers.length > 0 ? "on" : "unavailable",
            asr_model: live[0].engine || "unknown",
            speaker_model: null,
            speakers,
            segments: live.map((s) => ({
                start: s.start_time,
                end: s.end_time,
                speaker: s.speaker_id || "UNKNOWN",
                text: s.text,
                segment_id: s.segment_id,
            })),
            full_text: live.map((s) => s.text).join("\n"),
            speaker_overrides: {},
        });
    });

    /** Operator S1→name map. Does not rewrite ASR labels; cleared on a new transcript. */
    router.patch("/meetings/:meeting_id/speakers", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        const meetingId = req.params.meeting_id.slice(0, 120);
        const body = (req.body ?? {}) as { overrides?: unknown };
        const h = filesHandle(tenant, product);
        const found = transcriptRowForMeeting(h, tenant, product, meetingId);
        if (!found) {
            res.status(404).json({ error: "not_found", message: "transcript not ready" });
            return;
        }
        const saved = persistSpeakerOverrides(tenant, product, found.meta, body.overrides ?? {});
        if (!saved) {
            res.status(409).json({
                error: "transcript_ir_required",
                message: "speaker names need a TranscriptIR blob; re-transcribe this meeting",
            });
            return;
        }
        // Keep what the row says beyond the transcript itself (its title, what the Brain holds), then give the Brain
        // the transcript again with the new names, so a question about "Sato" finds what S1 said.
        rewriteFileMeta(h, found.file_id, { ...found.meta, ...saved.meta });
        markTranscriptBrainPending(tenant, product, found.file_id);
        void indexTranscriptRow(tenant, product, found.file_id);
        res.json({
            meeting_id: meetingId,
            speaker_overrides: saved.ir.speaker_overrides,
            transcript_content_hash: saved.meta.transcript_content_hash,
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
                    // what was asked for, not what was heard: a resume after a restart asks again
                    ...(language ? { asr_language: language } : {}),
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
