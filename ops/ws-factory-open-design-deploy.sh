#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${FACTORY_OPEN_DESIGN_ENV:-/home/dev/.shinrai/factory-open-design.env}"
COMPOSE_FILE="$REPO/deploy/factory-open-design/docker-compose.yml"
EXPECTED_SHA="4567a0d57557b29eb79ef1f7a40826f2b801d982"
UPSTREAM_IMAGE="shinrai-factory-open-design-upstream:4567a0d"
OPENCODE_VERSION="1.17.18"
EDITION_PATCH="$REPO/deploy/factory-open-design/patches/0001-shinrai-factory-edition.patch"
MAIL_EDITION_PATCH="$REPO/deploy/factory-open-design/patches/0002-factory-mail-intake.patch"
ROUTING_EDITION_PATCH="$REPO/deploy/factory-open-design/patches/0003-factory-routing-catalog.patch"
ROUTING_REFRESH_PATCH="$REPO/deploy/factory-open-design/patches/0004-factory-routing-refresh.patch"
PATH_AUTH_PATCH="$REPO/deploy/factory-open-design/patches/0005-factory-path-auth.patch"
MOBILE_SETTINGS_PATCH="$REPO/deploy/factory-open-design/patches/0006-factory-mobile-settings.patch"
API_BASE_PATH_PATCH="$REPO/deploy/factory-open-design/patches/0007-factory-api-base-path.patch"
PROJECT_WORKFLOW_PATCH="$REPO/deploy/factory-open-design/patches/0008-factory-project-workflow.patch"
DRAWING_REVIEW_TEMPLATE="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/template.html"
DRAWING_REVIEW_RENDERER="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/render-review.mjs"
DRAWING_PDF_RASTERIZER="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs"
DRAWING_IMAGE_STAGER="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs"
SKILLS_DIR="$REPO/deploy/factory-open-design/skills"
EXPECTED_SKILLS="shinrai-drawing-reconstruction,shinrai-engineering-review,shinrai-factory-orchestrator"
MAIL_INTAKE_DIR="$REPO/deploy/factory-open-design/mail-intake"
MAIL_INTAKE_TEST="$REPO/deploy/factory-open-design/tests/test_mail_intake.py"

die() { printf '[factory-open-design] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[factory-open-design] %s\n' "$*"; }

git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "repository not found: $REPO"
[[ -f "$ENV_FILE" ]] || die "private env missing: $ENV_FILE"
[[ -f "$EDITION_PATCH" ]] || die "Factory edition patch missing: $EDITION_PATCH"
[[ -f "$MAIL_EDITION_PATCH" ]] || die "Factory mail edition patch missing: $MAIL_EDITION_PATCH"
[[ -f "$ROUTING_EDITION_PATCH" ]] || die "Factory routing edition patch missing: $ROUTING_EDITION_PATCH"
[[ -f "$ROUTING_REFRESH_PATCH" ]] || die "Factory routing refresh patch missing: $ROUTING_REFRESH_PATCH"
[[ -f "$PATH_AUTH_PATCH" ]] || die "Factory path/auth patch missing: $PATH_AUTH_PATCH"
[[ -f "$MOBILE_SETTINGS_PATCH" ]] || die "Factory mobile settings patch missing: $MOBILE_SETTINGS_PATCH"
[[ -f "$API_BASE_PATH_PATCH" ]] || die "Factory API base-path patch missing: $API_BASE_PATH_PATCH"
[[ -f "$PROJECT_WORKFLOW_PATCH" ]] || die "Factory project workflow patch missing: $PROJECT_WORKFLOW_PATCH"
[[ -f "$DRAWING_REVIEW_TEMPLATE" ]] || die "drawing review template missing: $DRAWING_REVIEW_TEMPLATE"
[[ -f "$DRAWING_REVIEW_RENDERER" ]] || die "drawing review renderer missing: $DRAWING_REVIEW_RENDERER"
[[ -f "$DRAWING_PDF_RASTERIZER" ]] || die "drawing PDF rasterizer missing: $DRAWING_PDF_RASTERIZER"
[[ -f "$DRAWING_IMAGE_STAGER" ]] || die "drawing image stager missing: $DRAWING_IMAGE_STAGER"
[[ -d "$SKILLS_DIR" ]] || die "Factory skill directory missing: $SKILLS_DIR"
source_skills="$(find "$SKILLS_DIR" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | LC_ALL=C sort | paste -sd, -)"
[[ "$source_skills" == "$EXPECTED_SKILLS" ]] || \
  die "unexpected Factory skill source catalogue: $source_skills"
