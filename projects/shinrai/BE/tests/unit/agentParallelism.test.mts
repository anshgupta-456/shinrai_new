/**
 * agentParallelism.test.mts — one GPU slot, bounded in-flight work.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
    agentParallelism,
    createWorkQueue,
    gpuBusyBackoffMs,
    isRetryableGpuBusy,
    parseRetryAfterMs,
    runBounded,
} from "../../src/lib/agentParallelism.ts";
import { autoGradeConcurrency } from "../../src/lib/educationRoutines.ts";

test("agentParallelism defaults to 8 and clamps 1–32", () => {
    assert.equal(agentParallelism({}), 8);
    assert.equal(agentParallelism({ SHINRAI_AGENT_PARALLEL: "1" }), 1);
    assert.equal(agentParallelism({ SHINRAI_AGENT_PARALLEL: "32" }), 32);
    assert.equal(agentParallelism({ SHINRAI_AGENT_PARALLEL: "99" }), 32);
    assert.equal(agentParallelism({ SHINRAI_AGENT_PARALLEL: "0" }), 8);
    assert.equal(agentParallelism({ SHINRAI_AGENT_PARALLEL: "nope" }), 8);
});

test("auto-grade uses the same cap (Education is not a special serial lane)", () => {
    assert.equal(autoGradeConcurrency({ SHINRAI_AGENT_PARALLEL: "6" }), 6);
    assert.equal(autoGradeConcurrency({}), 8);
});

test("runBounded keeps at most N in flight", async () => {
    let inflight = 0;
    let peak = 0;
    const items = [1, 2, 3, 4, 5, 6];
    await runBounded(items, 2, async () => {
        inflight += 1;
        peak = Math.max(peak, inflight);
        await new Promise((r) => setTimeout(r, 25));
        inflight -= 1;
    });
    assert.equal(peak, 2);
    assert.equal(inflight, 0);
});

test("runBounded with limit 1 is serial", async () => {
    const seen: number[] = [];
    await runBounded([1, 2, 3], 1, async (n) => {
        seen.push(n);
    });
    assert.deepEqual(seen, [1, 2, 3]);
});

test("createWorkQueue waits instead of rejecting when full", async () => {
    const q = createWorkQueue(() => 2);
    let inflight = 0;
    let peak = 0;
    const started: number[] = [];
    await Promise.all(
        [1, 2, 3, 4, 5].map((n) =>
            q.run(async () => {
                started.push(n);
                inflight += 1;
                peak = Math.max(peak, inflight);
                await new Promise((r) => setTimeout(r, 30));
                inflight -= 1;
            }),
        ),
    );
    assert.equal(peak, 2);
    assert.equal(inflight, 0);
    assert.equal(started.length, 5);
});

test("isRetryableGpuBusy covers Spark inflight 503 and Hermes 429", () => {
    assert.equal(isRetryableGpuBusy(429, "Too many concurrent runs"), true);
    assert.equal(
        isRetryableGpuBusy(503, JSON.stringify({ code: "spark.request.limit_exceeded", message: "Too many inflight requests" })),
        true,
    );
    assert.equal(isRetryableGpuBusy(503, ""), false);
    assert.equal(isRetryableGpuBusy(400, "bad request"), false);
    assert.equal(isRetryableGpuBusy(502, "upstream"), false);
});

test("parseRetryAfterMs and backoff honour Spark retry_after_ms", () => {
    assert.equal(parseRetryAfterMs('{"retry_after_ms":1500}'), 1500);
    assert.equal(parseRetryAfterMs("not-json"), null);
    assert.equal(gpuBusyBackoffMs(0, 1500), 1500);
    assert.equal(gpuBusyBackoffMs(0, null), 250);
    assert.equal(gpuBusyBackoffMs(5, null), 8000);
});
