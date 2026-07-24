import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const script = await readFile(
  new URL("../ws-run-tensorrt-llm-concurrency-profile.sh", import.meta.url),
  "utf8",
);

test("TensorRT-LLM runner pins the prerelease image and native model attestation", () => {
  assert.match(script, /tensorrt-llm\/release@sha256:82f376129e24d13/);
  assert.match(script, /IMAGE_ID" == "\$EXPECTED_DIGEST/);
  assert.match(script, /\.state == "verified" and \.model_id == \$model_id and \.revision == \$revision/);
});

test("TensorRT-LLM runner configures 20-request in-flight batching", () => {
  assert.match(script, /--max_batch_size 20/);
  assert.match(script, /--max_num_tokens 4096/);
  assert.match(script, /--kv_cache_dtype fp8/);
  assert.match(script, /--enable_chunked_prefill/);
  assert.match(script, /--backend pytorch/);
});

test("TensorRT-LLM runner restores production and never globally prunes", () => {
  assert.match(script, /trap restore_product EXIT INT TERM HUP/);
  assert.match(script, /SHINRAI_WS_ROOT="\$LIVE_ROOT" "\$RESTORE" product/);
  assert.doesNotMatch(script, /docker (system|builder|image|container) prune/);
});
