import test from "node:test";
import assert from "node:assert/strict";
import { access, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const root = resolve(import.meta.dirname, "../..");
const scriptPath = join(root, "ops/ws-retrieval-models-stage.sh");
const script = await readFile(scriptPath, "utf8");

test("retrieval staging is revision-pinned, cache-free, hash-gated, and model-root confined", () => {
  assert.match(script, /source\.repository/);
  assert.match(script, /source\.revision/);
  assert.match(script, /revision.*\^\[a-f0-9\]\{40\}/s);
  assert.match(script, /huggingface\.co\/\$repository\/resolve\/\$revision/);
  assert.match(script, /sha256sum/);
  assert.match(script, /stat -c %s/);
  assert.match(script, /validate_directory_path/);
  assert.match(script, /target escapes model root/);
  assert.match(script, /usage: \$0 \{stage\|verify\}/);
  assert.doesNotMatch(script, /HF_HOME|HUGGINGFACE_HUB_CACHE|snapshot_download|hf download/);
});

test("retrieval staging rejects an intermediate symlink before creating any outside directory", async (t) => {
  const directory = await mkdtemp(join(tmpdir(), "shinrai-retrieval-stage-"));
  t.after(async () => rm(directory, { recursive: true, force: true }));
  const modelRoot = join(directory, "models");
  const outside = join(directory, "outside");
  const registry = join(directory, "registry.json");
  await mkdir(modelRoot);
  await mkdir(outside);
  await symlink(outside, join(modelRoot, "retrieval"));
  const entry = {
    source: { repository: "owner/model", revision: "a".repeat(40) },
    path: "retrieval/2026-07-16/model.gguf",
    size: 1,
    sha256: "b".repeat(64)
  };
  await writeFile(registry, JSON.stringify({ retrieval: { embedding: entry, reranker: entry } }));

  const result = spawnSync("bash", [scriptPath, "verify"], {
    cwd: root,
    encoding: "utf8",
    env: { ...process.env, SHINRAI_MODEL_REGISTRY: registry, SHINRAI_MODEL_ROOT: modelRoot }
  });
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /symlink component|escapes model root/);
  await assert.rejects(access(join(outside, "2026-07-16")), (error) => error?.code === "ENOENT");
});
