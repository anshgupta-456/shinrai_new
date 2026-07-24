import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, lstatSync, mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const testDir = dirname(fileURLToPath(import.meta.url));
const editionRoot = resolve(testDir, "../../..");
const superprojectRoot = resolve(testDir, "../../../../..");
const repoRoot = existsSync(join(editionRoot, "ops", "ws-factory-open-design-deploy.sh"))
  ? editionRoot
  : superprojectRoot;
const deployScript = readFileSync(join(repoRoot, "ops", "ws-factory-open-design-deploy.sh"), "utf8");
const intakeCadSmoke = readFileSync(join(repoRoot, "ops", "ws-factory-intake-cad-smoke.sh"), "utf8");
const runtimeDockerfile = readFileSync(join(repoRoot, "deploy", "factory-open-design", "Dockerfile.runtime"), "utf8");
const runtimeAttestationTool = readFileSync(join(repoRoot, "deploy", "factory-open-design", "runtime-attestation.mjs"), "utf8");
const grokConfig = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "config.toml"), "utf8");
const grokOrchestrator = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "factory-orchestrator.md"), "utf8");
const grokEntrypoint = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "entrypoint.sh"), "utf8");
const factoryEnvExample = readFileSync(join(repoRoot, "deploy", "factory-open-design", ".env.example"), "utf8");
const factoryCompose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
const umbrellaCompose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.umbrella.yml"), "utf8");

test("Factory release journey proves source intake through verified 3D artifacts", () => {
  assert.match(intakeCadSmoke, /\/api\/factory\/intake\/workspace-project/u);
  assert.match(intakeCadSmoke, /\/api\/factory\/corpus\/files/u);
  assert.match(intakeCadSmoke, /SHINRAI_FACTORY_CAD_SOURCE_SHA256/u);
  assert.match(intakeCadSmoke, /636-260302-4951/u);
  assert.match(intakeCadSmoke, /shinrai-drawing-reconstruction/u);
  assert.match(intakeCadSmoke, /\/api\/factory\/reviews\/projects\/\$project_id/u);
  assert.match(intakeCadSmoke, /FACTORY_REVIEW_STALE/u);
  assert.match(intakeCadSmoke, /refusing dishonest human acceptance/u);
  assert.match(intakeCadSmoke, /reviewState == "accepted"/u);
  assert.match(intakeCadSmoke, /shinrai-parametric-cad/u);
  assert.match(intakeCadSmoke, /\/factory\/cad-approval/u);
  assert.match(intakeCadSmoke, /\/api\/factory\/cad\/projects\/\$project_id\/generate/u);
  assert.match(intakeCadSmoke, /FACTORY_CAD_ARTIFACT_BLOCKED/u);
  assert.match(intakeCadSmoke, /--path-as-is/u);
  assert.match(intakeCadSmoke, /04-cad%5Cmodel\.stl/u);
  assert.match(intakeCadSmoke, /04-cad\/\/model\.step/u);
  assert.match(intakeCadSmoke, /FACTORY_CAD_ARTIFACT_PATH_INVALID/u);
  assert.match(intakeCadSmoke, /FACTORY_CAD_ARTIFACT_NOT_FOUND/u);
  assert.match(intakeCadSmoke, /FACTORY_CAD_ARTIFACT_PROTECTED/u);
  assert.match(intakeCadSmoke, /FACTORY_CAD_GENERIC_EXPORT_DISABLED/u);
  assert.match(intakeCadSmoke, /X-Shinrai-CAD-Store/u);
  assert.match(intakeCadSmoke, /protected-external-snapshot/u);
  assert.match(intakeCadSmoke, /protected CAD generic write/u);
  assert.match(intakeCadSmoke, /\/files\/rename/u);
  assert.match(intakeCadSmoke, /\/versions\/forged\/restore/u);
  assert.match(intakeCadSmoke, /protected CAD folder delete/u);
  assert.match(intakeCadSmoke, /\/search\?q=/u);
  assert.match(intakeCadSmoke, /generic search exposed a protected CAD artifact/u);
  assert.match(intakeCadSmoke, /\/export\/manifest/u);
  assert.match(intakeCadSmoke, /\/result-package/u);
  assert.match(intakeCadSmoke, /forged protected message metadata/u);
  assert.match(intakeCadSmoke, /\.verification \| has\("integrityAuthenticatorSha256"\) \| not/u);
  assert.match(intakeCadSmoke, /exposed its private integrity authenticator/u);
  assert.match(intakeCadSmoke, /protectedStore == "external_snapshot"/u);
  assert.match(intakeCadSmoke, /verification_sha_before_attacks/u);
  assert.match(intakeCadSmoke, /protected CAD attacks changed the current verification receipt/u);
  assert.match(intakeCadSmoke, /single-use CAD approval replay/u);
  assert.match(intakeCadSmoke, /ISO-10303-21/u);
  assert.match(intakeCadSmoke, /request\.schemaVersion == 2/u);
  assert.match(intakeCadSmoke, /sourceVerification\.coverageSha256/u);
  assert.match(intakeCadSmoke, /kernelVerificationCurrent == false/u);
  assert.match(intakeCadSmoke, /kernelVerificationCurrent == true/u);
  assert.match(intakeCadSmoke, /requestInvariantValidation\.holeFeatures/u);
  assert.match(intakeCadSmoke, /sourceCoverageValidation\.complete == true/u);
  assert.match(intakeCadSmoke, /verification\.projectId == \$project/u);
  assert.match(intakeCadSmoke, /status=draft_non_manufacturing/u);
});
const humanCadCompletionPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0038-factory-human-cad-completion.patch"),
  "utf8",
);
const verifiedPassOnlyPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0039-factory-verified-pass-only.patch"),
  "utf8",
);
const continuationStatusBoundaryPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0040-factory-continuation-status-boundary.patch"),
  "utf8",
);
const cadRequestArtifactBindingPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0041-factory-cad-request-artifact-binding.patch"),
  "utf8",
);
const interactiveCadViewerPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0042-factory-interactive-cad-viewer.patch"),
  "utf8",
);
const bilingualAgentSpacingPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0043-factory-bilingual-agent-spacing.patch"),
  "utf8",
);
const visibleTextToCadWorkspacePatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0044-factory-visible-text-to-cad-workspace.patch"),
  "utf8",
);
const guidedCadPipelinePatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0045-factory-guided-cad-pipeline.patch"),
  "utf8",
);
const semanticCadGatePatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0046-factory-semantic-cad-gate.patch"),
  "utf8",
);
const checkpointPrecedencePatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0047-factory-checkpoint-precedence.patch"),
  "utf8",
);
const cadCompletionIntentPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0048-factory-cad-completion-intent.patch"),
  "utf8",
);
const humanAssistantJourneyPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0049-factory-human-assistant-journey.patch"),
  "utf8",
);
const cadDefinitionSkillRoutingPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0050-factory-cad-definition-and-skill-routing.patch"),
  "utf8",
);
const trustedReviewCompletionPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0051-factory-trusted-review-completion.patch"),
  "utf8",
);
const reviewRoutingTerminalCheckpointPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0052-factory-review-routing-and-terminal-checkpoint.patch"),
  "utf8",
);
const reviewSnapshotAcceptanceUiPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0053-factory-review-snapshot-acceptance-ui.patch"),
  "utf8",
);
const singleReviewWriterPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0054-factory-single-review-writer.patch"),
  "utf8",
);
const alloyTemperGrammarPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0055-factory-alloy-temper-grammar.patch"),
  "utf8",
);
const authoritativeCadReadyUiPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0056-factory-authoritative-cad-ready-ui.patch"),
  "utf8",
);
const plateThicknessChallengeAliasPatch = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "patches", "0057-factory-plate-thickness-challenge-alias.patch"),
  "utf8",
);
const textToCadProvenance = JSON.parse(readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "cad-executor", "vendor", "text-to-cad-0.3.9", "PROVENANCE.json"),
  "utf8",
));
const cadExecutorDockerfile = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "cad-executor", "Dockerfile"),
  "utf8",
);
const cadRuntimeLock = readFileSync(
  join(repoRoot, "deploy", "factory-open-design", "cad-executor", "requirements.lock"),
);
const TEXT_TO_CAD_CAPSULE_SHA256 = Object.freeze({
  "LICENSE": "c122f8e06704acaab9f2715b9940cdfdf1b35cf575088b4890970c6259027361",
  "PROVENANCE.json": "5fac4477477093107f0ea2bc5c5dd2410767a4a767e745b6c9ae7e0999604b25",
  "README-SHINRAI.md": "ba1d30a1ad2185a3bf6f16bb2912ab6cdfb5784a00dcdc53423c566773937f08",
  "cadpy/__init__.py": "11766450b58e7a5c4f302d8b84358ece36efc18b019909b063a5a18d793c4a83",
  "cadpy/glb_mesh_payload.py": "d443864fab858d2a46686eddcb4ac9c78790fc66a5e41bac0e074993f3c7e70d",
  "cadpy/glb_topology.py": "b7c4abbfbff6867574a9033408e12fed7366af0039475e8a8dc45f70ee64a7ee",
  "cadpy/metadata.py": "478e73ccf8c0ca4a5e7e673ba12beb7a8468b0501912dea40ae272241a730988",
  "cadpy/selector_types.py": "6397931b98d9ab4e31d05a73351d7a722904fe0b1fa07125d4d277f6fb14e348",
  "cadpy/step_hash.py": "d392a61382c5193bbb4ff032018b51d67928561209cc87d59539c5eb2d2f0763",
  "cadpy/step_scene.py": "0e86b79094cb6c82ebfcbce5d1fffbd9d33a42d6559050b98378a19434b0b2aa",
});
const TEXT_TO_CAD_UPSTREAM_SHA256 = Object.freeze(Object.fromEntries(
  Object.entries(TEXT_TO_CAD_CAPSULE_SHA256)
    .filter(([name]) => name === "LICENSE" || name.startsWith("cadpy/"))
    .map(([name, digest]) => [name, `sha256:${digest}`]),
));

function regularFileInventory(root, directory = "") {
  const result = [];
  for (const name of readdirSync(join(root, directory)).sort()) {
    const relativePath = directory ? `${directory}/${name}` : name;
    const stat = lstatSync(join(root, relativePath));
    assert.equal(stat.isSymbolicLink(), false, `vendored symlink is forbidden: ${relativePath}`);
    if (stat.isDirectory()) result.push(...regularFileInventory(root, relativePath));
    else {
      assert.equal(stat.isFile(), true, `vendored special file is forbidden: ${relativePath}`);
      result.push(relativePath);
    }
  }
  return result;
}
const agenticProfileTool = join(repoRoot, "ops", "agentic-chat-profiles.mjs");
const factoryPin = "4567a0d57557b29eb79ef1f7a40826f2b801d982";
const editionPatches = [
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
];
const supportedSkills = [
  "shinrai-drawing-reconstruction",
  "shinrai-engineering-review",
  "shinrai-factory-orchestrator",
  "shinrai-parametric-cad",
];

