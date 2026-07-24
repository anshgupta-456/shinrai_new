import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const root = new URL("../../", import.meta.url);
const readJson = async (path) => JSON.parse(await readFile(new URL(path, root), "utf8"));
const compose = await readFile(new URL("deploy/llm-stack/docker-compose.yml", root), "utf8");
const verifier = await readFile(new URL("ops/ws-model-registry-verify.sh", root), "utf8");
const switcher = await readFile(new URL("ops/ws-llm-switch.sh", root), "utf8");
const exclusiveController = await readFile(new URL("ops/ws-exclusive-model-switch.sh", root), "utf8");
const attester = await readFile(new URL("ops/ws-model-runtime-attestation.sh", root), "utf8");
const retrievalStager = await readFile(new URL("ops/ws-retrieval-models-stage.sh", root), "utf8");

test("immutable release worktrees resolve the protected host model environment fail-closed", () => {
  assert.match(switcher, /SHINRAI_HOST_LLM_ENV_FILE:-\/home\/dev\/projects\/shinrai-ws\/deploy\/llm-stack\/\.env/u);
  assert.match(switcher, /missing protected LLM environment/u);
  assert.match(switcher, /--env-file "\$LLM_ENV_FILE"/u);
  assert.doesNotMatch(switcher, /\[\[ -f "\$LLM_ENV_FILE" \]\] && compose/u);
});

test("all editions bind the exact attested July 2026 Shinrai Genius artifact", async () => {
  const registry = await readJson("deploy/llm-stack/model-registry.json");
  const contract = await readJson("projects/Shinrai-Design/legal/model-contract.json");
  assert.equal(registry.production.artifact_digest, contract.artifact_digest);
  assert.equal(`sha256:${registry.production.weights.sha256}`, contract.weights.sha256);
  assert.equal(`sha256:${registry.production.projector.sha256}`, contract.multimodal_projection.sha256);
  assert.equal(`sha256:${registry.production.chat_template.sha256}`, contract.chat_template.sha256);
  assert.equal(registry.production.chat_template.source.repository, contract.chat_template.repository);
  assert.equal(registry.production.chat_template.source.revision, contract.chat_template.revision);
  assert.equal(registry.serving_runtime.image, contract.serving_runtime.image);
  assert.deepEqual(registry.production.modalities, ["text", "image"]);
  assert.equal(registry.production.runtime.image_default_tokens, 280);
  assert.equal(registry.production.runtime.image_max_tokens, 1120);
  assert.equal(registry.production.runtime.temperature, 1);
  assert.equal(registry.production.runtime.top_p, 0.95);
  assert.equal(registry.production.runtime.top_k, 64);
  assert.equal(registry.production.runtime.swa_full, false);
  assert.deepEqual(registry.production.runtime, contract.configuration);

  for (const path of [
    "projects/Shinrai-Corporate/edition.json",
    "projects/Shinrai-Education/edition.json",
    "projects/Shinrai-Factory-Edition/edition.json"
  ]) {
    const edition = await readJson(path);
    assert.equal(edition.model_contract.alias, "shinrai-genius", path);
    assert.equal(edition.model_contract.artifact_digest, contract.artifact_digest, path);
  }
});

test("retrieval restores the proven multilingual 1024-dimensional index contract", async () => {
  const registry = await readJson("deploy/llm-stack/model-registry.json");
  assert.equal(registry.retrieval.embedding.alias, "bge-m3");
  assert.equal(registry.retrieval.embedding.dimensions, 1024);
  assert.deepEqual(registry.retrieval.embedding.source, {
    repository: "gpustack/bge-m3-GGUF",
    revision: "5acb8bca3a08db0f893e9c9f9a99861a095f2597"
  });
  assert.equal(registry.retrieval.embedding.sha256, "daec91ffb5dd0c27411bd71f29932917c49cf529a641d0168496c3a501e3062c");
  assert.equal(registry.retrieval.reranker.alias, "bge-reranker-v2-m3");
  assert.deepEqual(registry.retrieval.reranker.source, {
    repository: "gpustack/bge-reranker-v2-m3-GGUF",
    revision: "2e8b42c69b69b77059d34b72b0d0a835af7e5328"
  });
  assert.equal(registry.retrieval.reranker.sha256, "5df93be121c09c43432102ad2b9569d369ccb85c209ca7583e8ccd28f0e41b88");
  assert.match(compose, /--alias bge-m3 --embedding --pooling cls[\s\S]*--offline --no-ui/);
  assert.match(compose, /--alias bge-reranker-v2-m3 --rerank[\s\S]*--offline --no-ui/);
  assert.match(retrievalStager, /source\.revision/);
  assert.match(retrievalStager, /sha256sum/);
  assert.doesNotMatch(retrievalStager, /snapshot_download|hf download/);
});

test("the refresh preserves the existing internal Compose project identity", () => {
  assert.match(compose, /^name: shristyverse-llm$/mu);
  assert.doesNotMatch(compose, /^name: shinrai-models$/mu);
});

