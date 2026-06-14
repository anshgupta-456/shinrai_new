/**
 * emitter.ts — the ONE SSE serializer (the only place a ShinraiEvent becomes a
 * wire frame; protocol.ts §1).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Wraps an Express Response as an SSE channel. For every event it:
 *   1. stamps a monotone `seq` (per emitter, for ordering/idempotency) + ISO `ts`,
 *   2. calls `assertShinraiEvent` — a malformed frame THROWS server-side and is
 *      NEVER written to the FE (fail-closed wire safety; e.g. the moat token +
 *      citation refs are guarded here), then
 *   3. writes `data: <json>\n\n`.
 *
 * The FE imports the union from `@core-events` and decodes by `type`; it never
 * re-parses an answer string. This is the only serializer.
 */
import type { Response } from "express";
import {
    assertShinraiEvent,
    type ShinraiEvent,
} from "../../../events/protocol.ts";

/** SSE response headers — no buffering, keep-alive, no caching (no-store so a
 *  proxy never replays one tenant's stream to another). */
const SSE_HEADERS: Record<string, string> = {
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-store, no-transform",
    Connection: "keep-alive",
    "X-Accel-Buffering": "no",
};

/**
 * SseEmitter — bind once to a Response, then `emit(ev)` per frame. Stamps seq+ts
 * and validates before writing. Idempotent `close()` ends the stream.
 */
export class SseEmitter {
    private readonly res: Response;
    private seq = 0;
    private closed = false;
    /** Observers notified of EVERY emitted frame (raw, pre-stamp) — used by the
     *  durable-run journal tee + the thinking accumulator instead of monkey-patching
     *  emit(). Taps fire even after the socket closes (journaling must survive a
     *  disconnect, DURABLE-RUN-PLAN §2); only the socket WRITE is gated on `closed`. */
    private readonly taps: Array<(ev: ShinraiEvent) => void> = [];

    constructor(res: Response) {
        this.res = res;
        // Open the stream. flushHeaders so the client sees the connection live
        // before the first frame.
        res.writeHead(200, SSE_HEADERS);
        // flushHeaders exists on Node's ServerResponse; guard for non-Node test doubles.
        (res as unknown as { flushHeaders?: () => void }).flushHeaders?.();
        // DURABLE-RUN-PLAN §2: when the SOCKET closes (the user navigated away /
        // reloaded), mark this emitter closed so subsequent emit()s no-op instead
        // of writing to a dead socket. Crucially this does NOT stop the run — the
        // BE keeps consuming + journaling the hermes stream; a reconnecting client
        // replays from run_events. Guarded for non-Node test doubles without .on.
        (res as unknown as { on?: (e: string, cb: () => void) => void }).on?.("close", () => {
            this.closed = true;
        });
    }

    /**
     * emit — stamp, validate, write. Throws `MalformedShinraiEvent` (from the
     * guard) BEFORE anything reaches the socket if the frame is invalid, so a bad
     * frame can never be serialized to the FE. After `close()` it is a no-op.
     */
    emit(ev: ShinraiEvent): void {
        // Notify taps FIRST with the RAW frame — journaling/accumulation must run for
        // EVERY frame, including after the socket closed (the run keeps journaling so a
        // reconnecting client can replay). A tap must never break the wire.
        for (const tap of this.taps) {
            try {
                tap(ev);
            } catch {
                /* a tap failure is isolated — never abort the emit */
            }
        }
        if (this.closed) return;
        // Stamp the envelope. We assign onto a copy so the caller's object is not
        // mutated (the producer may emit the same template twice).
        const stamped = { ...ev, seq: this.seq, ts: new Date().toISOString() };
        // Fail-closed validation: if this throws, NOTHING is written for this frame.
        assertShinraiEvent(stamped);
        this.res.write(`data: ${JSON.stringify(stamped)}\n\n`);
        this.seq += 1;
    }

    /** Register an observer for every emitted frame (raw, pre-stamp). See `taps`. */
    onEmit(cb: (ev: ShinraiEvent) => void): void {
        this.taps.push(cb);
    }

    /** Emit a comment heartbeat (keeps proxies from idling the connection). */
    ping(): void {
        if (this.closed) return;
        this.res.write(`: ping\n\n`);
    }

    /** End the SSE stream. Idempotent. */
    close(): void {
        if (this.closed) return;
        this.closed = true;
        this.res.end();
    }
}

/** Convenience: bind an emitter to a response. */
export function sse(res: Response): SseEmitter {
    return new SseEmitter(res);
}
