/**
 * agentParallelism.ts — in-flight job width + FIFO wait when the GPU is full.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Spark genius is `-np 1`: llama.cpp generates one sequence at a time.
 * App-level parallelism still pays for overlapping file_read / HTTP / OCR /
 * mailbox fetch. Extra work WAITS in a FIFO slot — it is never 503-rejected
 * at this layer. Generation stays serial on the GPU.
 *
 * Two independent queues:
 *   genius run slot  — one Hermes `/v1/runs` at a time per cap (held until SSE ends)
 *   Spark POST slot  — Core→Spark generate/embed/rerank/ocr (health stays fail-fast)
 *
 * `llmComplete` retries 503/429 but MUST NOT take the genius-run slot: consistency
 * checks run *inside* an already-admitted turn and would deadlock.
 */
const DEFAULT = 8;
const MAX = 32;

/** In-flight agent/tool/ingest workers. Override with SHINRAI_AGENT_PARALLEL. */
export function agentParallelism(env: NodeJS.ProcessEnv = process.env): number {
    const raw = Number(env.SHINRAI_AGENT_PARALLEL ?? DEFAULT);
    if (!Number.isFinite(raw) || raw < 1) return DEFAULT;
    return Math.min(MAX, Math.floor(raw));
}

/** Run `fn` over `items` with at most `limit` promises in flight. */
export async function runBounded<T>(
    items: readonly T[],
    limit: number,
    fn: (item: T, index: number) => Promise<void>,
): Promise<void> {
    if (items.length === 0) return;
    const width = Math.max(1, Math.min(Math.floor(limit) || 1, items.length));
    let next = 0;
    const workers = Array.from({ length: width }, async () => {
        for (;;) {
            const i = next;
            next += 1;
            if (i >= items.length) return;
            await fn(items[i] as T, i);
        }
    });
    await Promise.all(workers);
}

export type WorkQueue = {
    run<T>(fn: () => Promise<T>): Promise<T>;
};

/** FIFO semaphore. Callers wait; nobody is rejected for capacity. */
export function createWorkQueue(limitFn: () => number): WorkQueue {
    let inflight = 0;
    const waiters: Array<() => void> = [];

    async function acquire(): Promise<void> {
        for (;;) {
            const limit = Math.max(1, limitFn());
            if (inflight < limit) {
                inflight += 1;
                return;
            }
            await new Promise<void>((resolve) => {
                waiters.push(resolve);
            });
        }
    }

    function release(): void {
        inflight = Math.max(0, inflight - 1);
        const next = waiters.shift();
        if (next) next();
    }

    return {
        async run<T>(fn: () => Promise<T>): Promise<T> {
            await acquire();
            try {
                return await fn();
            } finally {
                release();
            }
        },
    };
}

const geniusRuns = createWorkQueue(() => agentParallelism());
const sparkPosts = createWorkQueue(() => agentParallelism());

/** Hold until a Hermes `/v1/runs` slot is free, then run `fn` (release when the stream ends). */
export function withGeniusRunSlot<T>(fn: () => Promise<T>): Promise<T> {
    return geniusRuns.run(fn);
}

/** Hold until a Core→Spark POST slot is free. Health GETs must not use this. */
export function withSparkPostSlot<T>(fn: () => Promise<T>): Promise<T> {
    return sparkPosts.run(fn);
}

/** Spark/Hermes capacity: wait and retry instead of failing the user. */
export function isRetryableGpuBusy(status: number, bodyText = ""): boolean {
    if (status === 429) return true;
    if (status !== 503) return false;
    const m = bodyText.toLowerCase();
    return (
        m.includes("inflight") ||
        m.includes("too many") ||
        m.includes("busy") ||
        m.includes("capacity") ||
        m.includes("limit_exceeded") ||
        m.includes("queue") ||
        m.includes("rate_limit") ||
        m.includes("concurrent") ||
        m.includes("unavailable")
    );
}

export async function peekResponseText(res: Response): Promise<string> {
    if (typeof res.clone === "function") {
        return res.clone().text().catch(() => "");
    }
    return "";
}

export function parseRetryAfterMs(bodyText: string): number | null {
    try {
        const j = JSON.parse(bodyText) as { retry_after_ms?: unknown };
        return typeof j.retry_after_ms === "number" && j.retry_after_ms > 0 ? j.retry_after_ms : null;
    } catch {
        return null;
    }
}

export function gpuBusyBackoffMs(attempt: number, retryAfterMs?: number | null): number {
    if (retryAfterMs && retryAfterMs > 0) return Math.min(10_000, retryAfterMs);
    return Math.min(8_000, 250 * 2 ** Math.max(0, attempt));
}

export async function sleepMs(ms: number, signal?: AbortSignal): Promise<void> {
    if (ms <= 0) return;
    await new Promise<void>((resolve, reject) => {
        if (signal?.aborted) {
            const err = new Error("aborted");
            err.name = "AbortError";
            reject(err);
            return;
        }
        const t = setTimeout(() => {
            signal?.removeEventListener("abort", onAbort);
            resolve();
        }, ms);
        const onAbort = () => {
            clearTimeout(t);
            const err = new Error("aborted");
            err.name = "AbortError";
            reject(err);
        };
        signal?.addEventListener("abort", onAbort, { once: true });
    });
}
