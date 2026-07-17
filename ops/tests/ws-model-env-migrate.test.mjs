import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { spawnSync } from "node:child_process";
import test from "node:test";

const root = resolve(import.meta.dirname, "../..");
const script = join(root, "ops/ws-model-env-migrate.sh");

function values(document, key) {
  return document.split("\n").filter((line) => line.startsWith(`${key}=`));
}

test("model migration pins one attested runtime and keeps ASR off the product GPU", async () => {
  const directory = await mkdtemp(join(tmpdir(), "shinrai-model-env-"));
  const factory = join(directory, "factory.env");
  const shared = join(directory, "llm.env");
  try {
    await writeFile(factory, [
      "FACTORY_MODEL_TOPOLOGY=standalone",
      "FACTORY_LLAMACPP_IMAGE=stale",
      "FACTORY_LLAMACPP_IMAGE=duplicate",
      "KEEP_FACTORY_SECRET=unchanged",
      ""
    ].join("\n"), { mode: 0o600 });
    await writeFile(shared, [
      "LLAMACPP_IMAGE=stale",
      "LLAMACPP_IMAGE=duplicate",
      "ASR_DEVICE=cuda",
      "GENIUS_LLAMACPP_IMAGE=retired",
      "GENIUS_CACHE_TYPE_K=retired",
      "GENIUS_CACHE_TYPE_V=retired",
      "KEEP_SHARED_SECRET=unchanged",
      ""
    ].join("\n"), { mode: 0o600 });

    const result = spawnSync("bash", [script], {
      cwd: root,
      encoding: "utf8",
      env: { ...process.env, FACTORY_OPEN_DESIGN_ENV: factory, SHINRAI_LLM_ENV_FILE: shared }
    });
    assert.equal(result.status, 0, result.stderr || result.stdout);

    const factoryDocument = await readFile(factory, "utf8");
    const sharedDocument = await readFile(shared, "utf8");
    assert.deepEqual(values(factoryDocument, "FACTORY_MODEL_TOPOLOGY"), ["FACTORY_MODEL_TOPOLOGY=umbrella"]);
    assert.equal(values(factoryDocument, "FACTORY_LLAMACPP_IMAGE").length, 1);
    assert.match(factoryDocument, /^KEEP_FACTORY_SECRET=unchanged$/mu);
    assert.deepEqual(values(sharedDocument, "LLAMACPP_IMAGE"), [
      "LLAMACPP_IMAGE=shinrai/llama.cpp-turboquant:f272689"
    ]);
    assert.deepEqual(values(sharedDocument, "ASR_DEVICE"), ["ASR_DEVICE=cpu"]);
    assert.doesNotMatch(sharedDocument, /^GENIUS_(?:LLAMACPP_IMAGE|CACHE_TYPE_[KV])=/mu);
    assert.match(sharedDocument, /^KEEP_SHARED_SECRET=unchanged$/mu);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
