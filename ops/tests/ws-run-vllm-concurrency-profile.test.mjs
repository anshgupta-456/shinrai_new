import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const script = await readFile(new URL("../ws-run-vllm-concurrency-profile.sh", import.meta.url), "utf8");

test("vLLM runner pins the image, model attestation, and 20-sequence profile", () => {
  assert.match(script, /EXPECTED_DIGEST="\$\{IMAGE##\*@\}"/);
  assert.match(script, /IMAGE_ID" == "\$EXPECTED_DIGEST/);
  assert.match(script, /\.state == "verified" and \.model_id == \$model_id and \.revision == \$revision/);
  assert.match(script, /--max-num-seqs 20/);
  assert.match(script, /--kv-cache-dtype fp8/);
  assert.match(script, /--enable-chunked-prefill/);
});

test("vLLM qualification is explicitly not an exact production-model comparison", () => {
  assert.match(script, /native-12b-qualification-not-production-26b-gguf/);
  assert.match(script, /HF_HUB_OFFLINE=1/);
  assert.match(script, /TRANSFORMERS_OFFLINE=1/);
});

test("vLLM runner restores canonical production and never globally prunes", () => {
  assert.match(script, /trap restore_product EXIT INT TERM HUP/);
  assert.match(script, /SHINRAI_WS_ROOT="\$LIVE_ROOT" "\$RESTORE" product/);
  assert.doesNotMatch(script, /docker (system|builder|image|container) prune/);
});
