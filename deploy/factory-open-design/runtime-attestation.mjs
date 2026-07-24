#!/usr/bin/env node

import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { existsSync, lstatSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const FACTORY_PATCH_FILES = Object.freeze([
  "0001-shinrai-factory-edition.patch",
  "0002-factory-mail-intake.patch",
  "0003-factory-routing-catalog.patch",
  "0004-factory-routing-refresh.patch",
  "0005-factory-path-auth.patch",
  "0006-factory-mobile-settings.patch",
  "0007-factory-api-base-path.patch",
  "0008-factory-project-workflow.patch",
  "0009-factory-model-readiness.patch",
  "0010-factory-terminal-status.patch",
  "0011-factory-dependency-security.patch",
  "0012-factory-genius-cad.patch",
  "0013-factory-prepared-project-open.patch",
  "0014-factory-corpus-import.patch",
  "0015-factory-cad-followup-routing.patch",
  "0016-factory-ui-cad-rendering.patch",
  "0017-factory-direct-artifact-url-routing.patch",
  "0018-factory-grok-build-primary.patch",
  "0019-factory-shinrai-provenance.patch",
  "0020-factory-grok-build-only.patch",
  "0021-factory-agent-experience.patch",
  "0022-factory-shinrai-error-sanitizer.patch",
  "0023-factory-home-agent-rail.patch",
  "0024-factory-codex-grade-agent-ui.patch",
  "0025-factory-codex-grade-run-card.patch",
  "0026-factory-codex-like-agent-surface.patch",
  "0027-factory-acp-control-event-redaction.patch",
  "0028-factory-human-readable-mcp-cards.patch",
  "0029-factory-prose-mcp-name-redaction.patch",
  "0030-factory-markdown-mcp-name-redaction.patch",
  "0031-factory-product-tool-language.patch",
  "0032-factory-display-only-error-preservation.patch",
  "0033-factory-thinking-product-language.patch",
  "0034-factory-readable-generic-tool-errors.patch",
  "0035-factory-shinrai-build-icon-path.patch",
  "0036-factory-suppress-duplicate-run-failure-prose.patch",
  "0037-factory-acp-shell-sigterm-success.patch",
  "0038-factory-human-cad-completion.patch",
  "0039-factory-verified-pass-only.patch",
  "0040-factory-continuation-status-boundary.patch",
  "0041-factory-cad-request-artifact-binding.patch",
  "0042-factory-interactive-cad-viewer.patch",
  "0043-factory-bilingual-agent-spacing.patch",
  "0044-factory-visible-text-to-cad-workspace.patch",
  "0045-factory-guided-cad-pipeline.patch",
  "0046-factory-semantic-cad-gate.patch",
  "0047-factory-checkpoint-precedence.patch",
  "0048-factory-cad-completion-intent.patch",
  "0049-factory-human-assistant-journey.patch",
  "0050-factory-cad-definition-and-skill-routing.patch",
  "0051-factory-trusted-review-completion.patch",
  "0052-factory-review-routing-and-terminal-checkpoint.patch",
  "0053-factory-review-snapshot-acceptance-ui.patch",
  "0054-factory-single-review-writer.patch",
  "0055-factory-alloy-temper-grammar.patch",
  "0056-factory-authoritative-cad-ready-ui.patch",
  "0057-factory-plate-thickness-challenge-alias.patch",
]);

export const FACTORY_GROK_BUILD_SOURCE_REVISION = "8adf9013a0929e5c7f1d4e849492d2387837a28d";
export const FACTORY_MODEL_ALIAS = "shinrai-genius";
export const FACTORY_MODEL_ARTIFACT_DIGEST =
  "sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000";
export const FACTORY_RUNTIME_ATTESTATION_PATH = "/usr/share/shinrai-factory/runtime-attestation.json";

const SHA40 = /^[a-f0-9]{40}$/u;
const SHA256 = /^sha256:[a-f0-9]{64}$/u;
const moduleDir = dirname(fileURLToPath(import.meta.url));
const directRoot = resolve(moduleDir, "../..");
const moduleRoot = existsSync(join(directRoot, "deploy", "factory-open-design"))
  ? directRoot
  : resolve(moduleDir, "../../../..");

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

function regularFile(path, label) {
  const stat = lstatSync(path);
  invariant(stat.isFile() && !stat.isSymbolicLink(), `${label} must be a regular non-symlink file: ${path}`);
}

function contentSha256(content) {
  return createHash("sha256").update(content).digest("hex");
}

/**
 * Hash a boundary-preserving canonical manifest instead of concatenating raw
 * patch bytes. Each record is `name NUL content-sha256 LF`; changing a name,
 * position, or byte therefore changes the final stack digest.
 */
export function canonicalPatchStackSha256(records) {
  const hash = createHash("sha256");
  for (const record of records) {
    invariant(typeof record?.name === "string" && record.name.length > 0, "patch record name is invalid");
    invariant(/^[a-f0-9]{64}$/u.test(record.content_sha256), `patch content digest is invalid: ${record.name}`);
    hash.update(record.name, "utf8");
    hash.update(Buffer.from([0]));
    hash.update(record.content_sha256, "ascii");
    hash.update("\n", "ascii");
  }
  return `sha256:${hash.digest("hex")}`;
}

export function buildFactoryRuntimeAttestation(repoRoot = moduleRoot) {
  const root = resolve(repoRoot);
  const deployRoot = join(root, "deploy", "factory-open-design");
  const patchesRoot = join(deployRoot, "patches");
  const numberedPatchEntries = readdirSync(patchesRoot, { withFileTypes: true })
    .filter((entry) => /^\d{4}-.*\.patch$/u.test(entry.name));
  invariant(
    numberedPatchEntries.every((entry) => entry.isFile() && !entry.isSymbolicLink()),
    "Factory numbered patch inventory contains a non-regular entry",
  );
  const actualPatchFiles = numberedPatchEntries.map((entry) => entry.name).sort();
  invariant(
    JSON.stringify(actualPatchFiles) === JSON.stringify(FACTORY_PATCH_FILES),
    `Factory patch inventory must be exactly ordered 0001-0057: ${actualPatchFiles.join(",")}`,
  );

  const patchRecords = FACTORY_PATCH_FILES.map((name) => {
    const path = join(patchesRoot, name);
    regularFile(path, `Factory patch ${name}`);
    return { name, content_sha256: contentSha256(readFileSync(path)) };
  });

  const sourceRevisionPath = join(deployRoot, "grok", "SOURCE_REVISION");
  regularFile(sourceRevisionPath, "Grok Build source revision");
  const grokBuildSourceRevision = readFileSync(sourceRevisionPath, "utf8").trim();
  invariant(
    grokBuildSourceRevision === FACTORY_GROK_BUILD_SOURCE_REVISION,
    `Factory Grok Build source revision must be ${FACTORY_GROK_BUILD_SOURCE_REVISION}`,
  );

  const modelRegistryPath = join(root, "deploy", "llm-stack", "model-registry.json");
  regularFile(modelRegistryPath, "Shinrai model registry");
  const modelRegistry = JSON.parse(readFileSync(modelRegistryPath, "utf8"));
  invariant(modelRegistry?.production?.alias === FACTORY_MODEL_ALIAS, "Factory production model alias drifted");
  invariant(
    modelRegistry?.production?.artifact_digest === FACTORY_MODEL_ARTIFACT_DIGEST,
    "Factory production model artifact digest drifted",
  );

  const rootSha = execFileSync("git", ["-C", root, "rev-parse", "HEAD^{commit}"], {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  }).trim();
  invariant(SHA40.test(rootSha), `Factory root revision is invalid: ${rootSha}`);

  const patchStackSha256 = canonicalPatchStackSha256(patchRecords);
  invariant(SHA256.test(patchStackSha256), "Factory patch stack digest is invalid");

  // Key order is the canonical on-image serialization contract. Keep this
  // object flat so Docker labels can independently attest every value.
  return Object.freeze({
    schema_version: 1,
    root_sha: rootSha,
    patch_stack_sha256: patchStackSha256,
    patch_stack_order: FACTORY_PATCH_FILES.join(","),
    grok_build_source_revision: grokBuildSourceRevision,
    model_alias: FACTORY_MODEL_ALIAS,
    model_artifact_digest: FACTORY_MODEL_ARTIFACT_DIGEST,
  });
}

export function canonicalFactoryRuntimeAttestationJson(attestation) {
  return JSON.stringify(attestation);
}

function usage() {
  process.stderr.write("usage: runtime-attestation.mjs expected [--repo PATH]\n");
  process.exit(2);
}

function main() {
  const [command = "expected", ...args] = process.argv.slice(2);
  if (command !== "expected") usage();
  let repoRoot = moduleRoot;
  for (let index = 0; index < args.length; index += 1) {
    if (args[index] !== "--repo" || !args[index + 1] || index + 2 !== args.length) usage();
    repoRoot = args[index + 1];
    index += 1;
  }
  process.stdout.write(`${canonicalFactoryRuntimeAttestationJson(buildFactoryRuntimeAttestation(repoRoot))}\n`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main();
  } catch (error) {
    process.stderr.write(`[factory-runtime-attestation] ERROR: ${error.message}\n`);
    process.exit(1);
  }
}