test("Factory vendors an exact read-only text-to-CAD validation capsule", () => {
  const vendorRoot = join(repoRoot, "deploy", "factory-open-design", "cad-executor", "vendor", "text-to-cad-0.3.9");
  assert.deepEqual(regularFileInventory(vendorRoot), Object.keys(TEXT_TO_CAD_CAPSULE_SHA256).sort());
  for (const [relativePath, expected] of Object.entries(TEXT_TO_CAD_CAPSULE_SHA256)) {
    const actual = createHash("sha256").update(readFileSync(join(vendorRoot, relativePath))).digest("hex");
    assert.equal(actual, expected, `vendored file drift: ${relativePath}`);
  }
  const capsuleDigestInput = Object.keys(TEXT_TO_CAD_CAPSULE_SHA256).sort()
    .map((name) => `${name}\0${TEXT_TO_CAD_CAPSULE_SHA256[name]}\n`).join("");
  assert.equal(
    createHash("sha256").update(capsuleDigestInput).digest("hex"),
    "5dbb2fab5bc320d5e4cf3bf0057a5f74447122e412a90d1c8dcc14bec1a2c7cb",
  );
  assert.deepEqual(Object.keys(textToCadProvenance).sort(), [
    "excluded", "files", "import_policy", "license", "name", "product_identity", "source_archive_sha256", "source_commit", "source_url", "version",
  ]);
  assert.deepEqual(textToCadProvenance.files, TEXT_TO_CAD_UPSTREAM_SHA256);
  assert.equal(textToCadProvenance.source_url, "https://github.com/earthtojake/text-to-cad");
  assert.equal(textToCadProvenance.source_archive_sha256, "6c44727c1154ebb129a130e8e59605bcd467dc3ee9a142f8a64e10d5a02c264b");
  assert.doesNotMatch(cadExecutorDockerfile, /COPY\s+vendor\/text-to-cad-0\.3\.9\s+/u);
  for (const relativePath of Object.keys(TEXT_TO_CAD_CAPSULE_SHA256)) {
    assert.match(cadExecutorDockerfile, new RegExp(relativePath.replaceAll(".", "\\."), "u"));
  }
  assert.match(cadExecutorDockerfile, /python:3\.12\.13-slim-trixie@sha256:57cd7c3a7a273101a6485ba99423ee568157882804b1124b4dd04266317710de/u);
  assert.match(cadExecutorDockerfile, /s\|URIs: http:\/\/deb\.debian\.org\/debian\$\|URIs: http:\/\/snapshot\.debian\.org\/archive\/debian\/20260713T000000Z\|/u);
  assert.equal((cadExecutorDockerfile.match(/snapshot\.debian\.org\/archive\/(?:debian|debian-security)\/20260713T000000Z/gu) || []).length, 2);
  assert.match(cadExecutorDockerfile, /Acquire::Check-Valid-Until=false/u);
  assert.match(cadExecutorDockerfile, /libgl1=1\.7\.0-1\+b2/u);
  assert.match(cadExecutorDockerfile, /--only-binary=:all: --require-hashes/u);
  assert.equal(createHash("sha256").update(cadRuntimeLock).digest("hex"), "2bb0ae915c31a558bc9797a46ddbb291f78bb452042d1219a1e5be3467c338dc");
  assert.doesNotMatch(factoryCompose, /CADQUERY_VERSION/u);
  assert.match(factoryCompose, /\n  factory-cad-executor:\n[\s\S]*?tmpfs: \["\/tmp:rw,noexec,nosuid,nodev,size=128m"\]/u);
});

test("Factory image carries immutable root, patch-stack, Grok, and model attestation", () => {
  assert.match(runtimeAttestationTool, /FACTORY_PATCH_FILES = Object\.freeze/u);
  assert.match(runtimeAttestationTool, /canonicalPatchStackSha256/u);
  assert.match(runtimeAttestationTool, /name NUL content-sha256 LF/u);
  assert.match(runtimeAttestationTool, /8adf9013a0929e5c7f1d4e849492d2387837a28d/u);
  assert.match(runtimeAttestationTool, /sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000/u);
  for (const argument of [
    "SHINRAI_FACTORY_ROOT_SHA",
    "SHINRAI_FACTORY_PATCH_STACK_SHA256",
    "SHINRAI_FACTORY_PATCH_STACK_ORDER",
    "SHINRAI_FACTORY_GROK_BUILD_SOURCE_REVISION",
    "SHINRAI_FACTORY_MODEL_ALIAS",
    "SHINRAI_FACTORY_MODEL_ARTIFACT_DIGEST",
  ]) {
    assert.match(factoryCompose, new RegExp(`${argument}: \\$\\{${argument}:\\?`, "u"));
    assert.match(runtimeDockerfile, new RegExp(`ARG ${argument}`, "u"));
    assert.match(deployScript, new RegExp(`${argument}=`, "u"));
    assert.match(deployScript, new RegExp(`export [^\\n]*${argument}`, "u"));
  }
  assert.match(runtimeDockerfile, /org\.opencontainers\.image\.revision/u);
  assert.match(runtimeDockerfile, /com\.shristyverse\.shinrai\.factory\.patch-stack-sha256/u);
  assert.match(runtimeDockerfile, /com\.shristyverse\.shinrai\.factory\.grok-build-source-revision/u);
  assert.match(runtimeDockerfile, /com\.shristyverse\.shinrai\.factory\.model-artifact-digest/u);
  assert.match(runtimeDockerfile, /\/usr\/share\/shinrai-factory\/runtime-attestation\.json/u);
  assert.match(deployScript, /workspace must be clean before minting an exact root-bound Factory runtime/u);
  assert.match(deployScript, /docker inspect "\$container" --format '\{\{\.Image\}\}'/u);
  assert.match(deployScript, /docker image inspect "\$image_id"/u);
  assert.match(deployScript, /live Factory runtime attestation differs from the release source/u);
});

test("Factory deploy preflight accepts only the four isolated Factory skills", () => {
  const expectedSkills = supportedSkills.join(",");
  const sourceSkills = readdirSync(join(repoRoot, "deploy", "factory-open-design", "skills"), {
    withFileTypes: true,
  })
    .filter((entry) => entry.isDirectory())
    .map((entry) => entry.name)
    .sort()
    .join(",");

  assert.match(deployScript, new RegExp(`^EXPECTED_SKILLS="${expectedSkills}"$`, "m"));
  assert.match(deployScript, /unexpected Factory skill source catalogue/u);
  assert.equal(sourceSkills, expectedSkills);
});

