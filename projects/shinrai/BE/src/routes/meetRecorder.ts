/**
 * routes/meetRecorder.ts — what the SHINRAI Meet-recorder browser extension talks to.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 *   POST /agent/recorder/pair      (a signed-in SHINRAI session) → a recorder token the extension keeps. The token can only
 *                                   call the routes below: every other route refuses it (middleware/auth.ts).
 *   GET  /agent/recorder/status    (recorder token) → is the pairing still good, and for whom.
 *   GET  /agent/recorder/lookup?code=abc-mnop-xyz → which SHINRAI meeting this Google Meet is (the calendar event with that
 *                                   Meet link), and whether Google is expected to transcribe it itself.
 *   POST /agent/recorder/chunk?session=&seq=&meeting=&code=&mime=  body = one piece of audio, kept on disk at once.
 *   GET  /agent/recorder/session?session=  → which pieces the server holds (a reconnecting extension resends the rest).
 *   POST /agent/recorder/finish?session=&lang=  → join the pieces and transcribe, exactly like an uploaded recording.
 *
 * A meeting that nobody finished (the laptop closed, the tab crashed) is finished by the sweep after a few quiet minutes,
 * so audio already sent is never lost and never stays half-done.
 */
import { raw, Router } from "express";
import { principalOf, productOf, requireAuth, requireRecorder, sessionOfRequest, mintRecorderToken, tenantOf } from "../middleware/auth.ts";
import type { Product } from "../lib/product.ts";
import {
    MAX_PIECE_BYTES,
    RecorderError,
    abandonAfterMinutes,
    abandonSession,
    cleanFinished,
    idleFinishMinutes,
    idleSessions,
    isValidSessionId,
    joinPieces,
    markFinished,
    putPiece,
    recordingFilename,
    sessionState,
} from "../lib/meetRecorder.ts";
import { MEET_SCOPE, matchCalendarEvent, meetCalendarCandidates, meetingCodeOf } from "../lib/google/meetTranscripts.ts";
import { isPublicMailDomain } from "../lib/google/correspondents.ts";
import { openCredentialStore } from "../lib/localFirst/index.ts";
import { startRecording } from "./meetings.ts";

const MEETING_ID_RE = /^[A-Za-z0-9_.:-]{1,120}$/;
const CODE_RE = /^[a-z]{3,4}-[a-z]{3,4}-[a-z]{3,4}$/;

type Finish = { ok: true; recording_id: string; missing: number[]; already: boolean } | { ok: false; status: number; error: string; message: string };

/** Join a session's pieces and start transcribing them. Idempotent: a second call returns the first call's recording. */
export function finishRecorderSession(
    tenant: string,
    product: Product,
    session: string,
    opts: { language?: "ja" | "en" } = {},
): Finish {
    try {
        const state = sessionState(tenant, product, session);
        if (state.finished) return { ok: true, recording_id: state.finished.recording_id, missing: [], already: true };
        const { bytes, missing, meta } = joinPieces(tenant, product, session);
        if (!meta) return { ok: false, status: 409, error: "no_meeting", message: "the recording has no meeting recorded with it" };
        const filename = recordingFilename(meta.meet_code, meta.mime, meta.started_at);
        const started = startRecording({
            tenant,
            product,
            meetingId: meta.meeting_id,
            filename,
            bytes,
            language: opts.language,
            contentType: meta.mime,
            extra: {
                source: "extension",
                recorded_by: meta.recorded_by,
                ...(meta.meet_code ? { meet_code: meta.meet_code } : {}),
                ...(missing.length > 0 ? { missing_pieces: missing.length } : {}),
            },
        });
        if ("error" in started) return { ok: false, status: started.status, error: started.error, message: started.message };
        markFinished(tenant, product, session, started.recordingId);
        return { ok: true, recording_id: started.recordingId, missing, already: false };
    } catch (err) {
        if (err instanceof RecorderError) return { ok: false, status: err.status, error: err.code, message: err.message };
        throw err;
    }
}

/** Finish every meeting whose extension has been quiet for a while. Never throws; returns how many were finished. */
export function finishIdleRecordings(opts: { idleMs?: number; nowMs?: number; abandonMs?: number } = {}): number {
    let finished = 0;
    try {
        const idleMs = opts.idleMs ?? idleFinishMinutes() * 60_000;
        for (const s of idleSessions(idleMs, opts.nowMs)) {
            const r = finishRecorderSession(s.tenant, s.product as Product, s.session);
            if (r.ok && !r.already) {
                finished += 1;
                // eslint-disable-next-line no-console
                console.log(`[recorder] finished an idle meeting recording (${s.tenant}/${s.product}) → ${r.recording_id}`);
            } else if (!r.ok) {
                // eslint-disable-next-line no-console
                console.warn(`[recorder] could not finish an idle recording (${s.tenant}): ${r.error}`);
                // Its first piece (the file header) never came, and after this long it will not: set it aside, or it is
                // retried every minute and counts toward the open-recordings limit until no new recording can start.
                if (r.error === "first_piece_missing" && s.quiet_ms >= (opts.abandonMs ?? abandonAfterMinutes() * 60_000)) {
                    abandonSession(s.tenant, s.product, s.session, r.error);
                    // eslint-disable-next-line no-console
                    console.warn(`[recorder] set aside a recording that can never be finished (${s.tenant}): ${r.error}`);
                }
            }
        }
        cleanFinished();
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn("[recorder] idle sweep failed:", err);
    }
    return finished;
}

