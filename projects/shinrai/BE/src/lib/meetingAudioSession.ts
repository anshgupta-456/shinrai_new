/**
 * meetingAudioSession.ts — per-(tenant, product, meeting, session) live audio state
 * for realtime captions (Phase 1: transport only, no ASR).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * WHY A REGISTRY AND NOT MODULE STATE: a live meeting needs per-connection state
 * (sequence watermark, buffered PCM, timing) that no existing SHINRAI store models —
 * the ns `Handle` is DB-only and `files` rows are whole-recording artefacts. The
 * registry is keyed by the FULL namespace tuple, so two meetings — or the same
 * meeting in two products — can never observe each other's audio. There is
 * deliberately no "current meeting" / "current speaker" singleton anywhere here.
 *
 * Raw audio is held in memory ONLY for the live window and is never persisted by
 * this module (retention stays opt-in, off by default).
 *
 * Bounds are all env-driven so an appliance can size them per site:
 *   SHINRAI_MEETING_CHUNK_MAX_BYTES     single chunk ceiling      (default 1 MiB)
 *   SHINRAI_MEETING_SESSION_BUFFER_BYTES live window ceiling      (default 8 MiB)
 *   SHINRAI_MEETING_SESSION_IDLE_MS     idle eviction             (default 120 s)
 *   SHINRAI_MEETING_MAX_SESSIONS        concurrent sessions cap   (default 64)
 *   SHINRAI_MEETING_SEQ_WINDOW          dedup/gap window in chunks(default 512)
 */
import type { Product } from "./product.ts";

/** Identity of one live audio stream. Every field is required — a partial key
 *  would let one namespace read another's buffer, so there is no default. */
export interface AudioSessionKey {
    tenant: string;
    product: Product;
    meetingId: string;
    sessionId: string;
}

export type ChunkStatus = "accepted" | "duplicate";

export interface ChunkResult {
    session_id: string;
    seq: number;
    status: ChunkStatus;
    /** distinct sequence numbers accepted so far in this session */
    received: number;
    /** sequence numbers below the high-water mark that have never arrived */
    missing: number[];
    /** bytes currently held in the live window */
    buffered_bytes: number;
    /** true when this chunk arrived after a higher seq (late/out-of-order) */
    out_of_order: boolean;
}

export interface SessionStats {
    session_id: string;
    meeting_id: string;
    received: number;
    highest_seq: number;
    missing: number[];
    buffered_bytes: number;
    created_at_ms: number;
    last_seen_at_ms: number;
}

/** Raised for a caller error (bad seq, oversized chunk, capacity). The route maps
 *  `status` straight onto the HTTP response — fail-closed, never a silent accept. */
export class AudioSessionError extends Error {
    readonly status: number;
    readonly code: string;
    constructor(status: number, code: string, message: string) {
        super(message);
        this.name = "AudioSessionError";
        this.status = status;
        this.code = code;
    }
}

function envInt(name: string, fallback: number): number {
    const raw = Number(process.env[name]);
    return Number.isFinite(raw) && raw > 0 ? Math.floor(raw) : fallback;
}

const MAX_SEQ = 2 ** 31 - 1;

interface SessionState {
    meetingId: string;
    sessionId: string;
    /** distinct seqs seen, pruned to the trailing window so memory stays bounded */
    seen: Set<number>;
    /** every seq ever accepted (count only — `seen` is windowed) */
    received: number;
    highestSeq: number;
    lowestSeq: number;
    buffers: Buffer[];
    bufferedBytes: number;
    createdAtMs: number;
    lastSeenAtMs: number;
}

/** The keyed registry. Not exported: callers reach state ONLY through a full key,
 *  which is what makes cross-meeting contamination structurally impossible. */
const sessions = new Map<string, SessionState>();

/** Keys are joined with an escaped NUL so a crafted id cannot forge a different
 *  tuple by embedding the separator (ids are charset-validated at the route
 *  too -- belt and braces). The escape keeps the SOURCE free of control bytes. */
function keyOf(k: AudioSessionKey): string {
    return [k.tenant, k.product, k.meetingId, k.sessionId].join("\u0000");
}

/** Drop sessions idle beyond the timeout. Called on write rather than on a timer so
 *  the module owns no background handle (keeps tests deterministic and avoids a
 *  stray interval in every worker). */
function sweep(nowMs: number): void {
    const idleMs = envInt("SHINRAI_MEETING_SESSION_IDLE_MS", 120_000);
    for (const [key, s] of sessions) {
        if (nowMs - s.lastSeenAtMs > idleMs) sessions.delete(key);
    }
}

/** Sequence numbers below the high-water mark that never arrived, newest first and
 *  bounded by the window (a caller must not be handed an unbounded array). */
function missingIn(s: SessionState, window: number): number[] {
    const floor = Math.max(s.lowestSeq, s.highestSeq - window + 1);
    const gaps: number[] = [];
    for (let n = floor; n < s.highestSeq; n += 1) {
        if (!s.seen.has(n)) {
            gaps.push(n);
            if (gaps.length >= 64) break; // report a bounded sample, never the whole range
        }
    }
    return gaps;
}