test("Factory deploy attests bounded per-row drawing-review transitions", () => {
  const reviewTemplate = readFileSync(
    join(
      repoRoot,
      "deploy",
      "factory-open-design",
      "skills",
      "shinrai-drawing-reconstruction",
      "assets",
      "template.html",
    ),
    "utf8",
  );
  assert.match(reviewTemplate, /function reviewIsResolved/u);
  assert.match(reviewTemplate, /async function saveServerReview/u);
  assert.doesNotMatch(reviewTemplate, /function applyAllState/u);
  assert.match(deployScript, /drawing review template is missing bounded per-row review transitions/u);
  assert.match(deployScript, /drawing review renderer removed bounded per-row review transitions/u);
  assert.match(deployScript, /"analysisContract": \{/u);
  assert.match(deployScript, /"sourceContract": \{/u);
  assert.match(deployScript, /"raster": \{/u);
  assert.match(deployScript, /sha256:431ced6916a2a21a156e38701afe55bbd7f88969fbbfc56d7fe099d47f265460/u);
});

test("Factory deploy is bound to the reusable Factory agentic chat profile", () => {
  execFileSync(process.execPath, [agenticProfileTool, "validate", "--root", repoRoot, "--product", "factory"]);
  assert.match(deployScript, /AGENTIC_CHAT_PROFILE_TOOL/u);
  assert.match(deployScript, /validate --root "\$REPO" --product factory/u);
  const factoryProfile = readFileSync(join(repoRoot, "products", "factory", "AI", "agentic-chat.json"), "utf8");
  assert.match(factoryProfile, /"adapter": "grok-build"/u);
  assert.match(factoryProfile, /"primary_is_sole_writer": true/u);
});

test("Factory gives Shinrai Build two typed local write operations and no generic shell", () => {
  assert.match(grokConfig, /\[mcp_servers\.shinrai_factory_review\]/u);
  assert.match(grokConfig, /\/usr\/share\/shinrai-factory-mcp\/factory-review\.mjs/u);
  assert.match(grokConfig, /MCPTool\(shinrai_factory_review__reconstruct_drawing_review\)/u);
  assert.match(grokConfig, /MCPTool\(shinrai_factory_review__write_parametric_cad_request\)/u);
  assert.match(grokConfig, /\[compat\.claude\][\s\S]*?mcps = false/u);
  assert.match(grokConfig, /\[compat\.cursor\][\s\S]*?mcps = false/u);
  assert.doesNotMatch(grokOrchestrator, /^\s*-\s*(?:bash|run_terminal_command)\s*$/mu);
  assert.match(grokOrchestrator, /shinrai_factory_review__reconstruct_drawing_review/u);
  assert.match(grokOrchestrator, /shinrai_factory_review__write_parametric_cad_request/u);
  assert.match(grokOrchestrator, /"mode":"compile_accepted_review"/u);
  assert.match(runtimeDockerfile, /factory-review\.mjs/u);
});

test("Factory presents bounded Shinrai Build progress and safe diagnostics", () => {
  const agentExperiencePatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0021-factory-agent-experience.patch"),
    "utf8",
  );
  const errorSanitizerPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0022-factory-shinrai-error-sanitizer.patch"),
    "utf8",
  );
  const homeAgentRailPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0023-factory-home-agent-rail.patch"),
    "utf8",
  );
  const codexGradeAgentUiPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0024-factory-codex-grade-agent-ui.patch"),
    "utf8",
  );
  const codexLikeAgentSurfacePatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0026-factory-codex-like-agent-surface.patch"),
    "utf8",
  );
  const humanReadableMcpCardsPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0028-factory-human-readable-mcp-cards.patch"),
    "utf8",
  );
  const proseMcpNameRedactionPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0029-factory-prose-mcp-name-redaction.patch"),
    "utf8",
  );
  const markdownMcpNameRedactionPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0030-factory-markdown-mcp-name-redaction.patch"),
    "utf8",
  );
  const productToolLanguagePatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0031-factory-product-tool-language.patch"),
    "utf8",
  );
  const displayOnlyErrorPreservationPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0032-factory-display-only-error-preservation.patch"),
    "utf8",
  );
  const thinkingProductLanguagePatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0033-factory-thinking-product-language.patch"),
    "utf8",
  );
  const readableGenericToolErrorsPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0034-factory-readable-generic-tool-errors.patch"),
    "utf8",
  );
  const shinraiBuildIconPathPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0035-factory-shinrai-build-icon-path.patch"),
    "utf8",
  );
  const duplicateRunFailureProsePatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0036-factory-suppress-duplicate-run-failure-prose.patch"),
    "utf8",
  );
  const acpShellSigtermSuccessPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0037-factory-acp-shell-sigterm-success.patch"),
    "utf8",
  );
  assert.match(agentExperiencePatch, /showDetails=\{!SHINRAI_FACTORY_EDITION\}/u);
  assert.match(agentExperiencePatch, /Shinrai Build work trace/u);
  assert.match(agentExperiencePatch, /buildShinraiWorkTrace/u);
  assert.match(agentExperiencePatch, /Research.+Deep Think.+Plan.+Act.+Verify.+Fix/su);
  assert.match(agentExperiencePatch, /No external write authority granted/u);
  assert.match(agentExperiencePatch, /available_commands_update/u);
  assert.match(errorSanitizerPatch, /sanitizeAssistantRunFailureContent/u);
  assert.match(errorSanitizerPatch, /Shinrai Build run diagnostics/u);
  assert.match(errorSanitizerPatch, /Shinrai Build tool output failed/u);
  assert.match(agentExperiencePatch, /^\+\s+'Shinrai Design run diagnostics'/mu);
  assert.match(agentExperiencePatch, /^\+\s+`agent: \$\{input\.agentId === 'grok-build' \? 'Shinrai Build'/mu);
  assert.match(agentExperiencePatch, /No approval, release, or external write was executed/u);
  assert.match(agentExperiencePatch, /selected tool step/u);
  assert.match(agentExperiencePatch, /text=\{SHINRAI_FACTORY_EDITION/u);
  assert.match(agentExperiencePatch, /AGENT_EXECUTION_FAILED/u);
  assert.match(homeAgentRailPatch, /Shinrai Build agent profile/u);
  assert.match(homeAgentRailPatch, /shinrai-genius · Shinrai Build ACP/u);
  assert.match(homeAgentRailPatch, /Built by Shinrai/u);
  assert.match(homeAgentRailPatch, /Research.+Deep Think.+Plan.+Act.+Verify.+Fix/su);
  assert.match(homeAgentRailPatch, /Use bounded Shinrai tools only/u);
  assert.match(codexGradeAgentUiPatch, /SUPPRESSED_AGENT_TEXT_LINES/u);
  assert.match(codexGradeAgentUiPatch, /available_commands_update/u);
  assert.match(codexGradeAgentUiPatch, /Checked: no approval, release, CAD export, or external write was executed/u);
  assert.match(codexGradeAgentUiPatch, /Next action: verify the source file is attached\/indexed, then retry once/u);
  assert.match(codexLikeAgentSurfacePatch, /Shinrai Build stopped safely/u);
  assert.match(codexLikeAgentSurfacePatch, /shinrai-genius · ACP · product-scoped/u);
  assert.match(codexLikeAgentSurfacePatch, /agent: \$\{displayAgentName\(input\.agentId\)\}/u);
  assert.match(codexLikeAgentSurfacePatch, /model: \$\{modelId \?\? 'shinrai-genius'\}/u);
  assert.match(humanReadableMcpCardsPatch, /Drawing reconstruction review/u);
  assert.match(humanReadableMcpCardsPatch, /Factory review MCP/u);
  assert.match(humanReadableMcpCardsPatch, /op-shinrai-tool/u);
  assert.match(humanReadableMcpCardsPatch, /not transport identifiers/u);
  assert.doesNotMatch(humanReadableMcpCardsPatch, /<span className="op-title">\{name\}<\/span>[\s\S]*shinrai_factory_review__reconstruct_drawing_review/u);
  assert.match(proseMcpNameRedactionPatch, /SHINRAI_TOOL_LABELS/u);
  assert.match(proseMcpNameRedactionPatch, /replaceRawShinraiToolNames/u);
  assert.match(proseMcpNameRedactionPatch, /Drawing reconstruction review/u);
  assert.match(proseMcpNameRedactionPatch, /not\.toContain\('shinrai_factory_review__reconstruct_drawing_review'\)/u);
  assert.match(markdownMcpNameRedactionPatch, /SHINRAI_MARKDOWN_REPLACEMENTS/u);
  assert.match(markdownMcpNameRedactionPatch, /normalizeShinraiMarkdownText/u);
  assert.match(markdownMcpNameRedactionPatch, /Drawing reconstruction review/u);
  assert.match(markdownMcpNameRedactionPatch, /not\.toContain\('shinrai_factory_review__reconstruct_drawing_review'\)/u);
  assert.match(productToolLanguagePatch, /SHINRAI_TOOL_IDENTIFIER_PATTERN/u);
  assert.match(productToolLanguagePatch, /Factory drawing-review tool/u);
  assert.match(productToolLanguagePatch, /Factory review tool/u);
  assert.match(productToolLanguagePatch, /through the tool step/u);
  assert.match(displayOnlyErrorPreservationPatch, /if \(!raw\) return input\.message\.trim\(\)/u);
  assert.match(displayOnlyErrorPreservationPatch, /errorCode === 'UPSTREAM_UNAVAILABLE'/u);
  assert.match(thinkingProductLanguagePatch, /normalizeShinraiThinkingText/u);
  assert.match(thinkingProductLanguagePatch, /SHINRAI_THINKING_TOOL_IDENTIFIER_PATTERN/u);
  assert.match(thinkingProductLanguagePatch, /"tool step"/u);
  assert.match(thinkingProductLanguagePatch, /queryByText\(\/\\bMCP\\b\/u\)/u);
  assert.match(readableGenericToolErrorsPatch, /\['read_file', 'Read project file'\]/u);
  assert.match(readableGenericToolErrorsPatch, /Failed tool: Read project file\./u);
  assert.match(readableGenericToolErrorsPatch, /not\.toContain\('read_file'\)/u);
  assert.match(shinraiBuildIconPathPatch, /shinrai-build\.svg/u);
  assert.match(shinraiBuildIconPathPatch, /SHINRAI_ICON_ID_ALIASES/u);
  assert.match(shinraiBuildIconPathPatch, /'grok-build': 'shinrai-build'/u);
  assert.match(shinraiBuildIconPathPatch, /deleted file mode 100644/u);
  assert.match(duplicateRunFailureProsePatch, /isSanitizedAssistantRunFailureContent/u);
  assert.match(duplicateRunFailureProsePatch, /suppressTopLevelFailureProse/u);
  assert.match(acpShellSigtermSuccessPatch, /params\.code === 143/u);
  assert.match(acpShellSigtermSuccessPatch, /acpCleanCompletion: false/u);
  assert.match(duplicateRunFailureProsePatch, /errorCardOwnerId/u);
  assert.doesNotMatch(agentExperiencePatch, /^\+.*Open Design run error diagnostics/mu);
  assert.doesNotMatch(agentExperiencePatch, /^\+.*agent_id:/mu);
});

test("Factory deploy attests active bundled skill source and exact content", () => {
  assert.match(deployScript, /FACTORY_EXPECTED_SKILL_ATTESTATION/u);
  assert.match(deployScript, /contentHash/u);
  assert.match(deployScript, /skill\.source !== expectedSkill\.source/u);
  assert.match(deployScript, /skill\.contentHash !== expectedSkill\.contentHash/u);
  assert.match(deployScript, /This intentionally omits Authorization/u);
});

test("Factory Shinrai provenance stays in presentation chrome and out of payload contracts", () => {
  const patch = readFileSync(
    join(
      repoRoot,
      "deploy",
      "factory-open-design",
      "patches",
      "0019-factory-shinrai-provenance.patch",
    ),
    "utf8",
  );
  const touched = [...patch.matchAll(/^diff --git a\/(\S+) b\/(\S+)$/gmu)]
    .map((match) => match[1]);
  assert.deepEqual(touched, [
    "apps/web/src/components/AssistantMessage.tsx",
    "apps/web/src/components/FileWorkspace.tsx",
    "apps/web/src/components/ShinraiProvenance.tsx",
    "apps/web/src/runtime/shinrai-provenance.ts",
    "apps/web/src/styles/viewer/routines.css",
    "apps/web/tests/runtime/shinrai-provenance.test.ts",
  ]);
  assert.match(patch, /data-shinrai-provenance=/u);
  assert.match(patch, /Built by Shinrai/u);
  assert.match(patch, /fetchProjectFileVersions\(projectId, fileName\)/u);
  assert.match(patch, /version\.source === 'ai'/u);
  assert.match(patch, /Boolean\(file\?\.traceObjectReason\)/u);
  assert.doesNotMatch(patch, /shinraiAgentProducedFileKeys|producedFileKeys/u);
  assert.doesNotMatch(patch, /^diff --git a\/apps\/daemon\//mu);
  assert.doesNotMatch(patch, /^diff --git a\/packages\/contracts\//mu);
  assert.doesNotMatch(patch, /^diff --git a\/apps\/web\/src\/artifacts\//mu);
  assert.doesNotMatch(patch, /message\.content\s*[+]?=/u);
  assert.doesNotMatch(patch, /copyMarkdown\s*=.*Built by Shinrai/u);
});

test("Factory deploy contract excludes retired forgeable 3D concept activation", () => {
  assert.doesNotMatch(deployScript, /shinrai-3d-concept-review/u);
  assert.doesNotMatch(deployScript, /the only Phase 1 geometry action you may offer is `3D concept review`/u);
  for (const skill of ["shinrai-drawing-reconstruction", "shinrai-factory-orchestrator"]) {
    const body = readFileSync(join(repoRoot, "deploy", "factory-open-design", "skills", skill, "SKILL.md"), "utf8");
    assert.doesNotMatch(body, /signer exists|no authorization path in this baseline/u);
    assert.match(body, /isolated Factory signer|isolated browser signer/u);
  }
});

test("Factory Knowledge Vault projection is present and approval-gated", () => {
  const vaultDir = join(repoRoot, "deploy", "factory-open-design", "knowledge-vault");
  const context = readFileSync(join(vaultDir, "context.jsonld"), "utf8");
  const adapter = readFileSync(join(vaultDir, "shinrai_knowledge_vault.py"), "utf8");
  const readme = readFileSync(join(vaultDir, "README.md"), "utf8");
  assert.match(context, /The-Knowledge-Graph-Guys\/vault-ld#path/u);
  assert.match(adapter, /cad_eligible.*approval == "approved"/u);
  assert.match(adapter, /symlinked note is not allowed/u);
  assert.match(adapter, /destination parent is a symlink/u);
  assert.match(readme, /approved notes are eligible for CAD consideration/u);
  assert.match(readme, /no automatic CAD authorization/u);
});

test("Factory deploy requires the mail evidence service to report ready", () => {
  assert.match(deployScript, /http:\/\/127\.0\.0\.1:7460\/ready/u);
  assert.match(deployScript, /payload\.ready !== true/u);
  assert.match(deployScript, /mail intake readiness check timed out/u);
});

test("Factory deploy refreshes both edge hops after dependency replacement", () => {
  assert.match(
    deployScript,
    /factory-llm-proxy\n"\$\{compose\[@\]\}" up -d --build --remove-orphans/u,
  );
  assert.match(
    deployScript,
    /up -d --force-recreate --no-deps \\\n+  factory-open-design-proxy/u,
  );
  assert.match(
    deployScript,
    /up -d --force-recreate --no-deps \\\n+  factory-public-edge/u,
  );
});

test("Factory mail storage uses a stable non-root service identity", () => {
  const mailDockerfile = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "mail-intake", "Dockerfile"),
    "utf8",
  );
  assert.match(mailDockerfile, /addgroup -S -g 1001 shinrai/u);
  assert.match(mailDockerfile, /adduser -S -D -H -u 1001 -G shinrai shinrai/u);
  assert.match(mailDockerfile, /USER shinrai/u);
});

test("Factory ingress and credentials are self-contained under the /factory mount", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const caddy = readFileSync(join(repoRoot, "deploy", "factory-open-design", "Caddyfile"), "utf8");
  const publicCaddy = readFileSync(join(repoRoot, "deploy", "factory-open-design", "ClientCaddyfile"), "utf8");
  const gateway = readFileSync(join(repoRoot, "deploy", "factory-open-design", "auth-gateway", "server.py"), "utf8");

  assert.match(caddy, /forward_auth factory-auth-gateway:7461/u);
  assert.match(caddy, /copy_headers X-Shinrai-Operator/u);
  assert.match(caddy, /@factory_entry_local \{[\s\S]*path \/factory \/factory\/[\s\S]*header Cookie "\*__Secure-shinrai-factory-session=\*"/u);
  assert.match(caddy, /@factory_entry_platform \{[\s\S]*path \/factory \/factory\/[\s\S]*header Cookie "\*__Host-shinrai_factory=\*"/u);

	assert.match(caddy, /@factory_local_auth_routes path \/factory\/login \/factory\/session \/factory\/logout \/factory\/cad-approval/u);
	assert.match(caddy, /@factory_entry path \/factory \/factory\/[\s\S]*redir \* \/factory\/login 302/u);
	assert.match(caddy, /@factory_workspace path \/factory\/\*[\s\S]*redir \* \/factory\/login 302/u);
	assert.match(caddy, /@factory_internal_local path \/factory\/_next\/\* \/factory\/api\/\* \/factory\/artifacts\/\* \/factory\/frames\/\* \/factory\/app-icon\.png \/factory\/agent-icons\/\* \/factory\/remixicon\.woff2/u);
  assert.match(caddy, /handle @factory_internal_local/u);
  assert.match(caddy, /uri strip_prefix \/factory/u);
  assert.match(caddy, /@factory_workspace_local \{[\s\S]*path \/factory\/\*[\s\S]*header Cookie "\*__Secure-shinrai-factory-session=\*"/u);
  assert.doesNotMatch(caddy, /handle_path \/factory\/\*/u);
  assert.doesNotMatch(caddy, /basic_auth/u);
  assert.match(compose, /factory-auth-gateway:/u);
  assert.match(compose, /factory-public-edge:/u);
  assert.match(compose, /ports: \["80:80", "443:443"\]/u);
  assert.match(publicCaddy, /\{\$FACTORY_PUBLIC_HOSTNAME\}/u);
  assert.match(publicCaddy, /reverse_proxy factory-open-design-proxy:7457/u);
  assert.match(compose, /FACTORY_AUTH_OPERATOR_PASSWORD_FILE: \/run\/secrets\/factory\/operator-password/u);
  assert.match(compose, /FACTORY_AUTH_SIGNING_KEY_FILE: \/run\/secrets\/factory\/session-signing-key/u);
  assert.match(compose, /FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE: \/run\/secrets\/factory\/cad-approval-signing-key/u);
  assert.match(compose, /factory-cad-executor:/u);
  assert.match(compose, /cadquery2\.8\.0/u);
  assert.match(caddy, /header_up -Cookie/u);
  assert.doesNotMatch(compose, /core-be|shinrai-net|llm-stack-net/u);
  assert.match(gateway, /__Secure-shinrai-factory-session/u);
  assert.match(gateway, /FACTORY_AUTH_SIGNING_KEY_FILE/u);
  assert.match(gateway, /aria-label="Shinrai, Factory"/u);
  assert.ok(gateway.includes("From drawing to <span>3D CAD.</span>"));
  assert.ok(gateway.includes("Credentials stay in Factory. CAD requires fresh confirmation."));
  assert.ok(gateway.includes("図面から<span>3D CADへ。</span>"));
  assert.doesNotMatch(gateway, /Shinrai Design|Factory edition/u);
  assert.match(deployScript, /Factory login identity must be exactly Shinrai and Factory/u);
  assert.match(deployScript, /Factory login must not expose the retired Shinrai Design name/u);
  assert.doesNotMatch(gateway, /CORE_SESSION|core_session/u);
});

test("Factory corpus is an authenticated read-only product-local mount", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const corpusPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0014-factory-corpus-import.patch"),
    "utf8",
  );
  assert.match(compose, /FACTORY_CORPUS_ROOT: \/factory-corpus/u);
  assert.match(compose, /FACTORY_CORPUS_HOST_ROOT[^\n]+:\/factory-corpus:ro/u);
  assert.match(deployScript, /FACTORY_CORPUS_HOST_ROOT must be a readable non-symlink directory/u);
  assert.match(corpusPatch, /authenticatedActorPrincipal\(req\)/u);
  assert.match(corpusPatch, /O_NOFOLLOW/u);
  assert.match(corpusPatch, /Factory corpus path escaped its configured root/u);
});

test("Factory browser origins admit only standalone and declared umbrella hosts", () => {
  const example = readFileSync(join(repoRoot, "deploy", "factory-open-design", ".env.example"), "utf8");
  assert.match(example, /OPEN_DESIGN_ALLOWED_ORIGINS=https:\/\/factory\.example\.com,https:\/\/shinrai\.example\.com/u);
  assert.match(deployScript, /expected_factory_origins="\$factory_auth_origin"/u);
  assert.match(deployScript, /expected_factory_origins\+=",\$factory_platform_origin"/u);
  assert.match(deployScript, /OPEN_DESIGN_ALLOWED_ORIGINS must contain exactly the standalone and declared platform origins/u);
});

test("Factory CAD follow-ups switch skill before prompt composition and fail closed", () => {
  const routingPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0015-factory-cad-followup-routing.patch"),
    "utf8",
  );
  assert.match(routingPatch, /FACTORY_CAD_AUTO_CONTINUATION_INSTRUCTION/u);
  assert.match(routingPatch, /skillId: factoryTurnSkillId/u);
  assert.match(routingPatch, /FACTORY_PARAMETRIC_CAD_SKILL_ID/u);
  assert.match(routingPatch, /shinrai_factory_review__write_parametric_cad_request exactly once/u);
  assert.match(routingPatch, /never move it into assumptions/u);
  const guidedPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0045-factory-guided-cad-pipeline.patch"),
    "utf8",
  );
  assert.match(guidedPatch, /call shinrai_factory_review__write_parametric_cad_request exactly once/u);
  assert.match(guidedPatch, /Never write \.factory\/cad-request\.json directly/u);
  assert.match(routingPatch, /entry\.name\.startsWith\('\._'\)/u);
});

test("Factory executor uses the tool-capable on-prem vision lane", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const llmProxy = readFileSync(join(repoRoot, "deploy", "factory-open-design", "LlmCaddyfile"), "utf8");
  const grokConfig = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "config.toml"), "utf8");
  const editionPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0001-shinrai-factory-edition.patch"),
    "utf8",
  );

  assert.match(llmProxy, /reverse_proxy factory-llm:8080/u);
  assert.doesNotMatch(llmProxy, /llm-genius|llm-qwen9b/u);
  assert.match(grokConfig, /model = "shinrai-genius"/u);
  assert.match(grokConfig, /context_window = 32768/u);
  assert.match(grokConfig, /max_completion_tokens = 16384/u);
  assert.match(grokConfig, /web_fetch = false/u);
  assert.doesNotMatch(compose, /OPENCODE_/u);
  assert.match(compose, /factory-llm:/u);
  assert.match(compose, /factory-embed:/u);
  assert.match(compose, /factory-rerank:/u);
  assert.match(compose, /factory-gbrain:/u);
  assert.match(compose, /factory-evidence-indexer:/u);
  assert.match(deployScript, /agentModels\?\.\["grok-build"\]/u);
  assert.match(deployScript, /GET app-config HTTP/u);
  assert.match(deployScript, /PUT app-config HTTP/u);
  assert.match(deployScript, /Factory model selection migration failed/u);
  assert.match(deployScript, /0009-factory-model-readiness\.patch/u);
  assert.match(deployScript, /0010-factory-terminal-status\.patch/u);
  assert.match(deployScript, /0011-factory-dependency-security\.patch/u);
  assert.match(deployScript, /0012-factory-genius-cad\.patch/u);
  assert.match(deployScript, /0016-factory-ui-cad-rendering\.patch/u);
  assert.match(deployScript, /0017-factory-direct-artifact-url-routing\.patch/u);
  assert.match(deployScript, /0020-factory-grok-build-only\.patch/u);
  assert.match(deployScript, /0021-factory-agent-experience\.patch/u);
  assert.match(deployScript, /0022-factory-shinrai-error-sanitizer\.patch/u);
  assert.match(deployScript, /0023-factory-home-agent-rail\.patch/u);
  assert.match(deployScript, /0024-factory-codex-grade-agent-ui\.patch/u);
  assert.match(deployScript, /0025-factory-codex-grade-run-card\.patch/u);
  assert.match(deployScript, /0026-factory-codex-like-agent-surface\.patch/u);
  assert.match(deployScript, /0027-factory-acp-control-event-redaction\.patch/u);
  assert.match(deployScript, /0028-factory-human-readable-mcp-cards\.patch/u);
  assert.match(deployScript, /0029-factory-prose-mcp-name-redaction\.patch/u);
  assert.match(deployScript, /0030-factory-markdown-mcp-name-redaction\.patch/u);
  assert.match(deployScript, /0031-factory-product-tool-language\.patch/u);
  assert.match(deployScript, /0032-factory-display-only-error-preservation\.patch/u);
  assert.match(deployScript, /0033-factory-thinking-product-language\.patch/u);
  assert.match(deployScript, /0034-factory-readable-generic-tool-errors\.patch/u);
  assert.match(deployScript, /0035-factory-shinrai-build-icon-path\.patch/u);
  assert.match(deployScript, /0036-factory-suppress-duplicate-run-failure-prose\.patch/u);
  assert.match(deployScript, /0037-factory-acp-shell-sigterm-success\.patch/u);
  assert.match(deployScript, /0038-factory-human-cad-completion\.patch/u);
  assert.match(deployScript, /0039-factory-verified-pass-only\.patch/u);
  assert.match(deployScript, /0040-factory-continuation-status-boundary\.patch/u);
  assert.match(deployScript, /0041-factory-cad-request-artifact-binding\.patch/u);
  assert.match(deployScript, /0042-factory-interactive-cad-viewer\.patch/u);
  assert.match(deployScript, /0043-factory-bilingual-agent-spacing\.patch/u);
  assert.match(deployScript, /0044-factory-visible-text-to-cad-workspace\.patch/u);
  assert.match(deployScript, /0045-factory-guided-cad-pipeline\.patch/u);
  assert.match(deployScript, /0046-factory-semantic-cad-gate\.patch/u);
  assert.match(deployScript, /0047-factory-checkpoint-precedence\.patch/u);
  assert.match(deployScript, /0048-factory-cad-completion-intent\.patch/u);
  assert.match(deployScript, /0049-factory-human-assistant-journey\.patch/u);
  assert.match(deployScript, /0050-factory-cad-definition-and-skill-routing\.patch/u);
  assert.match(deployScript, /0051-factory-trusted-review-completion\.patch/u);
  assert.match(deployScript, /0052-factory-review-routing-and-terminal-checkpoint\.patch/u);
  assert.match(deployScript, /0053-factory-review-snapshot-acceptance-ui\.patch/u);
  assert.match(deployScript, /0054-factory-single-review-writer\.patch/u);
  assert.match(deployScript, /0055-factory-alloy-temper-grammar\.patch/u);
  assert.match(deployScript, /0056-factory-authoritative-cad-ready-ui\.patch/u);
  assert.match(deployScript, /0057-factory-plate-thickness-challenge-alias\.patch/u);
  assert.match(cadCompletionIntentPatch, /currentTurnPrompt \?\? ''/u);
  assert.match(humanAssistantJourneyPatch, /value\.decision === 'accept_unchanged'/u);
  assert.match(humanAssistantJourneyPatch, /FACTORY_REVIEW_NEEDS_RESOLUTION/u);
  assert.match(humanAssistantJourneyPatch, /Looks correct — continue to CAD/u);
  assert.match(humanAssistantJourneyPatch, /void handleSend\(prompt, \[\], \[\]\)/u);
  assert.match(humanAssistantJourneyPatch, /repeat\(4, minmax/u);
  assert.match(cadDefinitionSkillRoutingPatch, /No AI-generated script is executed/u);
  assert.match(cadDefinitionSkillRoutingPatch, /View CAD definition/u);
  assert.match(cadDefinitionSkillRoutingPatch, /skillIds: \['shinrai-parametric-cad'\]/u);
  assert.match(cadDefinitionSkillRoutingPatch, /skillIds: \['shinrai-drawing-reconstruction'\]/u);
  assert.match(trustedReviewCompletionPatch, /sourceFromPreparedIntake/u);
  assert.match(trustedReviewCompletionPatch, /SHINRAI_GENIUS_OUTPUT_INCOMPLETE/u);
  assert.match(
    reviewRoutingTerminalCheckpointPatch,
    /Create the editable non-manufacturing drawing-review checkpoint\. Do not generate STEP or STL in this review run\./u,
  );
  assert.match(reviewRoutingTerminalCheckpointPatch, /factoryTerminalCheckpointFailureCode/u);
  assert.match(reviewRoutingTerminalCheckpointPatch, /run\.errorCode = checkpointFailureCode/u);
  assert.match(
    reviewSnapshotAcceptanceUiPatch,
    /\(\(reviewData && evidenceLedger\) \|\| reviewSnapshot\)/u,
  );
  assert.match(reviewSnapshotAcceptanceUiPatch, /server still owns review acceptance and CAD gates/u);
  assert.match(reviewSnapshotAcceptanceUiPatch, /hidden evidence files are not client-visible/u);
  assert.equal((
    singleReviewWriterPatch.match(/^-.*window\.sessionStorage\.setItem\(`od:auto-send-first/gmu) ?? []
  ).length, 4);
  assert.doesNotMatch(
    singleReviewWriterPatch,
    /^\+.*window\.sessionStorage\.setItem\(`od:auto-send-first/gmu,
  );
  assert.equal((singleReviewWriterPatch.match(/^\+\s+pendingPrompt: null,/gmu) ?? []).length, 2);
  assert.match(singleReviewWriterPatch, /^\+\s+pendingPrompt: '',$/mu);
  assert.match(singleReviewWriterPatch, /^\+\s+request: \{$/mu);
  assert.match(singleReviewWriterPatch, /Buffer\.byteLength\(input\.bodyText, 'utf8'\) > 64 \* 1024/u);
  assert.match(singleReviewWriterPatch, /bounds the operator request by UTF-8 bytes/u);
  assert.match(
    singleReviewWriterPatch,
    /currentConversationBusy \|\| factoryDrawingReviewInFlightRef\.current/u,
  );
  assert.match(singleReviewWriterPatch, /factoryDrawingReviewInFlightRef\.current = true/u);
  assert.match(singleReviewWriterPatch, /factoryDrawingReviewSawBusyRef\.current = true/u);
  assert.match(singleReviewWriterPatch, /if \(factoryDrawingReviewSawBusyRef\.current\)/u);
  assert.match(singleReviewWriterPatch, /\.then\(\(started\) => \{/u);
  assert.match(singleReviewWriterPatch, /if \(started\) return/u);
  assert.match(singleReviewWriterPatch, /\.catch\(\(\) => \{/u);
  assert.match(singleReviewWriterPatch, /factoryDrawingReviewInFlightRef\.current = false/u);
  assert.doesNotMatch(singleReviewWriterPatch, /\.finally\(\(\) => \{/u);
  assert.match(alloyTemperGrammarPatch, /ALUMINUM_ALLOY_TEMPER_PATTERN/u);
  assert.match(alloyTemperGrammarPatch, /ALUMINUM 6061-T6/u);
  assert.match(
    alloyTemperGrammarPatch,
    /DRAFTING_DIMENSION_SHORTHAND_REQUIREMENT_PATTERN\.test\(draftingSource\)/u,
  );
  assert.match(authoritativeCadReadyUiPatch, /!reviewArtifactPresent && !reviewStageReady/u);
  assert.match(authoritativeCadReadyUiPatch, /cadRequestReady \? \(\) => setApprovalOpen\(true\)/u);
  assert.match(authoritativeCadReadyUiPatch, /server-authoritative CAD approval after reload when control files are hidden/u);
  assert.match(authoritativeCadReadyUiPatch, /queryByRole\('button', \{ name: 'View CAD definition' \}\)/u);
  assert.match(plateThicknessChallengeAliasPatch, /geometryKind === 'sketch_extrude_v2'/u);
  assert.match(plateThicknessChallengeAliasPatch, /extrusionAliases\.size > 1/u);
  assert.match(plateThicknessChallengeAliasPatch, /dimensions\.set\('depth', thickness\)/u);
  assert.match(plateThicknessChallengeAliasPatch, /canonicalizes accepted plate thickness grammar to extrusion depth/u);
  assert.match(plateThicknessChallengeAliasPatch, /exactly one of dim\\\(depth\\\) or dim\\\(thickness\\\)/u);
  assert.match(trustedReviewCompletionPatch, /drainExitedChildProcessGroup/u);
  assert.match(deployScript, /Prepare 3D CAD request/u);
  assert.match(deployScript, /Drawing to source-verified 3D CAD/u);
  assert.match(deployScript, /Start guided CAD pipeline/u);
  assert.match(deployScript, /docker run --rm --network none --read-only/u);
  assert.match(deployScript, /validation\["mode"\] == "read_only_step_round_trip"/u);
  assert.match(deployScript, /Shinrai CAD 0\.3\.9 isolated STEP round-trip: PASS/u);
  assert.match(deployScript, /Source-verified and kernel-verified CAD draft/u);
  assert.match(deployScript, /Drawing to source-verified 3D CAD/u);
  assert.match(humanCadCompletionPatch, /Human-authorized · manufacturing export blocked/u);
  assert.match(humanCadCompletionPatch, /defaultExpanded=\{runSucceeded\}/u);
  assert.match(verifiedPassOnlyPatch, /name: 'factory_auto_continuation'/u);
  assert.match(verifiedPassOnlyPatch, /eventsAfterFactoryAutoContinuation/u);
  assert.match(verifiedPassOnlyPatch, /const toolUseCount = toolUses\.length > 0 \? toolUses\.length : opaqueToolCallCount/u);
  assert.match(continuationStatusBoundaryPatch, /type: 'status'/u);
  assert.match(continuationStatusBoundaryPatch, /label: 'factory_auto_continuation'/u);
  assert.match(continuationStatusBoundaryPatch, /event\?\.kind === "status"/u);
  assert.match(checkpointPrecedencePatch, /hasAuthoritativeCheckpoint \? checkpointMissing : stoppedWithoutExecution/u);
  assert.match(cadRequestArtifactBindingPatch, /verificationCurrent/u);
  assert.match(cadRequestArtifactBindingPatch, /requestSha256 === challenge\.requestSha256/u);
  assert.match(interactiveCadViewerPatch, /data-shinrai-cad-viewer="interactive"/u);
  assert.match(interactiveCadViewerPatch, /three\/addons\/controls\/OrbitControls\.js/u);
  assert.match(interactiveCadViewerPatch, /04-cad\/model\.stl/u);
  assert.match(bilingualAgentSpacingPatch, /trimBoundary: false/u);
  assert.match(bilingualAgentSpacingPatch, /日本語の応答も自然です/u);
  assert.match(visibleTextToCadWorkspacePatch, /Prepare 3D CAD request/u);
  assert.match(visibleTextToCadWorkspacePatch, /Review & generate 3D CAD draft/u);
  assert.match(visibleTextToCadWorkspacePatch, /CAD request polygon must be simple and non-self-intersecting/u);
  assert.match(guidedCadPipelinePatch, /workflowHeader\?: ReactNode/u);
  assert.match(guidedCadPipelinePatch, /chat-workflow-header/u);
  assert.match(guidedCadPipelinePatch, /\/api\/factory\/intake\/workspace-project/u);
  assert.match(guidedCadPipelinePatch, /od:auto-send-first:/u);
  assert.match(guidedCadPipelinePatch, /Drawing to verified 3D CAD/u);
  assert.match(guidedCadPipelinePatch, /Review drawing with Shinrai Build/u);
  assert.match(guidedCadPipelinePatch, /messageId\.startsWith\('upload-'\)[\s\S]*\? 'upload'/u);
  assert.match(guidedCadPipelinePatch, /FactoryCadViewer\.test\.ts/u);
  assert.match(guidedCadPipelinePatch, /ChatPane\.conversation-title\.test\.tsx/u);
  assert.match(semanticCadGatePatch, /Review and confirm source evidence/u);
  assert.match(semanticCadGatePatch, /Source \+ kernel verified/u);
  assert.match(
    semanticCadGatePatch,
    /CAD artifacts are blocked until the current source and kernel verification both pass/u,
  );
  assert.match(semanticCadGatePatch, /FACTORY_CAD_ARTIFACT_BLOCKED/u);
  assert.match(semanticCadGatePatch, /FACTORY_CAD_ARTIFACT_PROTECTED/u);
  assert.match(semanticCadGatePatch, /FACTORY_CAD_ARTIFACT_PATH_INVALID/u);
  assert.match(semanticCadGatePatch, /classifyFactoryCadProjectPath/u);
  assert.match(semanticCadGatePatch, /isFactoryCadProtectedArtifactPath/u);
  assert.match(semanticCadGatePatch, /assertFactoryCadGenericMutationAllowed/u);
  assert.match(semanticCadGatePatch, /genericSearchProjectFiles/u);
  assert.match(semanticCadGatePatch, /genericWriteProjectFile/u);
  assert.match(semanticCadGatePatch, /genericRenameProjectFile/u);
  assert.match(semanticCadGatePatch, /genericDeleteProjectFile/u);
  assert.match(semanticCadGatePatch, /genericDeleteProjectFolder/u);
  assert.match(semanticCadGatePatch, /verificationAuthenticator/u);
  assert.match(semanticCadGatePatch, /timingSafeEqual/u);
  assert.match(semanticCadGatePatch, /integrityAuthenticatorSha256/u);
  assert.match(semanticCadGatePatch, /FACTORY_CAD_ARTIFACT_HMAC_KEY_FD/u);
  assert.match(semanticCadGatePatch, /factory-cad-integrity-bootstrap\.ts/u);
  assert.match(semanticCadGatePatch, /takeFactoryCadArtifactIntegritySecret/u);
  assert.match(semanticCadGatePatch, /delete process\.env\[KEY_FD_ENV\]/u);
  assert.doesNotMatch(semanticCadGatePatch, /consumeFactoryCadArtifactIntegritySecretFromEnv/u);
  assert.match(semanticCadGatePatch, /readSync\(REQUIRED_KEY_FD/u);
  assert.match(semanticCadGatePatch, /closeSync\(REQUIRED_KEY_FD\)/u);
  assert.match(semanticCadGatePatch, /artifactIntegritySecret: Buffer/u);
  assert.match(semanticCadGatePatch, /must be distinct from executor authentication/u);
  assert.match(semanticCadGatePatch, /scrubs every key\/path custody variable before server or agent modules/u);
  assert.match(semanticCadGatePatch, /executor-token collisions in raw, hex, and base64 form/u);
  assert.doesNotMatch(semanticCadGatePatch, /createHmac\([^\n]+executorToken/u);
  assert.match(semanticCadGatePatch, /createFileSystemFactoryCadArtifactStore/u);
  assert.match(semanticCadGatePatch, /artifactStoreProjectKey/u);
  assert.match(semanticCadGatePatch, /writeExclusiveSynced/u);
  assert.match(semanticCadGatePatch, /readProtectedRegularFile/u);
  assert.match(semanticCadGatePatch, /O_NOFOLLOW/u);
  assert.match(semanticCadGatePatch, /metadata\.nlink !== 1/u);
  assert.match(semanticCadGatePatch, /current\.json/u);
  assert.match(semanticCadGatePatch, /factory-cad-artifacts/u);
  assert.match(semanticCadGatePatch, /protected-external-snapshot/u);
  assert.match(semanticCadGatePatch, /FACTORY_CAD_GENERIC_EXPORT_DISABLED/u);
  assert.match(semanticCadGatePatch, /FACTORY_CAD_ARTIFACT_NOT_FOUND/u);
  assert.match(semanticCadGatePatch, /quarantineLegacyFactoryCadDirectories/u);
  assert.match(semanticCadGatePatch, /legacy_project_cad_quarantined_non_serving/u);
  assert.match(semanticCadGatePatch, /genericListMessages/u);
  assert.match(semanticCadGatePatch, /scrubFactoryCadReferenceList/u);
  assert.match(semanticCadGatePatch, /kernelVerificationCurrent/u);
  assert.match(semanticCadGatePatch, /FactoryCadSourceGate\.ts/u);
  assert.equal(textToCadProvenance.version, "0.3.9");
  assert.equal(textToCadProvenance.source_commit, "fdbb4b4fb62d95ae298cfe9a46fdc7092bdaf423");
  assert.equal(textToCadProvenance.license, "MIT");
  assert.equal(textToCadProvenance.product_identity, "Shinrai CAD");
  assert.ok(textToCadProvenance.excluded.includes("model-authored Python execution"));
  assert.match(cadRequestArtifactBindingPatch, /hides stale CAD completion and requires fresh approval/u);
  assert.match(deployScript, /verify_factory_compiled_agent_ui\(\)/u);
  assert.match(deployScript, /SHINRAI_FACTORY_ALLOW_UPSTREAM_CACHE:-0/u);
  assert.match(deployScript, /upstream_cache_args=\(--no-cache\)/u);
  assert.match(deployScript, /verify_factory_compiled_agent_ui image "\$UPSTREAM_IMAGE"/u);
  assert.match(deployScript, /verify_factory_compiled_agent_ui container shinrai-factory-open-design/u);
  assert.match(deployScript, /shinrai-work-trace/u);
  assert.match(deployScript, /shinrai-work-trace-head/u);
  assert.match(deployScript, /run-error__shinrai-receipt/u);
  assert.match(deployScript, /Diagnostic packet/u);
  assert.match(deployScript, /Shinrai Build tool output failed/u);
  assert.match(deployScript, /Drawing reconstruction review/u);
  assert.match(deployScript, /op-shinrai-tool/u);
  assert.match(deployScript, /shinrai-build\.svg/u);
  assert.match(deployScript, /test ! -e "\$root\/agent-icons\/grok-build\.svg"/u);
  assert.doesNotMatch(deployScript, /qwen35-9b-vision/u);
  assert.match(editionPatch, /model\.id === 'shinrai\/shinrai-genius'/u);
  assert.match(editionPatch, /model: 'shinrai\/shinrai-genius'/u);
  assert.match(editionPatch, /SHINRAI Engineering/u);
  assert.doesNotMatch(editionPatch, /qwen35-9b-vision/u);
});

test("Factory direct artifact URLs retain the Factory mount outside fetch", () => {
  const routingPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0017-factory-direct-artifact-url-routing.patch"),
    "utf8",
  );
  assert.match(routingPatch, /import \{ factoryApiPath \} from '\.\.\/factory-edition';/u);
  assert.match(routingPatch, /return factoryApiPath\(`\/api\/projects\/\$\{encodeURIComponent\(projectId\)\}\/raw\/\$\{safePath\}`\);/u);
});

test("Factory keeps the attested iSWA runtime and exposes the private genius to the bounded runner", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const grokConfig = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "config.toml"), "utf8");
  assert.match(compose, /-c 32768 -np 20 --cont-batching --kv-unified/u);
  assert.doesNotMatch(compose, /--swa-full/u);
  assert.match(compose, /-ctk turbo4 -ctv turbo4/u);
  assert.match(compose, /--chat-template-file \$\{FACTORY_GENIUS_CHAT_TEMPLATE_PATH/u);
  assert.match(compose, /--cache-reuse 256/u);
  assert.match(compose, /--temp 1\.0 --top-p 0\.95 --top-k 64/u);
  assert.match(compose, /--image-max-tokens 1120/u);
  assert.match(compose, /--offline --no-ui/u);
  assert.doesNotMatch(compose, /--no-cache-idle-slots/u);
  assert.match(compose, /FACTORY_GENIUS_URL: http:\/\/factory-llm-proxy:8080\/v1/u);
  assert.match(compose, /SHINRAI_FACTORY_MODEL_ARTIFACT_DIGEST: \$\{SHINRAI_FACTORY_MODEL_ARTIFACT_DIGEST:\?set immutable Factory model artifact digest\}/u);
  assert.match(grokConfig, /stream_tool_calls = true/u);
  assert.match(deployScript, /Grok Build managed configuration differs/u);
});

test("Factory has mutually exclusive standalone and umbrella model topologies", () => {
  const envExample = readFileSync(join(repoRoot, "deploy", "factory-open-design", ".env.example"), "utf8");
  assert.match(envExample, /^FACTORY_MODEL_TOPOLOGY=standalone$/mu);
  assert.doesNotMatch(envExample, /FACTORY_ALLOW_SHARED_GPU_CORESIDENCY/u);
  assert.match(deployScript, /FACTORY_MODEL_TOPOLOGY must be standalone or umbrella/u);
  assert.match(deployScript, /shared model service \$shared is running/u);
  assert.match(deployScript, /umbrella model service is not healthy/u);
  assert.match(
    deployScript,
    /SHINRAI_WS_ROOT="\$REPO" "\$REPO\/ops\/ws-llm-switch\.sh" product/u,
  );
  assert.match(umbrellaCompose, /name: llm-stack-net/u);
  assert.match(umbrellaCompose, /http:\/\/llm-genius:8080/u);
  assert.match(umbrellaCompose, /http:\/\/llm-embed:8080/u);
  assert.match(umbrellaCompose, /http:\/\/llm-rerank:8080/u);
  assert.equal(
    (umbrellaCompose.match(/command: \["caddy", "reverse-proxy"/gu) || []).length,
    3,
    "each umbrella bridge must invoke Caddy explicitly because the image has no entrypoint",
  );
  assert.equal(
    (umbrellaCompose.match(/cap_add: \[NET_BIND_SERVICE\]/gu) || []).length,
    3,
    "each bridge must admit only the file capability required to execute the official Caddy binary",
  );
  assert.match(umbrellaCompose, /deploy: !reset \{\}/u);
  assert.match(umbrellaCompose, /volumes: !reset \[\]/u);
});

test("Factory agent starts without runtime internet fetches", () => {
  const dockerfile = readFileSync(join(repoRoot, "deploy", "factory-open-design", "Dockerfile.runtime"), "utf8");
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const config = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "config.toml"), "utf8");
  const requirements = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "requirements.toml"), "utf8");
  const sourceRevision = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "SOURCE_REVISION"), "utf8").trim();
  const entrypoint = readFileSync(join(repoRoot, "deploy", "factory-open-design", "grok", "entrypoint.sh"), "utf8");
  assert.match(dockerfile, /apk add --no-cache ripgrep/u);
  assert.match(dockerfile, /FROM \$\{GROK_BUILD_RUST_IMAGE\} AS grok-build/u);
  assert.match(dockerfile, /GROK_BUILD_RUST_IMAGE=docker\.io\/library\/rust:1\.92-alpine3\.21/u);
  assert.match(compose, /GROK_BUILD_RUST_IMAGE: docker\.io\/library\/rust:1\.92-alpine3\.21/u);
  assert.match(dockerfile, /GROK_BUILD_REF=8adf9013a0929e5c7f1d4e849492d2387837a28d/u);
  assert.match(compose, /GROK_BUILD_REF: 8adf9013a0929e5c7f1d4e849492d2387837a28d/u);
  assert.match(dockerfile, /git -C \/src fetch --depth 1 origin "\$GROK_BUILD_REF"/u);
  assert.match(dockerfile, /git -C \/src checkout --detach FETCH_HEAD/u);
  assert.match(dockerfile, /apk add --no-cache build-base cmake git/u);
  assert.match(dockerfile, /CFLAGS=-D__EMSCRIPTEN__ cargo build --locked --release -p xai-grok-pager-bin/u);
  assert.match(dockerfile, /COPY --from=grok-build .*xai-grok-pager \/usr\/local\/bin\/grok/u);
  assert.match(dockerfile, /shinrai-factory-grok-entrypoint/u);
  assert.doesNotMatch(dockerfile, /opencode-ai|OPENCODE_VERSION/u);
  assert.doesNotMatch(compose, /OPENCODE_/u);
  assert.match(compose, /GROK_TELEMETRY_ENABLED: "false"/u);
  assert.match(compose, /GROK_FEEDBACK_ENABLED: "false"/u);
  assert.equal(sourceRevision, "8adf9013a0929e5c7f1d4e849492d2387837a28d");
  assert.match(config, /default = "shinrai-genius"/u);
  assert.match(config, /allowed_models = \["shinrai-genius"\]/u);
  assert.match(config, /session_summary = "shinrai-genius"/u);
  assert.match(config, /image_description = "shinrai-genius"/u);
  assert.match(config, /prompt_suggestion = "shinrai-genius"/u);
  assert.match(config, /base_url = "http:\/\/factory-llm-proxy:8080\/v1"/u);
  assert.doesNotMatch(config, /remote_fetch/u);
  assert.match(requirements, /remote_fetch = false/u);
  assert.match(config, /telemetry = false/u);
  assert.match(config, /feedback = false/u);
  assert.match(config, /general-purpose = false/u);
  assert.match(config, /evidence-auditor/u);
  assert.match(config, /geometry-skeptic/u);
  assert.match(entrypoint, /cp \/usr\/share\/shinrai-factory-grok\/config\.toml "\$GROK_HOME\/config\.toml"/u);
  assert.match(entrypoint, /cp \/usr\/share\/shinrai-factory-grok\/requirements\.toml "\$GROK_HOME\/requirements\.toml"/u);
  assert.match(deployScript, /GROK_BUILD_REF="8adf9013a0929e5c7f1d4e849492d2387837a28d"/u);
  assert.match(deployScript, /grok agent --help/u);
  assert.match(deployScript, /grok-build\|shinrai-genius/u);
  assert.match(deployScript, /retired OpenCode executable remains/u);
  assert.match(deployScript, /retired OpenCode configuration remains/u);
  assert.doesNotMatch(deployScript, /OPENCODE_VERSION|installed_opencode|opencode models/u);
});

test("Factory CAD artifact integrity uses an independent root-only FD handoff", () => {
  const appBlock = factoryCompose.slice(
    factoryCompose.indexOf("\n  factory-open-design:") + 1,
    factoryCompose.indexOf("\n  factory-auth-gateway:"),
  );
  const executorBlock = factoryCompose.slice(
    factoryCompose.indexOf("\n  factory-cad-executor:") + 1,
    factoryCompose.indexOf("\n  factory-open-design-proxy:"),
  );
  const authBlock = factoryCompose.slice(
    factoryCompose.indexOf("\n  factory-auth-gateway:") + 1,
    factoryCompose.indexOf("\n  factory-platform-edge:"),
  );
  const environmentBlock = appBlock.slice(appBlock.indexOf("    environment:"), appBlock.indexOf("    volumes:"));
  assert.match(factoryEnvExample, /FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=\/var\/lib\/shinrai\/secrets\/factory\/cad-artifact-hmac-key/u);
  assert.match(appBlock, /FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE[^\n]+:\/run\/secrets\/shinrai-factory\/cad-artifact-hmac-key:ro/u);
  assert.equal(factoryCompose.split("\n").filter((line) => line.includes("FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE")).length, 1);
  assert.doesNotMatch(environmentBlock, /FACTORY_CAD_ARTIFACT_HMAC_KEY|NODE_OPTIONS/u);
  assert.doesNotMatch(executorBlock, /FACTORY_CAD_ARTIFACT_HMAC_KEY/u);
  assert.doesNotMatch(authBlock, /FACTORY_CAD_ARTIFACT_HMAC_KEY/u);
  assert.match(appBlock, /cap_drop: \[ALL\][\s\S]*cap_add: \[SETGID, SETUID\]/u);
  assert.match(appBlock, /healthcheck:[\s\S]*test: \["CMD-SHELL", "unset NODE_OPTIONS FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE FACTORY_CAD_ARTIFACT_HMAC_KEY_FD FACTORY_CAD_ARTIFACT_HMAC_KEY; exec su-exec 1001:1001 node/u);

  assert.match(runtimeDockerfile, /apk add --no-cache ripgrep su-exec/u);
  assert.match(runtimeDockerfile, /USER root\s+ENTRYPOINT \["\/sbin\/tini", "--", "\/usr\/local\/bin\/shinrai-factory-grok-entrypoint"\]/u);
  assert.match(grokEntrypoint, /stat -c %u[\s\S]*stat -c %g[\s\S]*stat -c %a[\s\S]*stat -c %s[\s\S]*stat -c %h/u);
  assert.match(grokEntrypoint, /exec 3<"\$artifact_key_file"/u);
  assert.match(grokEntrypoint, /su-exec 1001:1001 "\$0" --prepare-shinrai-grok-home/u);
  assert.match(grokEntrypoint, /FACTORY_CAD_ARTIFACT_HMAC_KEY_FD=3/u);
  assert.match(grokEntrypoint, /artifact_key_file="\/run\/secrets\/shinrai-factory\/cad-artifact-hmac-key"/u);
  assert.match(grokEntrypoint, /if \[ "\$\{NODE_OPTIONS\+x\}" = x \][\s\S]*unset NODE_OPTIONS[\s\S]*rejects inherited NODE_OPTIONS before authority handoff/u);
  assert.match(grokEntrypoint, /rejects configured CAD authority custody variables/u);
  assert.match(grokEntrypoint, /exec su-exec 1001:1001 node --max-old-space-size=768 --import \/app\/apps\/daemon\/dist\/factory-cad-integrity-bootstrap\.js apps\/daemon\/dist\/cli\.js --no-open/u);
  assert.ok(grokEntrypoint.indexOf("--prepare-shinrai-grok-home") < grokEntrypoint.indexOf('exec 3<"$artifact_key_file"'));
  assert.ok(grokEntrypoint.indexOf('exec 3<"$artifact_key_file"') < grokEntrypoint.indexOf("node --max-old-space-size=768 --import /app/apps/daemon/dist/factory-cad-integrity-bootstrap.js"));
  assert.doesNotMatch(grokEntrypoint.slice(grokEntrypoint.indexOf('exec 3<"$artifact_key_file"')), /"\$0"|"\$@"/u);
  assert.match(runtimeDockerfile, /verify-process-chain\.mjs/u);
  assert.match(runtimeDockerfile, /test -f \/app\/apps\/daemon\/dist\/factory-cad-integrity-bootstrap\.js/u);
  assert.match(deployScript, /PID 1 must remain the tini signal reaper/u);
  assert.match(deployScript, /readFileSync\(`\/proc\/\$\{entry\.name\}\/cmdline`\)/u);
  assert.match(deployScript, /docker exec -i -u 1001:1001 shinrai-factory-open-design/u);
  assert.match(deployScript, /argv\.length !== expected\.length/u);
  assert.match(deployScript, /readlinkSync\(`\/proc\/\$\{entry\.name\}\/exe`\) !== process\.execPath/u);
  assert.doesNotMatch(deployScript, /\/proc\/\[0-9\]\*\/comm/u);
  assert.match(deployScript, /Factory daemon did not permanently drop to uid\/gid 1001/u);
  assert.match(deployScript, /retained the CAD artifact-integrity key descriptor/u);
  assert.match(deployScript, /retained CAD artifact-integrity key configuration after preload consumption/u);
  assert.match(deployScript, /must not reuse a CAD executor or verifier token/u);
  assert.match(deployScript, /Factory daemon is not the direct tini child after same-PID preload handoff/u);
  assert.match(deployScript, /must not expose CAD custody or Node preload variables/u);
  assert.match(deployScript, /Factory healthcheck must scrub all CAD custody variables/u);
  assert.match(deployScript, /factory_app_exec\(\)[\s\S]*docker exec -u 1001:1001 shinrai-factory-open-design[\s\S]*env -u NODE_OPTIONS[\s\S]*-u FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE/u);
  assert.match(deployScript, /findmnt -n -o FSTYPE -T "\$path"/u);
  assert.match(deployScript, /must remain on WSL ext4/u);
  assert.match(deployScript, /CapEff:[\s\S]*NoNewPrivs:/u);
  assert.match(deployScript, /retained Linux capabilities or lacks no-new-privileges/u);
  assert.match(deployScript, /NODE_OPTIONS=--require=\/must-not-load-before-fd3\.cjs/u);
  assert.match(deployScript, /hostile NODE_OPTIONS executed before the Factory entrypoint rejected it/u);
  assert.match(deployScript, /verify_factory_cad_preload_in_disposable_container/u);
  assert.match(deployScript, /consumed CAD authority remains reachable through an open descriptor/u);
  assert.doesNotMatch(deployScript, /assert\.throws\(\(\) => fstatSync\(3\)\)/u);
  assert.doesNotMatch(deployScript, /Drawing to verified 3D CAD/u);
  assert.equal((deployScript.match(/Drawing to source-verified 3D CAD/gu) || []).length, 2);
  assert.match(deployScript, /printf '%s\\n' "\$result" >&2[\s\S]*disposable Factory CAD preload did not consume/u);
  assert.match(deployScript, /--network none --read-only --tmpfs \/tmp --cap-drop ALL[\s\S]*--cap-add SETUID --cap-add SETGID/u);
  assert.match(deployScript, /for mode in raw hex base64/u);
  assert.match(deployScript, /od -An -v -tx1/u);
  assert.match(deployScript, /must be distinct from executor authentication/u);
  assert.doesNotMatch(deployScript, /case "\$name" in su-exec\|/u);
  assert.doesNotMatch(
    deployScript,
    /docker exec shinrai-factory-open-design (?!cat \/proc\/1\/comm|sh -c|awk '|\\\n\s*env -u NODE_OPTIONS)/u,
    "non-custody Factory app probes must run as uid/gid 1001",
  );
});

test("Factory drawing review layers bounded MCP, ACP, and outer run watchdogs", () => {
  const mcpTimeout = grokConfig.match(
    /tool_timeouts = \{ reconstruct_drawing_review = ([0-9]+), write_parametric_cad_request = 30 \}/u,
  );
  const acpTimeout = factoryCompose.match(
    /OD_ACP_STAGE_TIMEOUT_MS: "([0-9]+)"/u,
  );
  const outerTimeout = factoryCompose.match(
    /OD_CHAT_RUN_INACTIVITY_TIMEOUT_MS: "([0-9]+)"/u,
  );
  assert.ok(mcpTimeout, "drawing-review MCP timeout must remain explicit");
  assert.ok(acpTimeout, "Factory ACP response timeout must remain explicit");
  assert.ok(outerTimeout, "Factory daemon inactivity timeout must remain explicit");
  const mcpTimeoutMs = Number(mcpTimeout[1]) * 1000;
  const acpTimeoutMs = Number(acpTimeout[1]);
  const outerTimeoutMs = Number(outerTimeout[1]);
  assert.equal(mcpTimeoutMs, 900_000);
  assert.ok(acpTimeoutMs > mcpTimeoutMs);
  assert.ok(outerTimeoutMs > acpTimeoutMs);
  assert.ok(outerTimeoutMs <= 30 * 60 * 1000);
});

test("Factory runtime distributes audited design-engine and Grok Build notices", () => {
  assert.match(runtimeDockerfile, /grok-build-LICENSE/u);
  assert.match(runtimeDockerfile, /grok-build-THIRD-PARTY-NOTICES/u);
  assert.match(runtimeDockerfile, /grok-build-third-party-NOTICE/u);
  assert.match(runtimeDockerfile, /shinrai-factory-design\/design-engine-LICENSE/u);
});

test("Factory uses the same unlimited-reasoning artifact contract as every edition", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const envExample = readFileSync(join(repoRoot, "deploy", "factory-open-design", ".env.example"), "utf8");
  assert.match(compose, /--reasoning-budget -1/u);
  assert.doesNotMatch(envExample, /^FACTORY_GENIUS_REASONING_BUDGET=/mu);
  assert.doesNotMatch(deployScript, /factory_genius_reasoning_budget/u);
  assert.match(envExample, /^FACTORY_GENIUS_ARTIFACT_DIGEST=317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000$/mu);
});

test("Drawing reconstruction keeps vision and skill reads inside trusted roots", () => {
  const drawingSkill = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "skills", "shinrai-drawing-reconstruction", "SKILL.md"),
    "utf8",
  );
  const reconstructionRunner = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "skills", "shinrai-drawing-reconstruction", "assets", "reconstruct-review.mjs"),
    "utf8",
  );

  assert.match(drawingSkill, /shinrai_factory_review__reconstruct_drawing_review/u);
  assert.match(drawingSkill, /complete ordered page set to the private SHINRAI Factory genius/u);
  assert.match(drawingSkill, /Do not read `template\.html`, `render-review\.mjs`, or `references\/checklist\.md`/u);
  assert.match(drawingSkill, /successful MCP result as the terminal tool call/u);
  assert.match(drawingSkill, /shinrai_factory_review__reconstruct_drawing_review/u);
  assert.match(drawingSkill, /900-second limit/u);
  assert.match(drawingSkill, /Do not run shell commands/u);
  assert.match(drawingSkill, /retry the same typed operation once with the identical arguments/u);
  assert.match(drawingSkill, /legacy multi-turn actions defeat the Factory genius latency boundary/u);
  assert.match(drawingSkill, /Do not read, inspect, list, grep, chmod, rerasterize, rewrite/u);
  assert.match(drawingSkill, /`metadata` must be an array of strings, never an object/u);
  assert.match(drawingSkill, /Never probe or read `\.od-skills`, `\/app\/\.od-skills`/u);
  assert.match(reconstructionRunner, /DEFAULT_ANALYSIS_TOKENS = 32_768/u);
  assert.match(reconstructionRunner, /MAX_ANALYSIS_TOKENS = 32_768/u);
  assert.match(reconstructionRunner, /DEFAULT_REASONING_TOKENS = 8_192/u);
  assert.match(reconstructionRunner, /thinking_budget_tokens: reasoningTokens/u);
  assert.match(reconstructionRunner, /choice\?\.message\?\.content/u);
  assert.match(reconstructionRunner, /finish_reason === "length"/u);
  assert.doesNotMatch(reconstructionRunner, /reasoning_content/u);
});

test("Parametric CAD uses the exact bounded request-writer MCP", () => {
  const cadSkill = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "skills", "shinrai-parametric-cad", "SKILL.md"),
    "utf8",
  );
  assert.match(cadSkill, /shinrai_factory_review__write_parametric_cad_request/u);
  assert.match(cadSkill, /"mode":"compile_accepted_review"/u);
  assert.match(cadSkill, /Do not transcribe reviewed dimensions, hole IDs, coverage rows/u);
  assert.match(cadSkill, /Do not retry with a hand-authored\s+payload/u);
  assert.match(cadSkill, /do not pass a path\s+or filename to the MCP\./iu);
  assert.match(cadSkill, /successful MCP result as the terminal tool call/iu);
  assert.match(cadSkill, /Do not use a generic write tool/u);
});

test("Factory deploy initializes and verifies the exact pin before reconstruction tests", () => {
  const submoduleInit = deployScript.indexOf(
    'git -C "$REPO" submodule update --init --depth 1 projects/Factory',
  );
  const pinVerification = deployScript.indexOf(
    '[[ "$actual_sha" == "$EXPECTED_SHA" ]]',
    submoduleInit,
  );
  const contractTest = deployScript.indexOf(
    'node --test "$REPO/deploy/factory-open-design/tests/deploy-contract.test.mjs"',
  );
  assert.ok(submoduleInit >= 0, "Factory submodule initialization is missing");
  assert.ok(pinVerification > submoduleInit, "Factory pin verification must follow initialization");
  assert.ok(contractTest > pinVerification, "reconstruction tests must follow exact-pin verification");
});

test("Factory edition patches reconstruct a structurally valid mail route boundary", () => {
  const temporary = mkdtempSync(join(tmpdir(), "shinrai-factory-reconstruction-"));
  const reconstruction = join(temporary, "source");
  try {
    execFileSync(
      "git",
      [
        "clone",
        "--quiet",
        "--shared",
        "--no-checkout",
        join(repoRoot, "projects", "Factory"),
        reconstruction,
      ],
    );
    execFileSync(
      "git",
      ["-C", reconstruction, "checkout", "--quiet", "--detach", factoryPin],
    );
    for (const patchName of editionPatches) {
      const patchPath = join(
        repoRoot,
        "deploy",
        "factory-open-design",
        "patches",
        patchName,
      );
      const compatibilityArgs = ["0011-factory-dependency-security.patch", "0012-factory-genius-cad.patch", "0014-factory-corpus-import.patch", "0015-factory-cad-followup-routing.patch", "0019-factory-shinrai-provenance.patch", "0020-factory-grok-build-only.patch", "0021-factory-agent-experience.patch", "0022-factory-shinrai-error-sanitizer.patch", "0023-factory-home-agent-rail.patch", "0024-factory-codex-grade-agent-ui.patch", "0026-factory-codex-like-agent-surface.patch", "0027-factory-acp-control-event-redaction.patch", "0028-factory-human-readable-mcp-cards.patch", "0029-factory-prose-mcp-name-redaction.patch", "0030-factory-markdown-mcp-name-redaction.patch", "0031-factory-product-tool-language.patch", "0032-factory-display-only-error-preservation.patch", "0033-factory-thinking-product-language.patch", "0034-factory-readable-generic-tool-errors.patch", "0035-factory-shinrai-build-icon-path.patch", "0036-factory-suppress-duplicate-run-failure-prose.patch", "0037-factory-acp-shell-sigterm-success.patch", "0038-factory-human-cad-completion.patch", "0039-factory-verified-pass-only.patch", "0040-factory-continuation-status-boundary.patch", "0041-factory-cad-request-artifact-binding.patch", "0042-factory-interactive-cad-viewer.patch", "0043-factory-bilingual-agent-spacing.patch", "0044-factory-visible-text-to-cad-workspace.patch", "0045-factory-guided-cad-pipeline.patch", "0046-factory-semantic-cad-gate.patch", "0047-factory-checkpoint-precedence.patch", "0048-factory-cad-completion-intent.patch", "0049-factory-human-assistant-journey.patch", "0050-factory-cad-definition-and-skill-routing.patch", "0051-factory-trusted-review-completion.patch", "0052-factory-review-routing-and-terminal-checkpoint.patch", "0053-factory-review-snapshot-acceptance-ui.patch", "0054-factory-single-review-writer.patch", "0055-factory-alloy-temper-grammar.patch", "0056-factory-authoritative-cad-ready-ui.patch", "0057-factory-plate-thickness-challenge-alias.patch"].includes(patchName)
        ? []
        : ["--unidiff-zero", "--recount"];
      execFileSync(
        "git",
        [
          "-C",
          reconstruction,
          "apply",
          "--check",
          ...compatibilityArgs,
          patchPath,
        ],
      );
      execFileSync(
        "git",
        [
          "-C",
          reconstruction,
          "apply",
          ...compatibilityArgs,
          "--whitespace=error-all",
          patchPath,
        ],
      );
    }

    const server = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "server.ts"),
      "utf8",
    );
    const factoryExecution = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "factory-execution.ts"),
      "utf8",
    );
    assert.match(
      factoryExecution,
      /Create the editable non-manufacturing drawing-review checkpoint\. Do not generate STEP or STL in this review run\./u,
      "canonical review-only preparation must take precedence over broad CAD wording",
    );
    const terminalCheckpointFailure = server.indexOf(
      "const checkpointFailureCode = factoryTerminalCheckpointFailureCode({",
    );
    const reviewMaterialization = server.indexOf(
      "const materialization = await materializeFactoryReviewArtifact({",
    );
    assert.ok(
      terminalCheckpointFailure >= 0 && terminalCheckpointFailure < reviewMaterialization,
      "a non-retryable authoritative checkpoint must fail before review fallback materialization",
    );
    const upstreamDockerfile = readFileSync(
      join(reconstruction, "deploy", "Dockerfile"),
      "utf8",
    );
    assert.doesNotMatch(
      upstreamDockerfile,
      /^ENV\s+NODE_OPTIONS=/mu,
      "Factory's patched base image must not inject Node preload or memory options",
    );
    const runToolBundle = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "run-tool-bundle.ts"),
      "utf8",
    );
    const importRoutes = server.indexOf("  registerImportRoutes(app, {");
    const cadRoutes = server.indexOf("  if (factoryEdition) {\n    registerFactoryCadRoutes(app, {");
    const mailRoutes = server.indexOf("    registerFactoryMailRoutes(app, {", cadRoutes);
    const importRoutesClose = server.indexOf("    validation: validationDeps,\n  });", importRoutes);
    const resourceCatalog = server.indexOf("  // Resource catalog", mailRoutes);
    assert.ok(importRoutes >= 0, "import route registration is missing");
    assert.ok(cadRoutes >= 0, "CAD route registration is missing");
    assert.ok(cadRoutes < importRoutes, "CAD artifact guards must precede generic import/project routes");
    assert.ok(mailRoutes > importRoutes, "mail routes must follow import routes");
    assert.ok(
      importRoutesClose > importRoutes && importRoutesClose < mailRoutes,
      "import route registration must close before mail routes",
    );
    assert.ok(resourceCatalog > mailRoutes, "mail routes must precede the resource catalog");
    const nextConfig = readFileSync(join(reconstruction, "apps", "web", "next.config.ts"), "utf8");
    assert.match(nextConfig, /basePath: '\/factory'/u, "Factory web build must keep the /factory mount");
    const router = readFileSync(join(reconstruction, "apps", "web", "src", "router.ts"), "utf8");
    assert.match(router, /pathname\.slice\('\/factory'\.length\)/u, "Factory router must parse mounted paths");
    assert.match(router, /`\/factory\$\{relativePath\}`/u, "Factory router must build mounted paths");
    const settingsDialog = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "SettingsDialog.tsx"),
      "utf8",
    );
    const workspaceCss = readFileSync(
      join(reconstruction, "apps", "web", "src", "styles", "workspace", "mention-home.css"),
      "utf8",
    );
    assert.match(settingsDialog, /factory-settings-edition/u, "Factory settings dialog needs edition scope");
    assert.match(
      workspaceCss,
      /\.factory-settings-edition \.settings-sidebar \{[\s\S]*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/u,
      "Factory settings sections must fit the mobile dialog",
    );
    const factoryEdition = readFileSync(
      join(reconstruction, "apps", "web", "src", "factory-edition.ts"),
      "utf8",
    );
    assert.match(
      factoryEdition,
      /path === '\/api' \|\| path\.startsWith\('\/api\/'\) \|\| path\.startsWith\('\/api\?'\)/u,
      "Factory must recognize root-relative Open Design API paths",
    );
    assert.match(factoryEdition, /`\/factory\$\{path\}`/u, "Factory API calls must stay under /factory");
    assert.match(
      factoryEdition,
      /typeof input === 'string' \? factoryApiPath\(input\) : input/u,
      "Factory fetch adapter must leave non-string requests untouched",
    );
    const grokRuntime = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "runtimes", "defs", "grok-build.ts"),
      "utf8",
    );
    const detection = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "runtimes", "detection.ts"),
      "utf8",
    );
    const registry = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "runtimes", "registry.ts"),
      "utf8",
    );
    const app = readFileSync(join(reconstruction, "apps", "web", "src", "App.tsx"), "utf8");
    const assistantMessage = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "AssistantMessage.tsx"),
      "utf8",
    );
    const chatPane = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "ChatPane.tsx"),
      "utf8",
    );
    const runErrors = readFileSync(
      join(reconstruction, "apps", "web", "src", "lib", "shinrai-run-errors.ts"),
      "utf8",
    );
    const chatCss = readFileSync(
      join(reconstruction, "apps", "web", "src", "styles", "chat.css"),
      "utf8",
    );
    const markdownRuntime = readFileSync(
      join(reconstruction, "apps", "web", "src", "runtime", "markdown.tsx"),
      "utf8",
    );
    const toolCard = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "ToolCard.tsx"),
      "utf8",
    );
    const agentIcon = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "AgentIcon.tsx"),
      "utf8",
    );
    const shinraiBuildIcon = readFileSync(
      join(reconstruction, "apps", "web", "public", "agent-icons", "shinrai-build.svg"),
      "utf8",
    );
    const english = readFileSync(
      join(reconstruction, "apps", "web", "src", "i18n", "locales", "en.ts"),
      "utf8",
    );
    const japanese = readFileSync(
      join(reconstruction, "apps", "web", "src", "i18n", "locales", "ja.ts"),
      "utf8",
    );
    const fileWorkspace = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "FileWorkspace.tsx"),
      "utf8",
    );
    const provenance = readFileSync(
      join(reconstruction, "apps", "web", "src", "components", "ShinraiProvenance.tsx"),
      "utf8",
    );
    const provenanceDecision = readFileSync(
      join(reconstruction, "apps", "web", "src", "runtime", "shinrai-provenance.ts"),
      "utf8",
    );
    const provenanceTest = readFileSync(
      join(reconstruction, "apps", "web", "tests", "runtime", "shinrai-provenance.test.ts"),
      "utf8",
    );
    assert.match(grokRuntime, /\['agent', '--model', model, 'stdio'\]/u);
    assert.match(grokRuntime, /streamFormat: 'acp-json-rpc'/u);
    assert.doesNotMatch(grokRuntime, /externalMcpInjection/u);
    assert.match(server, /const externalMcpInjection = process\.env\.SHINRAI_FACTORY_EDITION === '1'/u);
    assert.match(runToolBundle, /Factory does not support external MCP tool bundles/u);
    assert.match(runToolBundle, /const scopedForRun = factoryEdition \? \[\] : runScopedServers/u);
    assert.match(detection, /FACTORY_PRIMARY_AGENT_ID = 'grok-build'/u);
    assert.doesNotMatch(detection, /FACTORY_FALLBACK_AGENT_ID/u);
    assert.match(registry, /SHINRAI_FACTORY_EDITION === '1' && id !== 'grok-build'/u);
    assert.match(app, /agentId: FACTORY_PRIMARY_AGENT_ID/u);
    assert.match(app, /model: 'shinrai-genius'/u);
    assert.doesNotMatch(app, /FACTORY_FALLBACK_AGENT_ID|agentModels\?\.opencode/u);
    assert.match(assistantMessage, /<ShinraiBuiltBy surface="assistant-response" \/>/u);
    assert.match(assistantMessage, /Shinrai Build stopped safely/u);
    assert.match(assistantMessage, /shinrai-genius · ACP · product-scoped/u);
    assert.match(assistantMessage, /Safe next action: verify source, then retry/u);
    assert.match(assistantMessage, /sanitizeAssistantRunFailureContent\(message\.content\)/u);
    assert.match(assistantMessage, /eventsAfterFactoryAutoContinuation/u);
    assert.match(assistantMessage, /event\?\.kind === "status" && event\.label === "factory_auto_continuation"/u);
    assert.match(assistantMessage, /continuationEvents\.map\(sanitizeAgentEventForDisplay\)/u);
    assert.match(assistantMessage, /const copySource = hadFactoryAutoContinuation \? continuationMarkdown : displayContent/u);
    assert.match(assistantMessage, /const toolUseCount = toolUses\.length > 0 \? toolUses\.length : opaqueToolCallCount/u);
    assert.match(chatPane, /run-error__shinrai-receipt/u);
    assert.match(chatPane, /Shinrai Build failure receipt/u);
    assert.match(chatPane, /collapsible diagnostic packet/u);
    assert.match(runErrors, /Shinrai Build run diagnostics/u);
    assert.match(runErrors, /Shinrai Build tool output failed/u);
    assert.match(runErrors, /SUPPRESSED_AGENT_TEXT_LINES/u);
    assert.match(runErrors, /tool_call_update/u);
    assert.match(runErrors, /RAW_ACP_CONTROL_EVENT_PATTERN/u);
    assert.match(runErrors, /entries/u);
    assert.match(runErrors, /isSuppressedAgentTextLine\(line\)/u);
    assert.match(runErrors, /Checked: no approval, release, CAD export, or external write was executed/u);
    assert.match(runErrors, /agent: \$\{displayAgentName\(input\.agentId\)\}/u);
    assert.match(runErrors, /model: \$\{modelId \?\? 'shinrai-genius'\}/u);
    assert.match(runErrors, /SHINRAI_TOOL_LABELS/u);
    assert.match(runErrors, /replaceRawShinraiToolNames/u);
    assert.match(runErrors, /Drawing reconstruction review/u);
    assert.doesNotMatch(runErrors, /agent_id: \$\{input\.agentId/u);
    assert.match(markdownRuntime, /SHINRAI_TOOL_IDENTIFIER_PATTERN/u);
    assert.match(markdownRuntime, /normalizeShinraiMarkdownText\(input\)/u);
    assert.match(markdownRuntime, /Drawing reconstruction review/u);
    assert.match(runErrors, /return `Task failed\\n\\n\$\{diagnostic\}`;\s*\}\s*export function isSanitizedAssistantRunFailureContent/u);
    assert.doesNotMatch(runErrors, /Shinrai Design run diagnostics/u);
    assert.doesNotMatch(runErrors, /Open Design run error diagnostics/u);
    assert.match(toolCard, /Drawing reconstruction review/u);
    assert.match(toolCard, /Factory review tool/u);
    assert.match(toolCard, /Shinrai Build stopped safely before trusting this tool result/u);
    assert.match(toolCard, /op-shinrai-tool/u);
    assert.match(agentIcon, /SHINRAI_ICON_ID_ALIASES/u);
    assert.match(agentIcon, /'grok-build': 'shinrai-build'/u);
    assert.match(agentIcon, /`\/agent-icons\/\$\{iconId\}\.svg`/u);
    assert.match(shinraiBuildIcon, /Shinrai Build mono mark/u);
    assert.equal(
      existsSync(join(reconstruction, "apps", "web", "public", "agent-icons", "grok-build.svg")),
      false,
      "Factory product build must not publish the upstream Grok Build icon path",
    );
    assert.match(chatCss, /\.run-error__shinrai-receipt/u);
    assert.match(chatCss, /white-space: pre-line/u);
    assert.match(english, /'chat\.runError\.sourceLabel': 'Diagnostic packet'/u);
    assert.match(japanese, /'chat\.runError\.sourceLabel': '診断パケット'/u);
    assert.match(fileWorkspace, /fetchProjectFileVersions\(projectId, fileName\)/u);
    assert.match(fileWorkspace, /result\?\.versions \?\? null/u);
    assert.match(fileWorkspace, /lookupKey === activeFileProvenanceKey/u);
    assert.match(fileWorkspace, /activeFile\.mtime, filesRefreshKey \?\? null/u);
    assert.doesNotMatch(fileWorkspace, /shinraiAgentProducedFileKeys|producedFileKeys/u);
    assert.match(fileWorkspace, /<ShinraiArtifactProvenance>\s*<LiveArtifactViewer/u);
    assert.match(fileWorkspace, /<ShinraiArtifactProvenance enabled=\{activeFileHasShinraiProvenance\}>/u);
    assert.match(provenance, /SHINRAI_ATTRIBUTION = 'Built by Shinrai'/u);
    assert.match(provenance, /if \(!SHINRAI_FACTORY_EDITION\) return null/u);
    assert.match(provenance, /!SHINRAI_FACTORY_EDITION \|\| !enabled/u);
    assert.match(provenanceDecision, /version\.source === 'ai'/u);
    assert.match(provenanceDecision, /Boolean\(file\?\.traceObjectReason\)/u);
    assert.match(provenanceTest, /fails closed when history is unavailable/u);
    assert.match(provenanceTest, /keeps attribution during current transient agent work/u);
  } finally {
    rmSync(temporary, { recursive: true, force: true });
  }
});