let sweepTimer: NodeJS.Timeout | null = null;
/** Start the sweep (once). Every minute; the timer never keeps the process alive. */
export function startRecorderSweep(): void {
    if (sweepTimer) return;
    sweepTimer = setInterval(() => void finishIdleRecordings(), 60_000);
    sweepTimer.unref();
}

function langOf(raw: unknown): "ja" | "en" | undefined {
    return raw === "ja" || raw === "en" ? raw : undefined;
}

export function meetRecorderRouter(): Router {
    const router = Router();

    router.post("/recorder/pair", requireAuth, (req, res) => {
        const product = productOf(req, res);
        if (product === null) return;
        res.setHeader("Cache-Control", "no-store");
        if (product !== "corporate") {
            res.status(403).json({ error: "corporate_only", message: "the meeting recorder is a Corporate feature" });
            return;
        }
        const session = sessionOfRequest(req);
        if (!session) {
            res.status(403).json({ error: "session_required", message: "sign in with your account to pair the recorder" });
            return;
        }
        res.json({ token: mintRecorderToken(session), expires_in_days: 30, email: session.email });
    });

    router.get("/recorder/status", requireRecorder, (_req, res) => {
        res.setHeader("Cache-Control", "no-store");
        res.json({ ok: true, email: (res.locals as { recorderEmail?: string }).recorderEmail ?? "", max_piece_bytes: MAX_PIECE_BYTES });
    });

    router.get("/recorder/lookup", requireRecorder, (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const tenant = tenantOf(res);
        const product = "corporate" as const;
        const code = typeof req.query.code === "string" ? req.query.code.trim().toLowerCase() : "";
        if (!CODE_RE.test(code)) {
            res.status(400).json({ error: "bad_request", message: "a Meet code like abc-mnop-xyz is required" });
            return;
        }
        const now = Date.now();
        const events = meetCalendarCandidates(tenant, product, new Date(now - 12 * 3_600_000).toISOString(), new Date(now + 12 * 3_600_000).toISOString());
        const event = matchCalendarEvent(code, new Date(now).toISOString(), events);
        const day = new Date(now).toISOString().slice(0, 10);
        // Google transcribes it itself only for a Workspace account with the Meet permission; a personal address never gets one.
        let googleExpected = false;
        try {
            const account = openCredentialStore(tenant, product).getGoogleAccount();
            const domain = (account?.email ?? "").split("@")[1] ?? "";
            googleExpected = !!account && account.scopes.split(/\s+/).includes(MEET_SCOPE) && domain !== "" && !isPublicMailDomain(domain);
        } catch {
            /* unknown: treat as not expected */
        }
        res.json({
            meeting_id: event?.event_id ?? `gmeet-${code}-${day}`,
            title: event?.title ?? `Google Meet ${code}`,
            matched: event !== null,
            google_transcript_expected: googleExpected,
            code: meetingCodeOf(`https://meet.google.com/${code}`),
        });
    });

    router.post(
        "/recorder/chunk",
        requireRecorder,
        raw({ type: () => true, limit: MAX_PIECE_BYTES + 1024 }),
        (req, res) => {
            res.setHeader("Cache-Control", "no-store");
            const tenant = tenantOf(res);
            const session = typeof req.query.session === "string" ? req.query.session : "";
            const meeting = typeof req.query.meeting === "string" ? req.query.meeting : "";
            const code = typeof req.query.code === "string" ? req.query.code.toLowerCase() : "";
            const mime = typeof req.query.mime === "string" ? req.query.mime.slice(0, 80) : "audio/webm";
            const seq = Number(req.query.seq);
            if (!isValidSessionId(session) || !MEETING_ID_RE.test(meeting) || (code !== "" && !CODE_RE.test(code))) {
                res.status(400).json({ error: "bad_request", message: "session, meeting and code must be valid" });
                return;
            }
            try {
                const r = putPiece({
                    tenant,
                    product: "corporate",
                    session,
                    seq,
                    bytes: req.body as Buffer,
                    meta: {
                        meeting_id: meeting,
                        meet_code: code,
                        mime,
                        recorded_by: (res.locals as { recorderEmail?: string }).recorderEmail ?? principalOf(res),
                    },
                });
                res.status(202).json(r);
            } catch (err) {
                if (err instanceof RecorderError) {
                    res.status(err.status).json({ error: err.code, message: err.message });
                    return;
                }
                throw err;
            }
        },
    );

    router.get("/recorder/session", requireRecorder, (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const session = typeof req.query.session === "string" ? req.query.session : "";
        if (!isValidSessionId(session)) {
            res.status(400).json({ error: "bad_request", message: "a valid session id is required" });
            return;
        }
        const st = sessionState(tenantOf(res), "corporate", session);
        res.json({ pieces: st.pieces, contiguous_to: st.contiguous_to, finished: st.finished !== null });
    });

    router.post("/recorder/finish", requireRecorder, (req, res) => {
        res.setHeader("Cache-Control", "no-store");
        const session = typeof req.query.session === "string" ? req.query.session : "";
        if (!isValidSessionId(session)) {
            res.status(400).json({ error: "bad_request", message: "a valid session id is required" });
            return;
        }
        const r = finishRecorderSession(tenantOf(res), "corporate", session, { language: langOf(req.query.lang) });
        if (!r.ok) {
            res.status(r.status).json({ error: r.error, message: r.message });
            return;
        }
        res.status(202).json({ recording_id: r.recording_id, missing: r.missing, already: r.already });
    });

    return router;
}
