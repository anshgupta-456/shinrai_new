/**
 * jobRetry.ts — when a failed background job is worth running again, and when to run it.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A job that failed because a SERVICE was unavailable (the transcriber down or busy, a timeout, a dropped connection)
 * says nothing about the file: it is marked `retryable` with a `retry_at`, and the retry sweep (interruptedJobs.ts)
 * runs it again from the stored original. A file the service READ and refused (a 4xx) is final. Documents have done
 * this since 2026-10-06; recordings failed for good on the same kind of error until 2026-10-10 — a 20-minute meeting
 * that met one dropped connection was lost.
 */

/** Times a document that met an unavailable service is retried (the waits double up to 6 h: ~2 days). */
export const MAX_DOCUMENT_RETRIES = 12;

/** Wait before the n-th retry (n = retries so far): 5 min, doubling, capped at 6 h. After 12 tries that is ~2 days. */
export function retryDelayMs(retriesSoFar: number): number {
    return Math.min(5 * 60_000 * 2 ** retriesSoFar, 6 * 3600_000);
}

/** HTTP statuses that mean "try again later" rather than "this file is bad": timeouts, rate limits, 5xx. */
export function isTransientStatus(status: number): boolean {
    return status === 408 || status === 425 || status === 429 || status >= 500;
}

/** The meta fields of a job that failed on an unavailable service and will be run again by the sweep. */
export function retryableFailureMeta(
    reason: string,
    retryCount: number | undefined,
    now: number = Date.now(),
): Record<string, unknown> {
    return {
        status: "failed",
        reason: `${reason.slice(0, 160)}; retrying automatically`,
        retryable: true,
        failed_at: new Date(now).toISOString(),
        retry_at: new Date(now + retryDelayMs(retryCount ?? 0)).toISOString(),
        ...(retryCount ? { retry_count: retryCount } : {}),
    };
}

/** What a transport failure says, in a few words (no stack, no secrets). */
export function describeTransportError(err: unknown): string {
    if (!(err instanceof Error)) return "the service could not be reached";
    const cause = (err as { cause?: { code?: string; message?: string } }).cause;
    const detail = cause?.code ?? cause?.message;
    const msg = detail && !err.message.includes(detail) ? `${err.message} (${detail})` : err.message;
    return msg.slice(0, 140) || "the service could not be reached";
}
