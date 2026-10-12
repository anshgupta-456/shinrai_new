/**
 * asrTranscribe.ts — send a whole recording to the transcriber, waiting while it is busy.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The transcriber takes SHINRAI_ASR_MAX_CONCURRENCY recordings at once (1 on CPU), holds a newcomer for
 * SHINRAI_ASR_ADMIT_TIMEOUT_S (10 s), then refuses it: 503 "transcription capacity reached — retry
 * shortly". The background jobs — a recording uploaded to Files or to a meeting, and the same job run
 * again after a restart, when the transcriber can still be finishing what the dead process sent — have
 * nobody waiting on them, so they retry for up to BUSY_BUDGET_MS instead of failing a recording because
 * another was in progress. Live caption windows and dictation keep failing fast (asrClient.ts,
 * routes/transcribe.ts): someone is waiting on those.
 *
 * Every 503 is retried, not only the "capacity" one: matching the message would tie this to its wording,
 * and the other 503 (a model not staged) is a deployment fault that /health reports anyway — it just
 * fails at the end of the budget instead of at once.
 *
 * NOT global fetch. The transcriber answers only when the whole recording is transcribed — minutes on CPU — and
 * undici (fetch) abandons a request whose response headers have not arrived after 300 s (HeadersTimeoutError, "fetch
 * failed") whatever AbortSignal.timeout says. Every recording that took longer than five minutes, which is every real
 * meeting, failed that way (live, 2026-10-10). node:http has no such limit, so the request is sent with it and the
 * caller's own budget is the only deadline.
 */
import { postLongForm } from "./longPost.ts";

const BUSY_BUDGET_MS = 20 * 60_000;

function busyRetryMs(): number {
    const n = Number(process.env.SHINRAI_ASR_BUSY_RETRY_MS);
    return Number.isFinite(n) && n > 0 ? n : 5_000;
}

/** POST `makeForm()` to `url` (a fresh body each attempt); the last response is returned as is. */
export async function postTranscription(url: string, makeForm: () => FormData, timeoutMs: number): Promise<Response> {
    const deadline = Date.now() + BUSY_BUDGET_MS;
    let said = false;
    for (;;) {
        const r = await postLongForm(url, makeForm(), timeoutMs, "transcription");
        if (r.status !== 503 || Date.now() >= deadline) return r;
        await r.body?.cancel();
        if (!said) {
            // eslint-disable-next-line no-console
            console.log(`[asr] transcriber busy (503); retrying every ${busyRetryMs() / 1000}s for up to ${BUSY_BUDGET_MS / 60_000} min`);
            said = true;
        }
        await new Promise((resolve) => setTimeout(resolve, busyRetryMs()));
    }
}