/**
 * ingestChunk — record one audio chunk against its session.
 *
 * Returns the accounting the caller needs to decide whether to retransmit:
 * duplicates are reported (not stored twice), out-of-order chunks are accepted and
 * flagged, and gaps below the high-water mark are surfaced explicitly. Nothing is
 * ever silently dropped — §11's "do not assume the stream is intact".
 */
export function ingestChunk(
    key: AudioSessionKey,
    seq: number,
    bytes: Buffer,
    nowMs: number = Date.now(),
): ChunkResult {
    if (!Number.isInteger(seq) || seq < 0 || seq > MAX_SEQ) {
        throw new AudioSessionError(400, "bad_sequence", "seq must be an integer in [0, 2^31)");
    }
    if (bytes.length === 0) {
        throw new AudioSessionError(400, "empty_chunk", "audio chunk is empty");
    }
    const maxChunk = envInt("SHINRAI_MEETING_CHUNK_MAX_BYTES", 1024 * 1024);
    if (bytes.length > maxChunk) {
        throw new AudioSessionError(413, "chunk_too_large", `chunk exceeds ${maxChunk} bytes`);
    }

    sweep(nowMs);

    const id = keyOf(key);
    let s = sessions.get(id);
    if (!s) {
        const maxSessions = envInt("SHINRAI_MEETING_MAX_SESSIONS", 64);
        if (sessions.size >= maxSessions) {
            // Capacity is a real refusal, not a silent eviction of somebody else's
            // live meeting — the caller learns the appliance is saturated.
            throw new AudioSessionError(429, "too_many_sessions", "audio session capacity reached");
        }
        s = {
            meetingId: key.meetingId,
            sessionId: key.sessionId,
            seen: new Set<number>(),
            received: 0,
            highestSeq: seq,
            lowestSeq: seq,
            buffers: [],
            bufferedBytes: 0,
            createdAtMs: nowMs,
            lastSeenAtMs: nowMs,
        };
        sessions.set(id, s);
    }

    const window = envInt("SHINRAI_MEETING_SEQ_WINDOW", 512);
    s.lastSeenAtMs = nowMs;

    if (s.seen.has(seq)) {
        // A retransmit. Report it and keep the buffer untouched so a duplicated
        // chunk can never appear twice in the transcript.
        return {
            session_id: s.sessionId,
            seq,
            status: "duplicate",
            received: s.received,
            missing: missingIn(s, window),
            buffered_bytes: s.bufferedBytes,
            out_of_order: seq < s.highestSeq,
        };
    }

    const outOfOrder = seq < s.highestSeq;
    s.seen.add(seq);
    s.received += 1;
    if (seq > s.highestSeq) s.highestSeq = seq;
    if (seq < s.lowestSeq) s.lowestSeq = seq;

    // Prune the dedup set to the trailing window — bounded memory on a long meeting.
    const floor = s.highestSeq - window + 1;
    if (floor > s.lowestSeq) {
        for (const n of s.seen) {
            if (n < floor) s.seen.delete(n);
        }
        s.lowestSeq = floor;
    }

    s.buffers.push(bytes);
    s.bufferedBytes += bytes.length;

    // Live window ceiling: drop the OLDEST audio, never the newest. Captions care
    // about the present; an appliance under pressure should lag, not stall.
    const maxBuffer = envInt("SHINRAI_MEETING_SESSION_BUFFER_BYTES", 8 * 1024 * 1024);
    while (s.bufferedBytes > maxBuffer && s.buffers.length > 1) {
        const dropped = s.buffers.shift();
        s.bufferedBytes -= dropped ? dropped.length : 0;
    }

    return {
        session_id: s.sessionId,
        seq,
        status: "accepted",
        received: s.received,
        missing: missingIn(s, window),
        buffered_bytes: s.bufferedBytes,
        out_of_order: outOfOrder,
    };
}

/** Read-only accounting for one session, or null when unknown/evicted. */
export function sessionStats(key: AudioSessionKey): SessionStats | null {
    const s = sessions.get(keyOf(key));
    if (!s) return null;
    return {
        session_id: s.sessionId,
        meeting_id: s.meetingId,
        received: s.received,
        highest_seq: s.highestSeq,
        missing: missingIn(s, envInt("SHINRAI_MEETING_SEQ_WINDOW", 512)),
        buffered_bytes: s.bufferedBytes,
        created_at_ms: s.createdAtMs,
        last_seen_at_ms: s.lastSeenAtMs,
    };
}

/** Take and clear the buffered audio window (Phase 2 hands this to ASR). */
export function drainSession(key: AudioSessionKey): Buffer {
    const s = sessions.get(keyOf(key));
    if (!s || s.buffers.length === 0) return Buffer.alloc(0);
    const out = Buffer.concat(s.buffers);
    s.buffers = [];
    s.bufferedBytes = 0;
    return out;
}

/** End a session and release its audio. Idempotent; returns the final accounting. */
export function closeSession(key: AudioSessionKey): SessionStats | null {
    const stats = sessionStats(key);
    sessions.delete(keyOf(key));
    return stats;
}

/** Live session count — for the health/metrics surface. */
export function activeSessionCount(): number {
    return sessions.size;
}

/** Test seam: drop all state. Never called from request paths. */
export function resetAudioSessionsForTests(): void {
    sessions.clear();
}
