/**
 * meetRecorder.ts — the audio a browser extension records during a Google Meet, kept safely while the meeting runs.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The extension sends the call's audio in small pieces (a few seconds each, numbered 0, 1, 2 ...). Every piece is written to
 * disk the moment it arrives, so a server restart or a dropped connection in the middle of a meeting loses nothing already
 * sent, and a piece sent twice (a retry) is harmless. When the extension says the meeting ended — or has been silent for a
 * while (the laptop closed, the tab crashed) — the pieces are joined in order and handed to the same transcription path as
 * any uploaded recording.
 *
 * Nothing here trusts its caller: tenant and product come from the verified token, ids are charset-bounded, piece numbers and
 * sizes are limited, and a session never writes outside its own folder.
 */

import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { coreDbPath } from "./dbPaths.ts";

const SAFE_SESSION = /^[A-Za-z0-9_-]{8,64}$/;
const SAFE_TENANT = /^[a-z0-9._:-]{1,128}$/i;
const SAFE_PRODUCT = /^(corporate|education|factory)$/;
export const MAX_PIECE_BYTES = 8 * 1024 * 1024;
export const MAX_PIECE_SEQ = 99_999;

/** Total audio kept for one meeting: SHINRAI_RECORDER_MAX_MB, default 1024. Read when used. */
export function maxSessionBytes(env: NodeJS.ProcessEnv = process.env): number {
    const mb = Math.floor(Number(env.SHINRAI_RECORDER_MAX_MB));
    return (Number.isFinite(mb) && mb > 0 ? mb : 1024) * 1024 * 1024;
}

/**
 * Unfinished recordings one tenant may hold at once: SHINRAI_RECORDER_MAX_OPEN, default 6. Read when used. Each may grow to
 * maxSessionBytes(), so without this a leaked 30-day recorder token could fill the disk by opening session after session.
 */
export function maxOpenSessions(env: NodeJS.ProcessEnv = process.env): number {
    const n = Math.floor(Number(env.SHINRAI_RECORDER_MAX_OPEN));
    return Number.isFinite(n) && n > 0 ? n : 6;
}

/** Minutes of silence after which an unfinished meeting is finished for the person: SHINRAI_RECORDER_IDLE_MIN, default 8. */
export function idleFinishMinutes(env: NodeJS.ProcessEnv = process.env): number {
    const n = Number(env.SHINRAI_RECORDER_IDLE_MIN);
    return Number.isFinite(n) && n >= 1 ? n : 8;
}

/**
 * Minutes of silence after which a meeting that can never be finished (its first piece, which carries the file header, never
 * came) is set aside: SHINRAI_RECORDER_ABANDON_MIN, default 60. Read when used. Until then a late resend can still save it.
 */
export function abandonAfterMinutes(env: NodeJS.ProcessEnv = process.env): number {
    const n = Number(env.SHINRAI_RECORDER_ABANDON_MIN);
    return Number.isFinite(n) && n >= 1 ? n : 60;
}

export function recorderRoot(): string {
    return join(dirname(coreDbPath()), "recorder");
}

export class RecorderError extends Error {
    readonly status: number;
    readonly code: string;
    constructor(status: number, code: string, message: string) {
        super(message);
        this.name = "RecorderError";
        this.status = status;
        this.code = code;
    }
}

export function isValidSessionId(id: string): boolean {
    return SAFE_SESSION.test(id);
}

function sessionDir(tenant: string, product: string, session: string): string {
    if (!SAFE_TENANT.test(tenant) || tenant.includes("..") || !SAFE_PRODUCT.test(product) || !SAFE_SESSION.test(session)) {
        throw new RecorderError(400, "bad_request", "unsafe tenant, product or session id");
    }
    return join(recorderRoot(), tenant, product, session);
}

const pieceName = (seq: number) => `${String(seq).padStart(6, "0")}.part`;

export interface SessionMeta {
    meeting_id: string;
    meet_code: string;
    mime: string;
    started_at: string;
    /** The person who is recording (their email), kept for the recording notice and the audit trail. */
    recorded_by: string;
}

export interface SessionState {
    meta: SessionMeta | null;
    /** The piece numbers held, ascending. */
    pieces: number[];
    bytes: number;
    /** The highest n such that pieces 0..n are all held (-1 when piece 0 is missing). */
    contiguous_to: number;
    last_write_ms: number;
    finished: { recording_id: string } | null;
    /** Set aside (abandonSession): it can never become a recording, so it is not retried, not counted and not added to. */
    abandoned: { reason: string; at: string } | null;
}

function readJson<T>(path: string): T | null {
    try {
        return JSON.parse(readFileSync(path, "utf8")) as T;
    } catch {
        return null;
    }
}