expected_skill_attestation="$(
  FACTORY_SKILLS_DIR="$SKILLS_DIR" FACTORY_EXPECTED_SKILLS="$EXPECTED_SKILLS" node - <<'NODE'
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const root = process.env.FACTORY_SKILLS_DIR;
const ids = process.env.FACTORY_EXPECTED_SKILLS.split(',');
const skills = ids.map((id) => ({
  id,
  source: 'built-in',
  contentHash: createHash('sha256').update(readFileSync(join(root, id, 'SKILL.md'))).digest('hex'),
}));
process.stdout.write(JSON.stringify(skills));
NODE
)"
[[ -f "$MAIL_INTAKE_DIR/Dockerfile" ]] || die "Factory mail intake image is missing"
[[ -f "$MAIL_INTAKE_TEST" ]] || die "Factory mail intake tests are missing"
grep -q 'function applyAllState' "$DRAWING_REVIEW_TEMPLATE" || \
  die "drawing review template is missing deterministic state transitions"
grep -q 'SHINRAI_REVIEW_DATA_START' "$DRAWING_REVIEW_TEMPLATE" || \
  die "drawing review template is missing the renderer start marker"
grep -q 'SHINRAI_REVIEW_DATA_END' "$DRAWING_REVIEW_TEMPLATE" || \
  die "drawing review template is missing the renderer end marker"
if grep -Eq '\b(alert|confirm)[[:space:]]*\(' "$DRAWING_REVIEW_TEMPLATE"; then
  die "drawing review template contains sandbox-blocked modal calls"
fi
# Literal backticks are part of the skill contract, not shell interpolation.
# shellcheck disable=SC2016
grep -q 'A handwritten lowercase `t` must not be read as `±`' \
  "$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/SKILL.md" || \
  die "drawing skill is missing the sheet-thickness notation guard"

git -C "$REPO" submodule update --init --depth 1 projects/Factory
actual_sha="$(git -C "$REPO/projects/Factory" rev-parse HEAD)"
[[ "$actual_sha" == "$EXPECTED_SHA" ]] || die "Open Design SHA mismatch: $actual_sha"
git -C "$REPO/projects/Factory" apply --check --unidiff-zero --recount "$EDITION_PATCH" || \
  die "Factory edition patch does not apply cleanly to $EXPECTED_SHA"

node --test "$REPO/deploy/factory-open-design/tests/deploy-contract.test.mjs" >/dev/null || \
  die "Factory deploy contract tests failed"
node --test "$REPO/deploy/factory-open-design/tests/rasterize-pdf.test.mjs" >/dev/null || \
  die "drawing PDF rasterizer tests failed"
node --test "$REPO/deploy/factory-open-design/tests/stage-source-image.test.mjs" >/dev/null || \
  die "drawing source-image tests failed"
node --test "$REPO/deploy/factory-open-design/tests/render-review.test.mjs" >/dev/null || \
  die "drawing review renderer tests failed"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s "$REPO/deploy/factory-open-design/tests" \
  -p 'test_*.py' >/dev/null || \
  die "Factory mail/auth tests failed"

