/**
 * syncLimits.ts — the three bounds the mail poller needs when many mailboxes stay connected for ever (pure, testable).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * - withDeadline: one mailbox that hangs (a request that never answers) must not hold one of the poller's slots for ever.
 * - createInFlightGuard: a mailbox whose previous tick is still running (it went past its deadline) is not started a second time.
 * - createLimiter: triage and reply drafts all call the SAME model. Every mailbox asking at once made them queue behind each other
 *   inside the model plane, with timeouts of 2-3 minutes each; at most N mailboxes use the model at a time, the rest wait their turn.
 */

export class DeadlineExceeded extends Error {
    label: string;
    ms: number;
    constructor(label: string, ms: number) {
        super(`${label} ran over ${Math.round(ms / 1000)} s`);
        this.name = "DeadlineExceeded";
        this.label = label;
        this.ms = ms;
    }
}

/** Resolves with `work`, or rejects with DeadlineExceeded after `ms`. The work itself cannot be cancelled; it just no longer holds the caller. */
export function withDeadline<T>(work: Promise<T>, ms: number, label: string): Promise<T> {
    if (!(ms > 0)) return work;
    return new Promise<T>((resolve, reject) => {
        const timer = setTimeout(() => reject(new DeadlineExceeded(label, ms)), ms);
        work.then(
            (v) => {
                clearTimeout(timer);
                resolve(v);
            },
            (e) => {
                clearTimeout(timer);
                reject(e);
            },
        );
    });
}

/** `begin(key)` is true when nothing for that key is running; call `end(key)` when the work has REALLY finished. */
export function createInFlightGuard() {
    const running = new Set<string>();
    return {
        begin(key: string): boolean {
            if (running.has(key)) return false;
            running.add(key);
            return true;
        },
        end(key: string): void {
            running.delete(key);
        },
        size: () => running.size,
    };
}

/** At most `n` calls of `run` at once; the others wait in order. */
export function createLimiter(n: number) {
    const limit = Math.max(1, Math.floor(n) || 1);
    let active = 0;
    const waiting: Array<() => void> = [];
    return async function run<T>(fn: () => Promise<T>): Promise<T> {
        if (active >= limit) await new Promise<void>((go) => waiting.push(go));
        active += 1;
        try {
            return await fn();
        } finally {
            active -= 1;
            waiting.shift()?.();
        }
    };
}
