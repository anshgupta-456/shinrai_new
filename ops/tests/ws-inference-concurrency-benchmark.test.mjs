import assert from "node:assert/strict";
import { ReadableStream } from "node:stream/web";
import test from "node:test";
import {
  parseSseStream,
  percentile,
  summarizeResults,
} from "../ws-inference-concurrency-benchmark.mjs";

test("nearest-rank percentile is deterministic", () => {
  assert.equal(percentile([5, 1, 4, 2, 3], 50), 3);
  assert.equal(percentile([5, 1, 4, 2, 3], 95), 5);
});

test("SSE parsing measures token events without retaining response content", async () => {
  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(
        encoder.encode(
          'data: {"choices":[{"delta":{"content":"secret-one"},"finish_reason":null}]}\n\n' +
            'data: {"choices":[{"delta":{"content":"secret-two"},"finish_reason":"stop"}]}\n\n' +
            'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":2}}\n\n' +
            "data: [DONE]\n\n",
        ),
      );
      controller.close();
    },
  });
  const result = await parseSseStream(stream, performance.now() - 10);
  assert.equal(result.output_tokens, 2);
  assert.equal(result.prompt_tokens, 10);
  assert.equal(result.token_events, 2);
  assert.equal(result.finish_reason, "stop");
  assert.equal(JSON.stringify(result).includes("secret"), false);
});

test("summary reports p95, throughput, failures, and peak VRAM", () => {
  const summary = summarizeResults(
    [
      { ok: true, ttft_ms: 10, e2e_ms: 100, mean_itl_ms: 5, output_tokens: 10 },
      { ok: true, ttft_ms: 20, e2e_ms: 200, mean_itl_ms: 10, output_tokens: 20 },
      { ok: false, error_class: "request_timeout", e2e_ms: 300 },
    ],
    1_000,
    [
      { used_mib: 1_000, utilization_percent: 5 },
      { used_mib: 2_000, utilization_percent: 99 },
    ],
  );
  assert.deepEqual(summary.requests, {
    attempted: 3,
    succeeded: 2,
    failed: 1,
    success_rate: 0.67,
    error_classes: { request_timeout: 1 },
  });
  assert.equal(summary.latency_ms.ttft.p95, 20);
  assert.equal(summary.throughput.completion_tokens_per_second, 30);
  assert.equal(summary.gpu.peak_used_mib, 2_000);
});