renderer_test_dir="$(mktemp -d /tmp/shinrai-review-renderer.XXXXXX)"
mkdir -p "$renderer_test_dir/.factory/pages/sample"
printf 'png' > "$renderer_test_dir/.factory/pages/sample/page-001.png"
cat >"$renderer_test_dir/.factory/review-data.json" <<'JSON'
{
  "documentId": "renderer-self-test",
  "title": "Renderer self-test",
  "locale": "en",
  "metadata": ["Page 1"],
  "pages": [{"label": "Page 1", "src": ".factory/pages/sample/page-001.png"}],
  "requirements": [{
    "id": "req-1",
    "label": "Width",
    "verbatim": "50 < 60 & safe",
    "normalized": "50 mm",
    "confidence": "high",
    "provenance": "Page 1, drawing",
    "state": "pending"
  }],
  "conflicts": [],
  "decisions": []
}
JSON
(
  cd "$renderer_test_dir"
  node "$DRAWING_REVIEW_RENDERER" \
    --data .factory/review-data.json \
    --output renderer-self-test-drawing-review.html >/dev/null
)
grep -q 'function applyAllState' "$renderer_test_dir/renderer-self-test-drawing-review.html" || \
  die "drawing review renderer removed deterministic state transitions"
grep -q '\\u003c' "$renderer_test_dir/renderer-self-test-drawing-review.html" || \
  die "drawing review renderer did not escape inline source text"
rm -rf "$renderer_test_dir"

for key in OD_API_TOKEN OPEN_DESIGN_ALLOWED_ORIGINS FACTORY_MAIL_INTERNAL_TOKEN; do
  grep -qE "^${key}=.+" "$ENV_FILE" || die "$key is missing or empty in $ENV_FILE"
done
mail_env_count="$(grep -Ec '^FACTORY_MAIL_IMAP_(HOST|USERNAME|PASSWORD)=.+' "$ENV_FILE" || true)"
[[ "$mail_env_count" -eq 0 || "$mail_env_count" -eq 3 ]] || \
  die "FACTORY_MAIL_IMAP_HOST, USERNAME, and PASSWORD must be configured together"
gmail_user_count="$(grep -Ec '^FACTORY_MAIL_GMAIL_USER=.+' "$ENV_FILE" || true)"
gmail_access_count="$(grep -Ec '^FACTORY_MAIL_GMAIL_ACCESS_TOKEN=.+' "$ENV_FILE" || true)"
gmail_refresh_count="$(grep -Ec '^FACTORY_MAIL_GMAIL_(CLIENT_ID|CLIENT_SECRET|REFRESH_TOKEN)=.+' "$ENV_FILE" || true)"
[[ "$gmail_refresh_count" -eq 0 || "$gmail_refresh_count" -eq 3 ]] || \
  die "Gmail refresh credentials must be configured together"
if [[ "$gmail_user_count" -eq 0 && ( "$gmail_access_count" -ne 0 || "$gmail_refresh_count" -ne 0 ) ]]; then
  die "FACTORY_MAIL_GMAIL_USER is required when Gmail credentials are configured"
fi
if [[ "$gmail_user_count" -eq 1 && "$gmail_access_count" -eq 0 && "$gmail_refresh_count" -ne 3 ]]; then
  die "Gmail requires an access token or a complete refresh credential set"
fi

BACKUP_SCRIPT="$REPO/ops/ws-factory-open-design-backup.sh"
if [[ -x "$BACKUP_SCRIPT" ]]; then
  "$BACKUP_SCRIPT"
fi

build_context="$(mktemp -d /tmp/shinrai-factory-open-design.XXXXXX)"
cleanup() { rm -rf "$build_context"; }
trap cleanup EXIT
git -C "$REPO/projects/Factory" archive "$EXPECTED_SHA" | tar -x -C "$build_context"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$EDITION_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$MAIL_EDITION_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$MAIL_EDITION_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$ROUTING_EDITION_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$ROUTING_EDITION_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$ROUTING_REFRESH_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$ROUTING_REFRESH_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$PATH_AUTH_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$PATH_AUTH_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$MOBILE_SETTINGS_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$MOBILE_SETTINGS_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$API_BASE_PATH_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$API_BASE_PATH_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$PROJECT_WORKFLOW_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$PROJECT_WORKFLOW_PATCH"

log "building pinned Open Design engine with the SHINRAI Factory edition"
docker build \
  --build-arg NEXT_PUBLIC_SHINRAI_FACTORY_EDITION=1 \
  --file "$build_context/deploy/Dockerfile" \
  --tag "$UPSTREAM_IMAGE" \
  "$build_context"