export function sessionState(tenant: string, product: string, session: string): SessionState {
    const dir = sessionDir(tenant, product, session);
    if (!existsSync(dir)) return { meta: null, pieces: [], bytes: 0, contiguous_to: -1, last_write_ms: 0, finished: null, abandoned: null };
    const pieces: number[] = [];
    let bytes = 0;
    let last = 0;
    for (const name of readdirSync(dir)) {
        const m = /^(\d{6})\.part$/.exec(name);
        if (!m) continue;
        pieces.push(Number(m[1]));
        const st = statSync(join(dir, name));
        bytes += st.size;
        last = Math.max(last, st.mtimeMs);
    }
    pieces.sort((a, b) => a - b);
    let contiguous = -1;
    for (const n of pieces) {
        if (n === contiguous + 1) contiguous = n;
        else if (n > contiguous + 1) break;
    }
    return {
        meta: readJson<SessionMeta>(join(dir, "meta.json")),
        pieces,
        bytes,
        contiguous_to: contiguous,
        last_write_ms: last,
        finished: readJson<{ recording_id: string }>(join(dir, "done.json")),
        abandoned: readJson<{ reason: string; at: string }>(join(dir, "abandoned.json")),
    };
}

/**
 * Keep one piece. Idempotent: the same piece again replaces itself. The first piece also records who is recording and which
 * meeting it is. Refuses a finished session, an unsafe number, an empty or oversized piece, or a session over its total.
 */
export function putPiece(opts: {
    tenant: string;
    product: string;
    session: string;
    seq: number;
    bytes: Buffer;
    meta: Omit<SessionMeta, "started_at">;
    now?: () => Date;
}): { pieces: number; contiguous_to: number } {
    const { tenant, product, session, seq, bytes } = opts;
    if (!Number.isInteger(seq) || seq < 0 || seq > MAX_PIECE_SEQ) throw new RecorderError(400, "bad_request", "piece number out of range");
    if (!Buffer.isBuffer(bytes) || bytes.length === 0) throw new RecorderError(400, "bad_request", "audio bytes required");
    if (bytes.length > MAX_PIECE_BYTES) throw new RecorderError(413, "piece_too_large", "piece too large");
    const dir = sessionDir(tenant, product, session);
    const before = sessionState(tenant, product, session);
    if (before.finished) throw new RecorderError(409, "session_finished", "this recording was already finished");
    if (before.abandoned) throw new RecorderError(409, "session_abandoned", "this recording could not be finished and was set aside");
    const existing = before.pieces.includes(seq) ? statSync(join(dir, pieceName(seq))).size : 0;
    if (before.bytes - existing + bytes.length > maxSessionBytes()) {
        throw new RecorderError(413, "session_too_large", "this recording reached its size limit");
    }
    if (before.pieces.length === 0 && openSessionCount(tenant, product) >= maxOpenSessions()) {
        throw new RecorderError(429, "too_many_open_recordings", "too many recordings are still in progress; finish one first");
    }
    mkdirSync(dir, { recursive: true });
    if (!before.meta) {
        const meta: SessionMeta = { ...opts.meta, started_at: (opts.now?.() ?? new Date()).toISOString() };
        writeFileSync(join(dir, "meta.json"), JSON.stringify(meta));
    }
    // Write beside, then rename: a crash mid-write never leaves half a piece under its real name.
    const tmp = join(dir, `${pieceName(seq)}.tmp`);
    writeFileSync(tmp, bytes);
    renameSync(tmp, join(dir, pieceName(seq)));
    const after = sessionState(tenant, product, session);
    return { pieces: after.pieces.length, contiguous_to: after.contiguous_to };
}

/** The audio of a session: its pieces joined in order. Piece 0 (it carries the file header) is required; gaps are reported. */
export function joinPieces(
    tenant: string,
    product: string,
    session: string,
): { bytes: Buffer; missing: number[]; meta: SessionMeta | null } {
    const dir = sessionDir(tenant, product, session);
    const state = sessionState(tenant, product, session);
    if (state.pieces.length === 0) throw new RecorderError(404, "not_found", "no audio was received for this recording");
    if (!state.pieces.includes(0)) throw new RecorderError(409, "first_piece_missing", "the first piece of audio is missing");
    const last = state.pieces[state.pieces.length - 1]!;
    const missing: number[] = [];
    const parts: Buffer[] = [];
    const have = new Set(state.pieces);
    for (let n = 0; n <= last; n++) {
        if (have.has(n)) parts.push(readFileSync(join(dir, pieceName(n))));
        else missing.push(n);
    }
    return { bytes: Buffer.concat(parts), missing, meta: state.meta };
}

