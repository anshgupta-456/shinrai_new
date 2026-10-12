import assert from "node:assert/strict";
import test from "node:test";

import { describeTransportError, isTransientStatus, retryableFailureMeta, retryDelayMs } from "../../src/lib/jobRetry.ts";

test("the wait doubles from 5 minutes and stops at 6 hours", () => {
    assert.equal(retryDelayMs(0), 5 * 60_000);
    assert.equal(retryDelayMs(1), 10 * 60_000);
    assert.equal(retryDelayMs(3), 40 * 60_000);
    assert.equal(retryDelayMs(6), 320 * 60_000);
    assert.equal(retryDelayMs(7), 6 * 3600_000, "5 min x 2^7 would be 10h40: capped");
    assert.equal(retryDelayMs(11), 6 * 3600_000);
});

test("a service that is busy or down is transient; a file the service refused is final", () => {
    for (const s of [408, 425, 429, 500, 502, 503, 504]) assert.equal(isTransientStatus(s), true, String(s));
    for (const s of [400, 401, 403, 404, 413, 415, 422]) assert.equal(isTransientStatus(s), false, String(s));
});

test("a retryable failure carries everything the sweep reads", () => {
    const now = Date.parse("2026-10-10T10:00:00.000Z");
    assert.deepEqual(retryableFailureMeta("asr 503", undefined, now), {
        status: "failed",
        reason: "asr 503; retrying automatically",
        retryable: true,
        failed_at: "2026-10-10T10:00:00.000Z",
        retry_at: "2026-10-10T10:05:00.000Z",
    });
    const third = retryableFailureMeta("asr 503", 2, now);
    assert.equal(third.retry_at, "2026-10-10T10:20:00.000Z", "the third try waits longer");
    assert.equal(third.retry_count, 2);
});

test("an error is described briefly, with its cause when the message alone says nothing", () => {
    const e = new Error("fetch failed", { cause: { code: "ECONNREFUSED" } });
    assert.equal(describeTransportError(e), "fetch failed (ECONNREFUSED)");
    assert.equal(describeTransportError(new Error("connect ECONNREFUSED 127.0.0.1:8211")), "connect ECONNREFUSED 127.0.0.1:8211");
    assert.equal(describeTransportError("weird"), "the service could not be reached");
    assert.ok(describeTransportError(new Error("x".repeat(500))).length <= 140);
});
