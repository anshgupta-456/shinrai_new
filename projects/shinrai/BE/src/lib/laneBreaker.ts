/**
 * laneBreaker.ts — stop hammering an optional service that is down.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * An optional lane (the extra document OCR on :9010) was tried on EVERY document, failed after a connection attempt and
 * wrote a stack trace to the log each time, while the normal reader did the work anyway. A breaker opens after a failure:
 * for `coolDownMs` the lane is skipped without a connection attempt, then ONE call is let through to see whether the
 * service is back. It logs a single line when it opens and another when it closes, not one per document.
 */

export interface LaneBreaker {
    /** True when a call may be made now (closed, or the cool-down is over and this call is the probe). */
    allow(): boolean;
    /** The call failed: open (or stay open) for another cool-down. Returns true when this call opened it (log it once). */
    failed(): boolean;
    /** The call worked: close. Returns true when it had been open (log the recovery once). */
    ok(): boolean;
    isOpen(): boolean;
}

export function createLaneBreaker(opts: { coolDownMs?: number; now?: () => number } = {}): LaneBreaker {
    const coolDownMs = opts.coolDownMs ?? 5 * 60_000;
    const now = opts.now ?? Date.now;
    let openUntil = 0;
    let open = false;
    return {
        allow() {
            if (!open) return true;
            if (now() >= openUntil) {
                // the probe: let one call through; it either closes the breaker (ok) or re-arms the cool-down (failed)
                openUntil = now() + coolDownMs;
                return true;
            }
            return false;
        },
        failed() {
            const opened = !open;
            open = true;
            openUntil = now() + coolDownMs;
            return opened;
        },
        ok() {
            const wasOpen = open;
            open = false;
            openUntil = 0;
            return wasOpen;
        },
        isOpen: () => open,
    };
}
