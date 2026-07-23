import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../ws-shinrai-design-candidate-deploy.sh", import.meta.url), "utf8");
const example = await readFile(new URL("../../deploy/shinrai-design/.env.candidate.example", import.meta.url), "utf8");
const platformCompose = await readFile(new URL("../../deploy/shinrai-design/docker-compose.candidate.yml", import.meta.url), "utf8");
const corporateCompose = await readFile(new URL("../../projects/Shinrai-Corporate/deploy/docker-compose.yml", import.meta.url), "utf8");
const educationCompose = await readFile(new URL("../../projects/Shinrai-Education/deploy/docker-compose.yml", import.meta.url), "utf8");
const scriptPath = fileURLToPath(new URL("../ws-shinrai-design-candidate-deploy.sh", import.meta.url));

function bashFixture(body) {
  return spawnSync("bash", ["-c", `source "$SCRIPT_UNDER_TEST"\n${body}`], {
    encoding: "utf8",
    env: { ...process.env, SCRIPT_UNDER_TEST: scriptPath },
  });
}

test("candidate deploy attests repositories, skills, models, and platform images", () => {
  assert.match(source, /verify-shinrai-design-repositories\.mjs/u);
  assert.match(source, /verify-shinrai-capability-packs\.mjs/u);
  assert.match(source, /agentic-chat-profiles\.mjs" validate/u);
  assert.match(source, /verify-edition-repo\.mjs/u);
  assert.match(source, /ws-llm-switch\.sh" verify/u);
  assert.doesNotMatch(source, /ws-llm-switch\.sh" product/u);
  assert.match(source, /signed model runtime environment has an unexpected schema/u);
  for (const image of ["SHINRAI_DESIGN_IMAGE", "SHINRAI_GROK_RUNTIME_IMAGE", "SHINRAI_MODEL_PROXY_IMAGE", "SHINRAI_PORTAL_IMAGE", "SHINRAI_FACTORY_PLATFORM_EDGE_IMAGE", "SHINRAI_EDGE_IMAGE", "SHINRAI_GBRAIN_IMAGE", "SHINRAI_INGEST_IMAGE"]) {
    assert.match(source, new RegExp(`export ${image}(?:=|\\n)`, "u"));
  }
  assert.match(source, /export SHINRAI_PLATFORM_SHA="\$platform_sha"/u);
  for (const compose of [corporateCompose, educationCompose]) {
    assert.equal((compose.match(/SHINRAI_PLATFORM_SHA: \$\{SHINRAI_PLATFORM_SHA:\?pin the locked Shinrai Design commit\}/gu) ?? []).length, 2);
    assert.doesNotMatch(compose, /SHINRAI_PLATFORM_SHA: [a-f0-9]{40}/u);
  }
  assert.match(source, /docker build --tag "\$SHINRAI_INGEST_IMAGE" "\$REPO\/services\/document-ingest"/u);
  assert.match(source, /Dockerfile\.edge/u);
});

test("candidate fails before image builds when a pinned Corporate vendor is uninitialized", () => {
  assert.match(source, /Corporate vendor submodule is not initialized/u);
  assert.match(source, /services\/mail-calendar\|\.corporate_vendors\.mail_calendar\.commit\|Dockerfile/u);
  assert.match(source, /vendors\/meetily\|\.corporate_vendors\.meeting_companion\.commit\|LICENSE\.md/u);
  const vendorGate = source.indexOf("Corporate vendor submodule is not initialized");
  const firstCandidateBuild = source.indexOf('log "building one Shinrai Design platform image set');
  assert.ok(vendorGate > 0, "Corporate nested-vendor preflight is missing");
  assert.ok(firstCandidateBuild > vendorGate, "candidate images build before nested vendors are verified");
});

test("candidate deploy keeps Corporate, Education, and Factory authority isolated", () => {
  assert.match(source, /SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE/u);
  assert.match(source, /SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE/u);
  assert.match(source, /SHINRAI_CORPORATE_CONNECTOR_NETWORK/u);
  assert.match(source, /SHINRAI_FACTORY_AUTH_EDGE_NETWORK/u);
  assert.match(source, /FACTORY_MODEL_TOPOLOGY=umbrella/u);
  assert.match(source, /shinrai-platform-identity-net/u);
  assert.match(source, /shinrai-meeting-identity-net/u);
  assert.match(source, /shinrai-factory-edge/u);
  assert.match(source, /SHINRAI_FACTORY_PLATFORM_ORIGIN must be the canonical HTTPS platform origin/u);
  assert.match(source, /accepted Factory daemon does not admit the canonical platform browser origin/u);
  assert.match(source, /operator_secret_file "\$\(env_value "\$key"\)" "\$key"/u);
  assert.match(source, /root_secret_file "\$factory_cad_artifact_hmac_key" "FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE"/u);
  assert.match(source, /root:root mode 0400, exactly 32 bytes, with one hard link/u);
  assert.match(source, /findmnt -n -o FSTYPE -T "\$path"/u);
  assert.match(source, /must remain on WSL ext4/u);
  for (const key of [
    "SHINRAI_FACTORY_OPERATOR_PASSWORD_FILE",
    "SHINRAI_FACTORY_SESSION_SIGNING_KEY_FILE",
    "SHINRAI_FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE",
    "SHINRAI_FACTORY_CAD_BRIDGE_TOKEN_FILE",
  ]) {
    assert.match(source, new RegExp(key, "u"));
    assert.match(example, new RegExp(`^${key}=`, "mu"));
  }
  assert.match(source, /Factory 1001:1001 mode 0600, nonempty, bounded, with one hard link/u);
  assert.match(source, /candidate Factory auth-secret paths must all use FACTORY_AUTH_SECRETS_DIR/u);
  assert.match(source, /must not receive CAD artifact-integrity custody or NODE_OPTIONS through Config\.Env/u);
  assert.match(source, /candidate and accepted Factory environments must bind the same CAD artifact-integrity key path/u);
  assert.match(source, /verify_factory_cad_artifact_key_independence/u);
  assert.match(source, /must not reuse a CAD executor or verifier token/u);
  assert.match(source, /verify_live_factory_cad_artifact_key_mount/u);
  assert.match(source, /verify_live_factory_daemon_privilege_boundary/u);
  assert.match(source, /accepted Factory daemon effective uid\/gid is not permanently 1001/u);
  assert.match(source, /daemon_cap_eff[\s\S]*0000000000000000[\s\S]*daemon_no_new_privs[\s\S]*== "1"/u);
  assert.match(source, /accepted Factory daemon retained effective capabilities or lacks no-new-privileges/u);
  assert.ok(
    source.indexOf("verify_live_factory_daemon_privilege_boundary", source.indexOf("FACTORY_RUNTIME_MATRIX")) <
      source.indexOf("candidate bridging is admitted"),
    "live privilege proof must run before candidate bridge admission",
  );
  assert.match(source, /shinrai-factory-cad-executor shinrai-factory-auth-gateway/u);
});

test("candidate fails closed on a stale Factory container or immutable image", () => {
  assert.match(source, /deploy\/factory-open-design\/runtime-attestation\.mjs/u);
  assert.match(source, /expected --repo "\$REPO"/u);
  assert.match(source, /factory_attestation_field root_sha/u);
  assert.match(source, /docker inspect "\$container" --format '\{\{\.Image\}\}'/u);
  assert.match(source, /docker exec "\$container" cat \/usr\/share\/shinrai-factory\/runtime-attestation\.json/u);
  assert.match(source, /docker image inspect "\$image_id"/u);
  assert.match(source, /org\.opencontainers\.image\.revision\|root_sha/u);
  assert.match(source, /patch-stack-sha256\|patch_stack_sha256/u);
  assert.match(source, /grok-build-source-revision\|grok_build_source_revision/u);
  assert.match(source, /model-artifact-digest\|model_artifact_digest/u);
  assert.match(source, /accepted Factory runtime is stale relative to the current root/u);

  const attestationCall = source.indexOf(
    'verify_live_factory_runtime_attestation\nlog "accepted Factory container/image attestation matches',
  );
  const firstCandidateBuild = source.indexOf('log "building one Shinrai Design platform image set');
  assert.ok(attestationCall > 0, "live Factory attestation call is missing");
  assert.ok(firstCandidateBuild > attestationCall, "candidate build began before live Factory attestation");
});

test("candidate deploy is blue-green only and cannot switch ingress or wipe legacy state", () => {
  assert.match(source, /loopback-only unified launcher/u);
  assert.match(source, /Cloudflare remains unchanged/u);
  assert.doesNotMatch(source, /ws-factory-open-design-deploy\.sh|COMPOSE_PROFILES=platform-sso/u);
  assert.match(source, /candidate-only Factory SSO edge without mutating/u);
  assert.doesNotMatch(source, /cloudflared|cloudflare tunnel|volume rm|docker system prune|rm -rf|wipe|legacy.*delete/iu);
  assert.doesNotMatch(source, /\bdown\b|git reset|git clean/iu);
});

test("candidate deploy gates every Compose service and the one-shot identity seed", () => {
  assert.match(source, /verify_compose_runtime_matrix "Corporate" corporate/u);
  assert.match(source, /verify_compose_runtime_matrix "Education" education/u);
  assert.match(source, /verify_compose_runtime_matrix "Platform" portal identity-seed/u);
  assert.match(source, /Config\.Healthcheck != null/u);
  assert.match(source, /State\.Health\.Status/u);
  assert.match(source, /Docker healthcheck is unhealthy/u);
  assert.match(source, /State\.ExitCode/u);
  assert.match(source, /State\.OOMKilled/u);
  assert.match(source, /RestartPolicy\.Name/u);
  assert.match(source, /accepted Factory\/\$service/u);
  const exactFactoryServices = [
    ["shinrai-factory-open-design", "factory-open-design"],
    ["shinrai-factory-auth-gateway", "factory-auth-gateway"],
    ["shinrai-factory-cad-executor", "factory-cad-executor"],
    ["shinrai-factory-open-design-proxy", "factory-open-design-proxy"],
    ["shinrai-factory-public-edge", "factory-public-edge"],
    ["shinrai-factory-mail-intake", "factory-mail-intake"],
    ["shinrai-factory-llm", "factory-llm"],
    ["shinrai-factory-embed", "factory-embed"],
    ["shinrai-factory-rerank", "factory-rerank"],
    ["shinrai-factory-llm-proxy", "factory-llm-proxy"],
    ["shinrai-factory-gbrain", "factory-gbrain"],
    ["shinrai-factory-evidence-indexer", "factory-evidence-indexer"],
  ];
  for (const [container, service] of exactFactoryServices)
    assert.match(source, new RegExp(`${container}\\|${service}`, "u"), container);
  assert.match(source, /com\.docker\.compose\.project/u);
  assert.match(source, /com\.docker\.compose\.service/u);
  assert.match(source, /shinrai-factory-open-design/u);
  assert.match(source, /existing Factory platform-edge container is attached or retained/u);
});

test("candidate readiness probes all product-critical native endpoints", () => {
  assert.match(source, /isDeepStrictEqual/u);
  assert.match(source, /"attribution":\{"label":"Built by Shinrai","producer":"Shinrai"\},"memory_fabric":"ready"/u);
  for (const endpoint of [
    "http://127.0.0.1:8080/health",
    "http://agent-runner:8787/healthz",
    "http://model-proxy:8000/health",
    "http://ingest:8209/health",
    "http://gbrain:8210/health",
    "http://communications:8080/health",
    "http://meeting:8080/health",
    "http://assessment:8080/health",
    "http://approval-executor:8080/health",
    "http://127.0.0.1:7462/health",
    "http://127.0.0.1:7456/api/ready",
    "http://factory-auth-gateway:7461/health",
    "http://factory-cad-executor:7470/health",
    "http://factory-mail-intake:7460/ready",
    "http://factory-llm-proxy:8080/v1/models",
    "http://factory-gbrain:8210/health",
    "http://127.0.0.1:7457/factory/login",
    "/internal/v1/meeting-device-code/health",
    "/__candidate/health",
  ]) assert.match(source, new RegExp(endpoint.replaceAll("/", "\\/"), "u"));
  assert.match(source, /shinrai-meeting-identity-broker:8081\/internal\/v1\/meeting-device-code\/health/u);
  assert.match(source, /Factory platform edge/u);
  assert.match(source, /Factory product shell/u);
  assert.match(source, /Factory GBrain/u);
  assert.match(source, /Factory CAD executor/u);
  assert.match(source, /Factory mail intake readiness/u);
  assert.match(source, /Factory model proxy/u);
  assert.match(source, /Corporate Mail and Calendar/u);
  assert.match(source, /Corporate Meeting/u);
  assert.match(source, /Education grading and exams/u);
  assert.match(source, /Corporate GBrain/u);
  assert.match(source, /Education GBrain/u);
});

test("candidate seeds only a Corporate demo calendar without relaxing connector security", () => {
  assert.match(source, /seed_corporate_demo_calendar\(\)/u);
  assert.match(source, /compose_container_id "Corporate" corporate communications/u);
  assert.match(source, /seed_corporate_demo_calendar "\$corporate_communications_id"/u);
  assert.match(source, /docker exec -i[\s\S]{0,240}node --input-type=module - <<'SEED_JS'/u);
  assert.match(source, /SHINRAI_DEMO_TENANT=demo-corporate/u);
  assert.match(source, /demo calendar seed is restricted to Corporate demo tenant/u);
  assert.match(source, /\/opt\/shinrai-communications\/src\/store\.mjs/u);
  assert.match(source, /\/opt\/shinrai-communications\/src\/security\.mjs/u);
  assert.match(source, /store\.saveAccount\("calendar", tenant/u);
  assert.match(source, /store\.saveCalendarSnapshot\(tenant, accountId/u);
  assert.match(source, /candidate-only Corporate demo calendar is ready/u);
  assert.doesNotMatch(source, /ODYSSEUS_ALLOW_PRIVATE_CALDAV|ALLOW_PRIVATE_CALDAV|allowPrivateCalDav|validateCalDavUrl.*127\.0\.0\.1|connector.*forbidden network.*true/iu);
  assert.doesNotMatch(source, /calendar_event_create[\s\S]{0,160}execute|CalDAV write execution/u);
});

test("accepted Factory matrix fails closed on a wrong Compose project or service label", () => {
  const wrongProject = bashFixture(String.raw`
docker() {
  if [[ "$1" == "inspect" && "$3" == "--format" && "$4" == "{{.State.Running}}" ]]; then
    printf 'true\n'
  elif [[ "$1" == "inspect" && "$3" == "--format" && "$4" == *"com.docker.compose.project"* ]]; then
    printf 'foreign-project\n'
  else
    printf 'factory-open-design\n'
  fi
}
require_factory_service_container shinrai-factory-open-design factory-open-design
`);
  assert.notEqual(wrongProject.status, 0);
  assert.match(wrongProject.stderr, /belongs to Compose project foreign-project/u);

  const wrongService = bashFixture(String.raw`
docker() {
  if [[ "$1" == "inspect" && "$3" == "--format" && "$4" == "{{.State.Running}}" ]]; then
    printf 'true\n'
  elif [[ "$1" == "inspect" && "$3" == "--format" && "$4" == *"com.docker.compose.project"* ]]; then
    printf 'shinrai-factory-open-design\n'
  else
    printf 'factory-public-edge\n'
  fi
}
require_factory_service_container shinrai-factory-open-design factory-open-design
`);
  assert.notEqual(wrongService.status, 0);
  assert.match(wrongService.stderr, /has Compose service factory-public-edge/u);
});

test("candidate model proxy readiness is bound to the approved artifact and signed runtime attestation", () => {
  assert.match(source, /canonical_json_sha256 "\$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE"/u);
  assert.match(source, /model_artifact_digest:\$artifact/u);
  assert.match(source, /model_upstream_identity:\$upstream/u);
  assert.match(source, /serving_config_digest:\$serving/u);
  assert.match(source, /runtime_attestation_digest:\$attestation/u);
  assert.match(source, /stateful:false/u);
  assert.match(source, /Corporate signed model proxy/u);
  assert.match(source, /Education signed model proxy/u);
  assert.match(source, /signed model runtime attestation must be mode 0444/u);
  assert.match(source, /model attestation public key must be mode 0444/u);
});

test("service matrix accepts one healthy long-running service and one successful seed", () => {
  const result = bashFixture(String.raw`
mock_compose() {
  if [[ "$1" == "config" && "$2" == "--services" ]]; then
    printf '%s\n' edition seed
  elif [[ "$1" == "ps" && "$2" == "-a" && "$3" == "-q" ]]; then
    [[ "$4" == "edition" ]] && printf '%s\n' aaaaaaaaaaaa || printf '%s\n' bbbbbbbbbbbb
  else
    return 1
  fi
}
docker() {
  [[ "$1" == "inspect" ]] || return 1
  if [[ "$2" == "aaaaaaaaaaaa" ]]; then
    printf '%s\n' '[{"State":{"Status":"running","Running":true,"Error":"","OOMKilled":false,"Health":{"Status":"healthy"}},"Config":{"Healthcheck":{"Test":["CMD","true"]}},"HostConfig":{"RestartPolicy":{"Name":"unless-stopped"}}}]'
  else
    printf '%s\n' '[{"State":{"Status":"exited","Running":false,"ExitCode":0,"Error":"","OOMKilled":false},"Config":{"Healthcheck":null},"HostConfig":{"RestartPolicy":{"Name":"no"}}}]'
  fi
}
fixture_compose=(mock_compose)
verify_compose_runtime_matrix Fixture fixture_compose seed
`);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /Fixture\/edition is running and healthy/u);
  assert.match(result.stdout, /Fixture\/seed completed successfully with restart disabled/u);
});

test("service matrix fails closed on an unhealthy declared healthcheck", () => {
  const result = bashFixture(String.raw`
docker() {
  printf '%s\n' '[{"State":{"Status":"running","Running":true,"Error":"","OOMKilled":false,"Health":{"Status":"unhealthy"}},"Config":{"Healthcheck":{"Test":["CMD","false"]}},"HostConfig":{"RestartPolicy":{"Name":"unless-stopped"}}}]'
}
wait_long_running_container aaaaaaaaaaaa Fixture/unhealthy
`);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /Fixture\/unhealthy Docker healthcheck is unhealthy/u);
});

test("service matrix fails closed on a failed one-shot seed", () => {
  const result = bashFixture(String.raw`
docker() {
  printf '%s\n' '[{"State":{"Status":"exited","Running":false,"ExitCode":9,"Error":"","OOMKilled":false},"Config":{"Healthcheck":null},"HostConfig":{"RestartPolicy":{"Name":"no"}}}]'
}
wait_one_shot_success bbbbbbbbbbbb Fixture/seed
`);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /Fixture\/seed did not complete successfully \(exit=9\)/u);
});

test("candidate environment contains paths only and distinct product credentials", () => {
  assert.match(example, /SHINRAI_CANDIDATE_PORT=3210/u);
  assert.match(example, /SHINRAI_MEETING_IDENTITY_NETWORK=shinrai-meeting-identity-net/u);
  assert.match(example, /SHINRAI_FACTORY_CAD_BRIDGE_TOKEN_FILE=/u);
  assert.match(example, /SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE=/u);
  assert.match(example, /SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE=/u);
  assert.match(example, /SHINRAI_CORPORATE_APPROVAL_KEY_FILE=/u);
  assert.match(example, /SHINRAI_EDUCATION_APPROVAL_KEY_FILE=/u);
  assert.match(example, /FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=\/var\/lib\/shinrai\/secrets\/factory\/cad-artifact-hmac-key/u);
  assert.match(example, /# SHINRAI_INGEST_IMAGE=registry\.example\/shinrai-ingest@sha256:replace-me/u);
  assert.doesNotMatch(example, /(?:TOKEN|PASSWORD|PRIVATE_KEY|APPROVAL_KEY)=[A-Za-z0-9+/=_-]{24,}$/u);
});

test("candidate preserves all four Factory auth secrets in one service-owned custody root", () => {
  assert.match(source, /factory_secret_file\(\)/u);
  assert.match(source, /must be Factory 1001:1001 mode 0600, nonempty, bounded, with one hard link/u);
  assert.match(source, /factory_secret_path_keys=\(/u);
  assert.match(source, /factory_secret_file "\$value" "\$key"/u);
  assert.match(source, /candidate Factory auth-secret paths must all use FACTORY_AUTH_SECRETS_DIR/u);
  const operatorBlock = source.slice(source.indexOf("operator_secret_path_keys=("), source.indexOf(")\nfor key in", source.indexOf("operator_secret_path_keys=(")));
  assert.doesNotMatch(operatorBlock, /SHINRAI_FACTORY_(?:OPERATOR_PASSWORD|SESSION_SIGNING_KEY|CAD_APPROVAL_SIGNING_KEY|CAD_BRIDGE_TOKEN)_FILE/u);
});

test("candidate admission fail-closes on a privileged or wrong-identity live Factory daemon", () => {
  const boundary = source.slice(source.indexOf("verify_live_factory_daemon_privilege_boundary"), source.indexOf("verify_factory_cad_artifact_key_independence"));
  assert.ok(source.includes(`awk '/^Uid:/{print $2 ":" $3 ":" $4 ":" $5}'`));
  assert.ok(source.includes(`awk '/^Gid:/{print $2 ":" $3 ":" $4 ":" $5}'`));
  assert.ok(source.includes(`awk '/^CapEff:/{print $2}'`));
  assert.ok(source.includes(`awk '/^NoNewPrivs:/{print $2}'`));
  assert.match(source, /1001:1001:1001:1001/u);
  assert.doesNotMatch(boundary, /cat "\$comm"[^\n]+ = "node"/u);
  assert.match(boundary, /factory-cad-integrity-bootstrap\.js apps\/daemon\/dist\/cli\.js --no-open/u);
  assert.match(boundary, /candidate_pid[^\n]+\$\$[^\n]+continue/u);
  assert.doesNotMatch(
    boundary,
    /\|\|\s*true|WARN/u,
  );
});

test("Meeting broker network has exactly one identity authority and Corporate Meeting consumer", () => {
  const platformServiceSource = platformCompose.slice(platformCompose.indexOf("services:"), platformCompose.indexOf("\nvolumes:"));
  const corporateServiceSource = corporateCompose.slice(corporateCompose.indexOf("services:"), corporateCompose.indexOf("\nvolumes:"));
  const serviceBlocks = (value) => Object.fromEntries(value.replace(/^services:\n/u, "").split(/\n(?=  [a-z][a-z0-9-]+:\n)/u).map((block) => {
    const match = block.match(/^  ([a-z][a-z0-9-]+):\n([\s\S]*)$/u);
    assert.ok(match, `invalid Compose service block: ${block.slice(0, 80)}`);
    return [match[1], match[2]];
  }));
  const platformServices = serviceBlocks(platformServiceSource);
  const corporateServices = serviceBlocks(corporateServiceSource);
  assert.match(platformServices["identity-device-broker"], /meeting-identity-net:[\s\S]*aliases: \[shinrai-meeting-identity-broker\]/u);
  assert.doesNotMatch(platformServices["identity-device-broker"], /shinrai-edge|platform-identity-net/u);
  assert.match(corporateServices.meeting, /meeting-identity-net/u);
  assert.doesNotMatch(corporateServices.meeting, /platform-identity-net/u);
  for (const [name, block] of Object.entries(platformServices)) {
    if (name !== "identity-device-broker") assert.doesNotMatch(block, /meeting-identity-net/u, `Platform/${name}`);
  }
  for (const [name, block] of Object.entries(corporateServices)) {
    if (name !== "meeting") assert.doesNotMatch(block, /meeting-identity-net/u, `Corporate/${name}`);
  }
});

test("identity services retain only the bootstrap capabilities needed for private secret handoff", () => {
  const blocks = Object.fromEntries([...platformCompose.matchAll(/^  ([a-z][a-z-]+):\n([\s\S]*?)(?=^  [a-z][a-z-]+:\n|^volumes:)/gm)].map((match) => [match[1], match[2]]));
  for (const service of ["identity-seed", "portal", "identity-device-broker"]) {
    assert.match(blocks[service], /cap_drop: \[ALL\]/u);
    assert.match(blocks[service], /cap_add: \[CHOWN, DAC_READ_SEARCH, SETGID, SETUID\]/u);
  }
  assert.doesNotMatch(blocks.edge, /cap_add:/u);
  assert.doesNotMatch(blocks["factory-platform-edge-candidate"], /cap_add:/u);
});
