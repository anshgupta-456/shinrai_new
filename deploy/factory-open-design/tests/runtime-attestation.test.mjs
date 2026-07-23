import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

import {
  FACTORY_GROK_BUILD_SOURCE_REVISION,
  FACTORY_MODEL_ALIAS,
  FACTORY_MODEL_ARTIFACT_DIGEST,
  FACTORY_PATCH_FILES,
  buildFactoryRuntimeAttestation,
  canonicalFactoryRuntimeAttestationJson,
  canonicalPatchStackSha256,
} from "../runtime-attestation.mjs";

const testDir = dirname(fileURLToPath(import.meta.url));
const directRoot = resolve(testDir, "../../..");
const repoRoot = existsSync(resolve(directRoot, "deploy", "factory-open-design"))
  ? directRoot
  : resolve(testDir, "../../../../..");
const tool = resolve(testDir, "../runtime-attestation.mjs");

const digest = (value) => createHash("sha256").update(value).digest("hex");

test("Factory release attestation binds the current root and exact 0001-0052 stack", () => {
  const attestation = buildFactoryRuntimeAttestation(repoRoot);
  const rootSha = execFileSync("git", ["-C", repoRoot, "rev-parse", "HEAD^{commit}"], {
    encoding: "utf8",
  }).trim();

  assert.deepEqual(Object.keys(attestation), [
    "schema_version",
    "root_sha",
    "patch_stack_sha256",
    "patch_stack_order",
    "grok_build_source_revision",
    "model_alias",
    "model_artifact_digest",
  ]);
  assert.equal(attestation.schema_version, 1);
  assert.equal(attestation.root_sha, rootSha);
  assert.match(attestation.patch_stack_sha256, /^sha256:[a-f0-9]{64}$/u);
  assert.equal(attestation.patch_stack_order, FACTORY_PATCH_FILES.join(","));
  assert.equal(FACTORY_PATCH_FILES.length, 52);
  assert.equal(FACTORY_PATCH_FILES[0], "0001-shinrai-factory-edition.patch");
  assert.equal(FACTORY_PATCH_FILES.at(-1), "0052-factory-review-routing-and-terminal-checkpoint.patch");
  assert.equal(attestation.grok_build_source_revision, FACTORY_GROK_BUILD_SOURCE_REVISION);
  assert.equal(attestation.model_alias, FACTORY_MODEL_ALIAS);
  assert.equal(attestation.model_artifact_digest, FACTORY_MODEL_ARTIFACT_DIGEST);
});

test("patch-stack digest is boundary-, name-, content-, and order-sensitive", () => {
  const first = { name: "0001-a.patch", content_sha256: digest("a") };
  const second = { name: "0002-b.patch", content_sha256: digest("b") };
  const baseline = canonicalPatchStackSha256([first, second]);
  assert.notEqual(canonicalPatchStackSha256([second, first]), baseline);
  assert.notEqual(canonicalPatchStackSha256([{ ...first, name: "0001-renamed.patch" }, second]), baseline);
  assert.notEqual(canonicalPatchStackSha256([{ ...first, content_sha256: digest("changed") }, second]), baseline);
});

test("CLI emits the exact canonical image document", () => {
  const expected = canonicalFactoryRuntimeAttestationJson(buildFactoryRuntimeAttestation(repoRoot));
  const actual = execFileSync(process.execPath, [tool, "expected", "--repo", repoRoot], {
    encoding: "utf8",
  }).trim();
  assert.equal(actual, expected);
  assert.equal(JSON.stringify(JSON.parse(actual)), actual);
});
