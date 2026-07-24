import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const root = new URL("../../", import.meta.url);
const [source, fetcher, controller] = await Promise.all([
  readFile(new URL("deploy/exclusive-gpu-models/gemma-26b-gguf-compatible-source.json", root), "utf8").then(JSON.parse),
  readFile(new URL("ops/ws-fetch-gemma-26b-gguf.sh", root), "utf8"),
  readFile(new URL("ops/ws-exclusive-model-switch.sh", root), "utf8")
]);

test("qualified 26B source pins exact model, projector, template, and local image identities", () => {
  assert.equal(source.model_id, "google/gemma-4-26B-A4B-it-qat-q4_0-gguf");
  assert.equal(source.revision, "21bfe2a8c89118c9a1a2aa242934fc4d1c0fff15");
  assert.equal(source.weights_size, 14439361440);
  assert.equal(source.weights_sha256, "4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5");
  assert.equal(source.projector_size, 1194827744);
  assert.equal(source.projector_sha256, "d8e2de16e17515d9061b23c9a002715f996f9e0c87b93a9354264611bfab9239");
  assert.deepEqual(source.chat_template, {
    repository: "google/gemma-4-26B-A4B-it",
    revision: "01e5b3ee840d3a9e0b0b493c593e85398a30ef75",
    filename: "chat_template.jinja",
    size: 18683,
    sha256: "ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4"
  });
  assert.equal(source.llama_runtime.engine, "llama.cpp-turboquant");
  assert.equal(source.llama_runtime.image, "shinrai/llama.cpp-turboquant:f272689");
  assert.equal(source.llama_runtime.image_id, "sha256:b7d403de5a2ca19c2d760386f1def391bb24c98f729cfdc4f9e23419efe7b5a3");
  assert.equal(source.llama_runtime.context_size, 32768);
  assert.equal(source.llama_runtime.aggregate_context_capacity, 655360);
  assert.equal(source.llama_runtime.per_slot_context_size, 32768);
  assert.equal(source.llama_runtime.parallel, 20);
  assert.equal(source.llama_runtime.continuous_batching, true);
  assert.equal(source.llama_runtime.cache_type_k, "turbo4");
  assert.equal(source.llama_runtime.cache_type_v, "turbo4");
});

test("qualified fetch and activation verify the template before any Docker action", () => {
  assert.match(fetcher, /gemma-26b-gguf-compatible-source\.json/u);
  assert.match(fetcher, /chat_template\.repository/u);
  assert.match(fetcher, /chat template" "\$expected_template_size" "\$expected_template_sha/u);
  assert.match(fetcher, /chat_template_source:"pinned_file"/u);
  assert.match(fetcher, /continuous_batching:\$continuous_batching/u);
  assert.match(controller, /verify_artifact '\.production\.chat_template'/u);
  assert.match(controller, /template_args=\(--chat-template-file "\/models\/\$template"\)/u);
  assert.match(controller, /--jinja \$\{template_args\[@\]\+"\$\{template_args\[@\]\}"\} --image-max-tokens/u);
  assert.match(controller, /-np "\$parallel" --cont-batching --kv-unified/u);
  assert.match(controller, /--health-cmd 'curl -sf http:\/\/127\.0\.0\.1:8080\/health \|\| exit 1'/u);
});