/** Mark a session finished (its recording id), so a repeated "finish" returns the same answer and pieces can go. */
export function markFinished(tenant: string, product: string, session: string, recordingId: string): void {
    const dir = sessionDir(tenant, product, session);
    writeFileSync(join(dir, "done.json"), JSON.stringify({ recording_id: recordingId }));
    // The audio now lives in the recording's own blob: the pieces are no longer needed.
    for (const name of readdirSync(dir)) if (name.endsWith(".part") || name.endsWith(".tmp")) rmSync(join(dir, name), { force: true });
}

/**
 * Set a session aside that can never become a recording (the sweep calls this when its first piece is still missing after
 * a long quiet): it used to come back from idleSessions every minute and count toward the open-recordings limit for good,
 * so a few of them blocked every new recording. It is no longer retried, counted or added to, and cleanFinished removes
 * it, audio and all, a day later.
 */
export function abandonSession(tenant: string, product: string, session: string, reason: string, now: () => Date = () => new Date()): void {
    const dir = sessionDir(tenant, product, session);
    if (!existsSync(dir)) return;
    writeFileSync(join(dir, "abandoned.json"), JSON.stringify({ reason: reason.slice(0, 80), at: now().toISOString() }));
}

/** Sessions with audio that nobody finished and that have been quiet for `idleMs`: the meeting ended without a goodbye. */
export function idleSessions(
    idleMs: number,
    nowMs: number = Date.now(),
): { tenant: string; product: string; session: string; quiet_ms: number }[] {
    const root = recorderRoot();
    const out: { tenant: string; product: string; session: string; quiet_ms: number }[] = [];
    if (!existsSync(root)) return out;
    for (const tenant of readdirSync(root)) {
        for (const product of safeList(join(root, tenant))) {
            for (const session of safeList(join(root, tenant, product))) {
                if (!SAFE_SESSION.test(session) || !SAFE_TENANT.test(tenant) || !SAFE_PRODUCT.test(product)) continue;
                let st: SessionState;
                try {
                    st = sessionState(tenant, product, session);
                } catch {
                    continue; // a file where a session folder belongs: not a session, and not a reason to stop the sweep
                }
                if (!st.finished && !st.abandoned && st.pieces.length > 0 && nowMs - st.last_write_ms >= idleMs) {
                    out.push({ tenant, product, session, quiet_ms: nowMs - st.last_write_ms });
                }
            }
        }
    }
    return out;
}

/** Sessions of one tenant that hold audio and are not finished yet. */
function openSessionCount(tenant: string, product: string): number {
    let open = 0;
    for (const session of safeList(join(recorderRoot(), tenant, product))) {
        if (!SAFE_SESSION.test(session)) continue;
        try {
            const st = sessionState(tenant, product, session);
            if (!st.finished && !st.abandoned && st.pieces.length > 0) open += 1;
        } catch {
            /* not a session folder */
        }
    }
    return open;
}

/**
 * Remove finished-session markers older than a day, and empty folders, and sessions set aside (abandonSession) more than a
 * day ago. Never touches any other session still holding audio.
 */
export function cleanFinished(nowMs: number = Date.now()): number {
    const root = recorderRoot();
    let removed = 0;
    if (!existsSync(root)) return 0;
    for (const tenant of readdirSync(root)) {
        for (const product of safeList(join(root, tenant))) {
            for (const session of safeList(join(root, tenant, product))) {
                // Same rule as idleSessions: a stray file or oddly named folder is skipped. It used to throw out of
                // sessionState and stop the cleanup (and with it the rest of the minute's sweep) for good.
                if (!SAFE_SESSION.test(session) || !SAFE_TENANT.test(tenant) || !SAFE_PRODUCT.test(product)) continue;
                try {
                    const dir = join(root, tenant, product, session);
                    const st = sessionState(tenant, product, session);
                    const done = join(dir, "done.json");
                    if (st.finished && st.pieces.length === 0 && nowMs - statSync(done).mtimeMs > 86_400_000) {
                        rmSync(dir, { recursive: true, force: true });
                        removed += 1;
                    } else if (st.abandoned && !st.finished && nowMs - Date.parse(st.abandoned.at) > 86_400_000) {
                        rmSync(dir, { recursive: true, force: true });
                        removed += 1;
                    }
                } catch {
                    /* not a session folder (a file of that name), or it vanished meanwhile */
                }
            }
        }
    }
    return removed;
}

function safeList(dir: string): string[] {
    try {
        return readdirSync(dir).filter((n) => !n.includes(".."));
    } catch {
        return [];
    }
}

/** A file name for the recording, from what the extension recorded (the container the browser produced). */
export function recordingFilename(meetCode: string, mime: string, startedAtIso: string): string {
    const ext = /ogg/i.test(mime) ? ".ogg" : /mp4|aac/i.test(mime) ? ".m4a" : ".webm";
    const day = startedAtIso.slice(0, 10);
    const code = /^[a-z0-9-]{3,40}$/i.test(meetCode) ? meetCode : "meeting";
    return `meet-${code}-${day}${ext}`;
}