# Caddy loads this mounted configuration only at process start. Recreate the
# isolated model bridge even when its Compose service definition is unchanged.
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" \
  up -d --force-recreate --no-deps factory-llm-proxy
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build --remove-orphans

installed_opencode="$(docker exec shinrai-factory-open-design opencode --version)"
[[ "$installed_opencode" == "$OPENCODE_VERSION" ]] || \
  die "OpenCode version mismatch: $installed_opencode"

factory_model_contract="$(docker exec shinrai-factory-open-design node -e '
  const config = JSON.parse(process.env.OPENCODE_CONFIG_CONTENT || "{}");
  const model = config.provider?.shinrai?.models?.["qwen35-9b-vision"] || {};
  process.stdout.write([
    String(model.options?.cache_prompt),
    (model.modalities?.input || []).join(","),
    (model.modalities?.output || []).join(","),
  ].join("|"));
')"
[[ "$factory_model_contract" == "false|text,image|text" ]] || \
  die "Factory model must use uncached multimodal requests: $factory_model_contract"

factory_model_selection="$(docker exec shinrai-factory-open-design node -e '
  const headers = {
    Authorization: `Bearer ${process.env.OD_API_TOKEN}`,
    "Content-Type": "application/json",
  };
  (async () => {
    const currentResponse = await fetch("http://127.0.0.1:7456/api/app-config", { headers });
    if (!currentResponse.ok) throw new Error(`GET app-config HTTP ${currentResponse.status}`);
    const current = (await currentResponse.json()).config || {};
    const next = {
      ...current,
      agentId: "opencode",
      agentModels: {
        ...(current.agentModels || {}),
        opencode: {
          ...(current.agentModels?.opencode || {}),
          model: "shinrai/qwen35-9b-vision",
        },
      },
    };
    const updateResponse = await fetch("http://127.0.0.1:7456/api/app-config", {
      method: "PUT",
      headers,
      body: JSON.stringify(next),
    });
    if (!updateResponse.ok) throw new Error(`PUT app-config HTTP ${updateResponse.status}`);
    const updated = (await updateResponse.json()).config || {};
    process.stdout.write(String(updated.agentModels?.opencode?.model || ""));
  })().catch((error) => {
    console.error(error.message);
    process.exit(1);
  });
')"
[[ "$factory_model_selection" == "shinrai/qwen35-9b-vision" ]] || \
  die "Factory model selection migration failed: $factory_model_selection"

factory_networks="$(docker inspect shinrai-factory-open-design --format '{{json .NetworkSettings.Networks}}' | node -e '
  let raw = "";
  process.stdin.on("data", (chunk) => { raw += chunk; });
  process.stdin.on("end", () => {
    const networks = Object.keys(JSON.parse(raw));
    process.stdout.write(networks.join(","));
  });
')"
[[ "$factory_networks" == *factory-open-design-net && "$factory_networks" != *,* ]] || \
  die "Factory app must be attached only to its internal network: $factory_networks"

mail_networks="$(docker inspect shinrai-factory-mail-intake --format '{{json .NetworkSettings.Networks}}' | node -e '
  let raw = "";
  process.stdin.on("data", (chunk) => { raw += chunk; });
  process.stdin.on("end", () => {
    process.stdout.write(Object.keys(JSON.parse(raw)).sort().join(","));
  });
')"
[[ "$mail_networks" == *factory-mail-egress* && "$mail_networks" == *factory-open-design-net* && "$mail_networks" != *shinrai-net* && "$mail_networks" != *llm-stack-net* ]] || \
  die "Factory mail intake has an invalid network boundary: $mail_networks"

if docker exec shinrai-factory-open-design node -e '
  const timeout = AbortSignal.timeout(3000);
  fetch("https://example.com", { signal: timeout })
    .then(() => process.exit(0))
    .catch(() => process.exit(1));
' >/dev/null 2>&1; then
  die "Factory app has unexpected direct internet egress"
fi