test("corrected Gemma 4 candidates stay fail-closed behind measured evaluation results", async () => {
  const registry = await readJson("deploy/llm-stack/model-registry.json");
  const receipt = await readJson("deploy/llm-stack/evaluations/gemma-4-12b-corrected-2026-07-23.json");
  const candidate = registry.evaluation_only["12b"];
  assert.equal(candidate.alias, "shinrai-gemma-4-12b");
  assert.equal(candidate.lifecycle, "evaluation-only");
  assert.equal(candidate.artifact_status, "corrected-vocabulary-evaluated");
  assert.equal(candidate.activation_enabled, false);
  assert.equal(candidate.admission, "rejected-factory-636-vision");
  assert.deepEqual(candidate.source, {
    repository: "google/gemma-4-12B-it-qat-q4_0-gguf",
    revision: "29d097773436b69ff9feafd636ab4cf873786537"
  });
  assert.deepEqual(candidate.weights, {
    path: "gemma-4/2026-07-17-corrected-vocabulary/12b/gemma-4-12b-it-qat-q4_0.gguf",
    size: 6975879296,
    sha256: "93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b"
  });
  assert.deepEqual(candidate.projector, {
    path: "gemma-4/2026-07-17-corrected-vocabulary/12b/mmproj-gemma-4-12b-it-qat-q4_0.gguf",
    size: 175115616,
    sha256: "cb018338a7538a9814d994bfe54644c71eb7ed54e31eae2f721e45fd3c260da7"
  });
  assert.deepEqual(candidate.runtime, {
    context_size: 16384,
    parallel: 1,
    cache_type_k: "turbo4",
    cache_type_v: "turbo4",
    image_max_tokens: 1120,
    reasoning_budget: 0
  });
  assert.equal(receipt.structured_text.passed_runs, 3);
  assert.equal(receipt.vision.exact_runs, 0);
  assert.deepEqual(receipt.vision.matched_fields_each_run, [3, 3, 3]);
  assert.equal(receipt.vision.runtime_crashes_observed, 1);
  assert.equal(receipt.decision.status, "rejected");
  assert.equal(receipt.decision.promotion_authorized, false);
  for (const profile of ["e2b", "e4b"]) {
    assert.equal(registry.evaluation_only[profile].artifact_status, "superseded-vocabulary");
    assert.equal(registry.evaluation_only[profile].activation_enabled, false);
    assert.equal(registry.evaluation_only[profile].admission, "rejected-loader");
  }
  assert.match(exclusiveController, /activation_enabled == true/u);
  assert.match(exclusiveController, /reasoning_budget/u);
  assert.match(exclusiveController, /remains quarantined/u);
});

test("release verification covers every local Gemma artifact while startup rechecks only live runtime files", () => {
  for (const query of [
    '.evaluation_only.\"12b\".weights',
    '.evaluation_only.\"12b\".projector',
    ".evaluation_only.e4b.weights",
    ".evaluation_only.e4b.projector",
    ".evaluation_only.e2b.weights",
    ".evaluation_only.e2b.projector"
  ]) assert.match(verifier, new RegExp(query.replaceAll(".", "\\.")));
  assert.match(verifier, /production\|runtime\|all/u);
  assert.match(verifier, /verify_entry '\.production\.chat_template' 'shinrai-genius chat template'/u);
  assert.match(verifier, /projects\/Shinrai-Design\/legal\/model-contract\.json/u);
  assert.match(verifier, /\.production\.runtime == \$approved\.configuration/u);
  assert.match(verifier, /\.serving_runtime == \$approved\.serving_runtime/u);
  assert.match(verifier, /model registry differs from the committed Shinrai Design model contract/u);
  assert.match(switcher, /REGISTRY_VERIFY\" runtime/g);
  assert.match(switcher, /RUNTIME_ATTEST/);
  assert.match(switcher, /\$REPO\/ops\/ws-exclusive-model-switch\.sh/u);
  assert.doesNotMatch(switcher, /\.local\/bin\/shinrai-model/u);
  for (const exactFlag of [
    "-ngl 999", "-b 2048", "-ub 2048", "--cache-reuse 256",
    "--temp 1.0", "--top-p 0.95", "--top-k 64", "--jinja", "-t 6", "-tb 6"
  ]) assert.ok(switcher.includes(exactFlag), `switcher must verify ${exactFlag}`);
  assert.match(switcher, /verify\)[\s\S]*verify_product_models[\s\S]*show_status/u);
  assert.match(switcher, /up -d --force-recreate llm-genius embed rerank/u);
  const primaryCommandCase = switcher.slice(switcher.lastIndexOf('case "${1:-status}" in'));
  const verifyCase = primaryCommandCase.slice(primaryCommandCase.indexOf("  verify)"), primaryCommandCase.indexOf("  status)"));
  assert.doesNotMatch(verifyCase, /up -d|force-recreate|docker compose/u);
  assert.match(attester, /\/home\/dev\/\.shinrai\/model-attestation/);
  assert.match(attester, /http:\/\/llm-genius:8080\/v1/);
  assert.doesNotMatch(attester, /\/run\/secrets|projects\/Shinrai-(?:Corporate|Education|Factory)/);
  assert.doesNotMatch(switcher, /REGISTRY_VERIFY\" all/g);
  assert.match(verifier, /realpath -e "\$MODEL_ROOT"/u);
  assert.match(verifier, /resolves through a symlink or outside the model root/u);
});
