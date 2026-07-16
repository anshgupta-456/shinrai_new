import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const testDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(testDir, "../../..");
const deployScript = readFileSync(join(repoRoot, "ops", "ws-factory-open-design-deploy.sh"), "utf8");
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
];
const supportedSkills = [
  "shinrai-drawing-reconstruction",
  "shinrai-engineering-review",
  "shinrai-factory-orchestrator",
  "shinrai-parametric-cad",
];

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

test("Factory deploy is bound to the reusable Factory agentic chat profile", () => {
  execFileSync(process.execPath, [agenticProfileTool, "validate", "--root", repoRoot, "--product", "factory"]);
  assert.match(deployScript, /AGENTIC_CHAT_PROFILE_TOOL/u);
  assert.match(deployScript, /validate --root "\$REPO" --product factory/u);
  const factoryProfile = readFileSync(join(repoRoot, "products", "factory", "AI", "agentic-chat.json"), "utf8");
  assert.match(factoryProfile, /"adapter": "grok-build"/u);
  assert.match(factoryProfile, /"primary_is_sole_writer": true/u);
});

test("Factory deploy attests active bundled skill source and exact content", () => {
  assert.match(deployScript, /FACTORY_EXPECTED_SKILL_ATTESTATION/u);
  assert.match(deployScript, /contentHash/u);
  assert.match(deployScript, /skill\.source !== expectedSkill\.source/u);
  assert.match(deployScript, /skill\.contentHash !== expectedSkill\.contentHash/u);
  assert.match(deployScript, /This intentionally omits Authorization/u);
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
  assert.match(caddy, /@factory_entry_session \{[\s\S]*path \/factory \/factory\/[\s\S]*header Cookie "\*__Secure-shinrai-factory-session=\*"/u);

	assert.match(caddy, /@factory_auth_routes path \/factory\/login \/factory\/session \/factory\/logout \/factory\/cad-approval/u);
	assert.match(caddy, /@factory_entry path \/factory \/factory\/[\s\S]*redir \* \/factory\/login 302/u);
	assert.match(caddy, /@factory_workspace path \/factory\/\*[\s\S]*redir \* \/factory\/login 302/u);
	assert.match(caddy, /@factory_internal path \/factory\/_next\/\* \/factory\/api\/\* \/factory\/artifacts\/\* \/factory\/frames\/\* \/factory\/app-icon\.png \/factory\/agent-icons\/\* \/factory\/remixicon\.woff2/u);
  assert.match(caddy, /handle @factory_internal/u);
  assert.match(caddy, /uri strip_prefix \/factory/u);
  assert.match(caddy, /@factory_workspace_session \{[\s\S]*path \/factory\/\*[\s\S]*header Cookie "\*__Secure-shinrai-factory-session=\*"/u);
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

test("Factory CAD follow-ups switch skill before prompt composition and fail closed", () => {
  const routingPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0015-factory-cad-followup-routing.patch"),
    "utf8",
  );
  assert.match(routingPatch, /FACTORY_CAD_AUTO_CONTINUATION_INSTRUCTION/u);
  assert.match(routingPatch, /skillId: factoryTurnSkillId/u);
  assert.match(routingPatch, /FACTORY_PARAMETRIC_CAD_SKILL_ID/u);
  assert.match(routingPatch, /exactly the seven top-level keys/u);
  assert.match(routingPatch, /entry\.name\.startsWith\('\._'\)/u);
});

test("Factory executor uses the tool-capable on-prem vision lane", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const llmProxy = readFileSync(join(repoRoot, "deploy", "factory-open-design", "LlmCaddyfile"), "utf8");
  const editionPatch = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "patches", "0001-shinrai-factory-edition.patch"),
    "utf8",
  );

  assert.match(llmProxy, /reverse_proxy factory-llm:8080/u);
  assert.doesNotMatch(llmProxy, /llm-genius|llm-qwen9b/u);
  assert.match(compose, /"model":"shinrai\/shinrai-genius"/u);
  assert.match(compose, /"modalities":\{"input":\["text","image"\],"output":\["text"\]\}/u);
  assert.match(compose, /"limit":\{"context":131072,"output":16384\}/u);
  assert.match(compose, /"permission":\{"task":"deny","webfetch":"deny","websearch":"deny"\}/u);
  assert.match(compose, /OPENCODE_DISABLE_MODELS_FETCH: "true"/u);
  assert.match(compose, /factory-llm:/u);
  assert.match(compose, /factory-embed:/u);
  assert.match(compose, /factory-rerank:/u);
  assert.match(compose, /factory-gbrain:/u);
  assert.match(compose, /factory-evidence-indexer:/u);
  assert.match(deployScript, /models\?\.\["shinrai-genius"\]/u);
  assert.match(deployScript, /shinrai\/shinrai-genius/u);
  assert.match(deployScript, /GET app-config HTTP/u);
  assert.match(deployScript, /PUT app-config HTTP/u);
  assert.match(deployScript, /Factory model selection migration failed/u);
  assert.match(deployScript, /0009-factory-model-readiness\.patch/u);
  assert.match(deployScript, /0010-factory-terminal-status\.patch/u);
  assert.match(deployScript, /0011-factory-dependency-security\.patch/u);
  assert.match(deployScript, /0012-factory-genius-cad\.patch/u);
  assert.match(deployScript, /0016-factory-ui-cad-rendering\.patch/u);
  assert.match(deployScript, /0017-factory-direct-artifact-url-routing\.patch/u);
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

test("Factory keeps full SWA and exposes the private genius to the bounded runner", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  assert.match(compose, /"cache_prompt":true/u);
  assert.doesNotMatch(compose, /"cache_prompt":false/u);
  assert.match(compose, /--kv-unified --swa-full/u);
  assert.doesNotMatch(compose, /--no-cache-idle-slots/u);
  assert.match(compose, /FACTORY_GENIUS_URL: http:\/\/factory-llm-proxy:8080\/v1/u);
  assert.match(deployScript, /stable multimodal tool-loop prefix/u);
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
  assert.match(dockerfile, /git -C \/src fetch --depth 1 origin "\$GROK_BUILD_REF"/u);
  assert.match(dockerfile, /git -C \/src checkout --detach FETCH_HEAD/u);
  assert.match(dockerfile, /apk add --no-cache build-base cmake git/u);
  assert.match(dockerfile, /CFLAGS=-D__EMSCRIPTEN__ cargo build --locked --release -p xai-grok-pager-bin/u);
  assert.match(dockerfile, /COPY --from=grok-build .*xai-grok-pager \/usr\/local\/bin\/grok/u);
  assert.match(dockerfile, /shinrai-factory-grok-entrypoint/u);
  assert.match(compose, /OPENCODE_DISABLE_MODELS_FETCH: "true"/u);
  assert.match(compose, /GROK_TELEMETRY_ENABLED: "false"/u);
  assert.match(compose, /GROK_FEEDBACK_ENABLED: "false"/u);
  assert.equal(sourceRevision, "b189869b7755d2b482969acf6c92da3ecfeffd36");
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
  assert.match(deployScript, /GROK_BUILD_REF="b189869b7755d2b482969acf6c92da3ecfeffd36"/u);
  assert.match(deployScript, /grok agent --help/u);
  assert.match(deployScript, /grok-build\|shinrai-genius/u);
});

test("Factory bounds hidden reasoning for predictable single-slot latency", () => {
  const compose = readFileSync(join(repoRoot, "deploy", "factory-open-design", "docker-compose.yml"), "utf8");
  const envExample = readFileSync(join(repoRoot, "deploy", "factory-open-design", ".env.example"), "utf8");
  assert.match(compose, /--reasoning-budget \$\{FACTORY_GENIUS_REASONING_BUDGET:-1024\}/u);
  assert.doesNotMatch(compose, /--reasoning-budget -1/u);
  assert.match(envExample, /^FACTORY_GENIUS_REASONING_BUDGET=1024$/mu);
  assert.match(deployScript, /factory_genius_reasoning_budget >= 128/u);
  assert.match(deployScript, /factory_genius_reasoning_budget <= 4096/u);
});

test("Drawing reconstruction keeps vision and skill reads inside trusted roots", () => {
  const drawingSkill = readFileSync(
    join(repoRoot, "deploy", "factory-open-design", "skills", "shinrai-drawing-reconstruction", "SKILL.md"),
    "utf8",
  );

  assert.match(drawingSkill, /reconstruct-review\.mjs/u);
  assert.match(drawingSkill, /complete ordered page set to the private SHINRAI Factory genius/u);
  assert.match(drawingSkill, /Do not read `template\.html`, `render-review\.mjs`, or `references\/checklist\.md`/u);
  assert.match(drawingSkill, /successful runner invocation as the terminal tool call/u);
  assert.match(drawingSkill, /timeout` to `900000` milliseconds/u);
  assert.match(drawingSkill, /retry the same runner once with the required `timeout: 900000` tool input/u);
  assert.match(drawingSkill, /legacy multi-turn actions defeat the Factory genius latency boundary/u);
  assert.match(drawingSkill, /Do not read, inspect, list, grep, chmod, rerasterize, rewrite/u);
  assert.match(drawingSkill, /`metadata` must be an array of strings, never an object/u);
  assert.match(drawingSkill, /Never probe or read `\.od-skills`, `\/app\/\.od-skills`/u);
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
      const compatibilityArgs = ["0011-factory-dependency-security.patch", "0012-factory-genius-cad.patch", "0014-factory-corpus-import.patch", "0015-factory-cad-followup-routing.patch"].includes(patchName)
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
    const runToolBundle = readFileSync(
      join(reconstruction, "apps", "daemon", "src", "run-tool-bundle.ts"),
      "utf8",
    );
    const importRoutes = server.indexOf("  registerImportRoutes(app, {");
    const cadRoutes = server.indexOf("  if (factoryEdition) {\n    registerFactoryCadRoutes(app, {");
    const mailRoutes = server.indexOf("    registerFactoryMailRoutes(app, {", cadRoutes);
    const resourceCatalog = server.indexOf("  // Resource catalog", importRoutes);
    assert.ok(importRoutes >= 0, "import route registration is missing");
    assert.ok(cadRoutes > importRoutes, "CAD routes must follow import routes");
    assert.ok(mailRoutes > cadRoutes, "mail routes must follow CAD routes");
    assert.ok(resourceCatalog > mailRoutes, "mail routes must precede the resource catalog");
    assert.match(
      server.slice(importRoutes, cadRoutes),
      /validation: validationDeps,\n  \}\);\n$/u,
      "mail routes were inserted before the import route registration closed",
    );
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
    const app = readFileSync(join(reconstruction, "apps", "web", "src", "App.tsx"), "utf8");
    assert.match(grokRuntime, /\['agent', '--model', model, 'stdio'\]/u);
    assert.match(grokRuntime, /streamFormat: 'acp-json-rpc'/u);
    assert.doesNotMatch(grokRuntime, /externalMcpInjection/u);
    assert.match(server, /const externalMcpInjection = process\.env\.SHINRAI_FACTORY_EDITION === '1'/u);
    assert.match(server, /externalMcpInjection === 'opencode-env-content'/u);
    assert.match(runToolBundle, /Factory does not support external MCP tool bundles/u);
    assert.match(runToolBundle, /const scopedForRun = factoryEdition \? \[\] : runScopedServers/u);
    assert.match(detection, /FACTORY_PRIMARY_AGENT_ID = 'grok-build'/u);
    assert.match(detection, /FACTORY_FALLBACK_AGENT_ID = 'opencode'/u);
    assert.match(app, /agentId: FACTORY_PRIMARY_AGENT_ID/u);
    assert.match(app, /model: 'shinrai-genius'/u);
  } finally {
    rmSync(temporary, { recursive: true, force: true });
  }
});