model_ids="$(docker exec shinrai-factory-open-design node -e '
  fetch("http://factory-llm-proxy:8080/v1/models")
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    })
    .then((payload) => {
      const ids = (payload.data || []).map((model) => String(model.id || "")).filter(Boolean);
      process.stdout.write(ids.join(","));
    })
    .catch((error) => {
      console.error(error.message);
      process.exit(1);
    });
')"
[[ ",$model_ids," == *,qwen35-9b-vision,* ]] || \
  die "SHINRAI local model is unavailable through the isolated bridge: $model_ids"

configured_models="$(docker exec shinrai-factory-open-design opencode models 2>/dev/null | sed '/^[[:space:]]*$/d')"
[[ "$configured_models" == "shinrai/qwen35-9b-vision" ]] || \
  die "unexpected OpenCode model catalogue: $configured_models"

for removed_catalogue in \
  /app/assets/community-pets \
  /app/craft \
  /app/design-systems \
  /app/plugins \
  /app/prompt-templates; do
  if docker exec shinrai-factory-open-design test -e "$removed_catalogue"; then
    die "unnecessary upstream catalogue remains: $removed_catalogue"
  fi
done

healthy=0
for _ in $(seq 1 60); do
  if docker exec shinrai-factory-open-design node -e '
    fetch("http://127.0.0.1:7456/api/health")
      .then((response) => process.exit(response.ok ? 0 : 1))
      .catch(() => process.exit(1));
  ' >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 2
done

if [[ "$healthy" -ne 1 ]]; then
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps
  die "health check timed out"
fi

mail_ready=0
mail_ready_payload=""
for _ in $(seq 1 60); do
  mail_ready_payload="$(
    docker exec shinrai-factory-mail-intake \
      wget -qO- http://127.0.0.1:7460/ready 2>/dev/null || true
  )"
  if FACTORY_MAIL_READY_PAYLOAD="$mail_ready_payload" node -e '
    try {
      const payload = JSON.parse(process.env.FACTORY_MAIL_READY_PAYLOAD || "{}");
      if (payload.ready !== true) process.exit(1);
    } catch {
      process.exit(1);
    }
  '; then
    mail_ready=1
    break
  fi
  sleep 2
done

if [[ "$mail_ready" -ne 1 ]]; then
  docker logs --tail 80 shinrai-factory-mail-intake >&2 || true
  die "mail intake readiness check timed out: $mail_ready_payload"
fi

identity_html="$(docker exec shinrai-factory-open-design node -e '
  fetch("http://127.0.0.1:7456/factory/")
    .then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.text();
    })
    .then((body) => process.stdout.write(body))
    .catch((error) => {
      console.error(error.message);
      process.exit(1);
    });
')"
if ! grep -q 'SHINRAI Factory' <<<"$identity_html"; then
  die "Factory edition identity is missing from the rendered application"
fi

runtime_skill_attestation="$(
  docker exec -i \
    -e "FACTORY_EXPECTED_SKILL_ATTESTATION=$expected_skill_attestation" \
    shinrai-factory-open-design node - <<'NODE'
const expected = JSON.parse(process.env.FACTORY_EXPECTED_SKILL_ATTESTATION || '[]');

async function readJson(path) {
  const response = await fetch(`http://127.0.0.1:7456${path}`);
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

async function main() {
  // This intentionally omits Authorization. The daemon permits loopback
  // desktop traffic, so the attestation must remain correct on that path.
  const listing = await readJson('/api/skills');
  const listed = Array.isArray(listing) ? listing : (listing.skills || []);
  const listedIds = listed.map((skill) => String(skill.id || '')).filter(Boolean).sort();
  const expectedIds = expected.map((skill) => skill.id).sort();
  if (JSON.stringify(listedIds) !== JSON.stringify(expectedIds)) {
    throw new Error(`unexpected Factory skill catalogue: ${listedIds.join(',')}`);
  }

  const actual = [];
  for (const expectedSkill of expected) {
    const skill = await readJson(`/api/skills/${encodeURIComponent(expectedSkill.id)}`);
    if (skill.id !== expectedSkill.id) throw new Error(`skill id changed: ${expectedSkill.id}`);
    if (skill.source !== expectedSkill.source) throw new Error(`skill source changed: ${expectedSkill.id}`);
    if (skill.contentHash !== expectedSkill.contentHash) throw new Error(`skill content changed: ${expectedSkill.id}`);
    if (typeof skill.body !== 'string' || skill.body.length === 0) {
      throw new Error(`skill body is unavailable: ${expectedSkill.id}`);
    }
    actual.push({ id: skill.id, source: skill.source, contentHash: skill.contentHash });
  }
  process.stdout.write(JSON.stringify(actual));
}

main().catch((error) => {
  console.error(error.message);
  process.exit(1);
});
NODE
)" || die "Factory skill source/content attestation failed"
log "attested active Factory skills: $runtime_skill_attestation"

