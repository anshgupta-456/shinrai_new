import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const scriptUrl = new URL("../ws-run-llamacpp-concurrency-profile.sh", import.meta.url);
const script = await readFile(scriptUrl, "utf8");

test("runner admits only the two reviewed 20-slot profiles", () => {
  assert.match(script, /np20-32k\) CONTEXT_SIZE=32768/);
  assert.match(script, /np20-64k\) CONTEXT_SIZE=65536/);
  assert.match(script, /-np 20 --cont-batching --kv-unified/);
  assert.match(script, /all\(\.\[\]; \.n_ctx == \$context\)/);
});

test("runner uses exact registry artifacts and immutable image identity", () => {
  assert.match(script, /EXPECTED_IMAGE_ID=.*serving_runtime\.image_id/);
  assert.match(script, /ACTUAL_IMAGE_ID=.*docker image inspect/);
  assert.match(script, /ACTUAL_IMAGE_ID" == "\$EXPECTED_IMAGE_ID/);
  assert.match(script, /production\.chat_template\.path/);
});

test("runner restores the canonical production controller on every exit", () => {
  assert.match(script, /trap restore_product EXIT INT TERM HUP/);
  assert.match(script, /SHINRAI_WS_ROOT="\$LIVE_ROOT" "\$RESTORE" product/);
  assert.match(script, /CRITICAL: canonical product restoration failed/);
});

test("runner has no global Docker cleanup or unbounded model target", () => {
  assert.doesNotMatch(script, /docker (system|builder|image|container) prune/);
  assert.doesNotMatch(script, /docker rm -f \$\{/);
  assert.match(script, /BENCHMARK_CONTAINER="shinrai-inference-benchmark-llamacpp"/);
});