mail_status="$(docker exec shinrai-factory-open-design node -e '
  fetch("http://127.0.0.1:7456/api/factory/mail/status")
    .then(async (response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      process.stdout.write(`${typeof payload.messageCount}|${typeof payload.imapConfigured}`);
    })
    .catch((error) => { console.error(error.message); process.exit(1); });
')"
[[ "$mail_status" == "number|boolean" ]] || \
  die "Factory mail route contract is invalid: $mail_status"

catalog_contract="$(docker exec shinrai-factory-open-design node -e '
  Promise.all([
    fetch("http://127.0.0.1:7456/api/factory/mail/catalog"),
    fetch("http://127.0.0.1:7456/api/factory/mail/status"),
  ])
    .then(async ([catalogResponse, statusResponse]) => {
      if (!catalogResponse.ok || !statusResponse.ok) {
        throw new Error(`catalog=${catalogResponse.status} status=${statusResponse.status}`);
      }
      const catalog = await catalogResponse.json();
      const status = await statusResponse.json();
      process.stdout.write(`${Array.isArray(catalog.clients)}|${typeof status.needsRoutingCount}|${typeof status.queuedIndexCount}`);
    })
    .catch((error) => { console.error(error.message); process.exit(1); });
')"
[[ "$catalog_contract" == "true|number|number" ]] || \
  die "Factory catalog route contract is invalid: $catalog_contract"

factory_surface="$(docker exec shinrai-factory-open-design node -e '
  const headers = { Authorization: `Bearer ${process.env.OD_API_TOKEN}` };
  Promise.all([
    fetch("http://127.0.0.1:7456/api/agents", { headers }).then((response) => response.json()),
    fetch("http://127.0.0.1:7456/api/plugins", { headers }).then((response) => response.json()),
  ])
    .then(([agentPayload, pluginPayload]) => {
      const agents = agentPayload.agents || [];
      const agentIds = agents.map((agent) => String(agent.id || "")).filter(Boolean);
      const modelIds = agents.flatMap((agent) => agent.models || []).map((model) => String(model.id || "")).filter(Boolean);
      const pluginCount = Array.isArray(pluginPayload.plugins) ? pluginPayload.plugins.length : -1;
      process.stdout.write(`${agentIds.join(",")}|${modelIds.join(",")}|${pluginCount}`);
    })
    .catch((error) => {
      console.error(error.message);
      process.exit(1);
    });
')"
[[ "$factory_surface" == "opencode|shinrai/qwen35-9b-vision|0" ]] || \
  die "unexpected Factory agent/plugin surface: $factory_surface"

if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
  sudo install -m 0755 "$BACKUP_SCRIPT" /usr/local/bin/factory-open-design-backup.sh
  sudo install -d -m 0755 /etc/systemd/system/campus-backup.service.d
  printf '%s\n' \
    '[Service]' \
    'ExecStartPre=-/usr/local/bin/factory-open-design-backup.sh' \
    | sudo tee /etc/systemd/system/campus-backup.service.d/factory-open-design.conf >/dev/null
  sudo systemctl daemon-reload
else
  log "WARN: could not install the campus-backup hook without passwordless sudo"
fi

"$BACKUP_SCRIPT"
log "healthy at upstream commit $EXPECTED_SHA with OpenCode $OPENCODE_VERSION"
