#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${FACTORY_OPEN_DESIGN_ENV:-/home/dev/.shinrai/factory-open-design.env}"
COMPOSE_FILE="$REPO/deploy/factory-open-design/docker-compose.yml"
EXPECTED_SHA="4567a0d57557b29eb79ef1f7a40826f2b801d982"
UPSTREAM_IMAGE="shinrai-factory-open-design-upstream:4567a0d"
OPENCODE_VERSION="1.17.18"
GROK_BUILD_REF="b189869b7755d2b482969acf6c92da3ecfeffd36"
EDITION_PATCH="$REPO/deploy/factory-open-design/patches/0001-shinrai-factory-edition.patch"
MAIL_EDITION_PATCH="$REPO/deploy/factory-open-design/patches/0002-factory-mail-intake.patch"
ROUTING_EDITION_PATCH="$REPO/deploy/factory-open-design/patches/0003-factory-routing-catalog.patch"
ROUTING_REFRESH_PATCH="$REPO/deploy/factory-open-design/patches/0004-factory-routing-refresh.patch"
PATH_AUTH_PATCH="$REPO/deploy/factory-open-design/patches/0005-factory-path-auth.patch"
MOBILE_SETTINGS_PATCH="$REPO/deploy/factory-open-design/patches/0006-factory-mobile-settings.patch"
API_BASE_PATH_PATCH="$REPO/deploy/factory-open-design/patches/0007-factory-api-base-path.patch"
PROJECT_WORKFLOW_PATCH="$REPO/deploy/factory-open-design/patches/0008-factory-project-workflow.patch"
MODEL_READINESS_PATCH="$REPO/deploy/factory-open-design/patches/0009-factory-model-readiness.patch"
TERMINAL_STATUS_PATCH="$REPO/deploy/factory-open-design/patches/0010-factory-terminal-status.patch"
DEPENDENCY_SECURITY_PATCH="$REPO/deploy/factory-open-design/patches/0011-factory-dependency-security.patch"
GENIUS_CAD_PATCH="$REPO/deploy/factory-open-design/patches/0012-factory-genius-cad.patch"
PREPARED_PROJECT_OPEN_PATCH="$REPO/deploy/factory-open-design/patches/0013-factory-prepared-project-open.patch"
CORPUS_IMPORT_PATCH="$REPO/deploy/factory-open-design/patches/0014-factory-corpus-import.patch"
CAD_FOLLOWUP_ROUTING_PATCH="$REPO/deploy/factory-open-design/patches/0015-factory-cad-followup-routing.patch"
UI_CAD_RENDERING_PATCH="$REPO/deploy/factory-open-design/patches/0016-factory-ui-cad-rendering.patch"
DIRECT_ARTIFACT_URL_ROUTING_PATCH="$REPO/deploy/factory-open-design/patches/0017-factory-direct-artifact-url-routing.patch"
GROK_BUILD_PRIMARY_PATCH="$REPO/deploy/factory-open-design/patches/0018-factory-grok-build-primary.patch"
GROK_BUILD_SOURCE_REVISION="$REPO/deploy/factory-open-design/grok/SOURCE_REVISION"
GROK_BUILD_CONFIG="$REPO/deploy/factory-open-design/grok/config.toml"
AGENTIC_CHAT_PROFILE_TOOL="$REPO/ops/agentic-chat-profiles.mjs"
DRAWING_REVIEW_TEMPLATE="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/template.html"
DRAWING_REVIEW_RENDERER="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/render-review.mjs"
DRAWING_PDF_RASTERIZER="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/rasterize-pdf.mjs"
DRAWING_IMAGE_STAGER="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/stage-source-image.mjs"
DRAWING_RECONSTRUCTOR="$REPO/deploy/factory-open-design/skills/shinrai-drawing-reconstruction/assets/reconstruct-review.mjs"
SKILLS_DIR="$REPO/deploy/factory-open-design/skills"
EXPECTED_SKILLS="shinrai-drawing-reconstruction,shinrai-engineering-review,shinrai-factory-orchestrator,shinrai-parametric-cad"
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
[[ -f "$MODEL_READINESS_PATCH" ]] || die "Factory model readiness patch missing: $MODEL_READINESS_PATCH"
[[ -f "$TERMINAL_STATUS_PATCH" ]] || die "Factory terminal status patch missing: $TERMINAL_STATUS_PATCH"
[[ -f "$DEPENDENCY_SECURITY_PATCH" ]] || die "Factory dependency security patch missing: $DEPENDENCY_SECURITY_PATCH"
[[ -f "$GENIUS_CAD_PATCH" ]] || die "Factory genius CAD patch missing: $GENIUS_CAD_PATCH"
[[ -f "$PREPARED_PROJECT_OPEN_PATCH" ]] || die "Factory prepared-project open patch missing: $PREPARED_PROJECT_OPEN_PATCH"
[[ -f "$CORPUS_IMPORT_PATCH" ]] || die "Factory corpus import patch missing: $CORPUS_IMPORT_PATCH"
[[ -f "$CAD_FOLLOWUP_ROUTING_PATCH" ]] || die "Factory CAD follow-up routing patch missing: $CAD_FOLLOWUP_ROUTING_PATCH"
[[ -f "$UI_CAD_RENDERING_PATCH" ]] || die "Factory UI CAD rendering patch missing: $UI_CAD_RENDERING_PATCH"
[[ -f "$DIRECT_ARTIFACT_URL_ROUTING_PATCH" ]] || die "Factory direct artifact URL routing patch missing: $DIRECT_ARTIFACT_URL_ROUTING_PATCH"
[[ -f "$GROK_BUILD_PRIMARY_PATCH" ]] || die "Factory Grok Build primary patch missing: $GROK_BUILD_PRIMARY_PATCH"
[[ -f "$GROK_BUILD_SOURCE_REVISION" ]] || die "Factory Grok Build source revision missing: $GROK_BUILD_SOURCE_REVISION"
[[ -f "$GROK_BUILD_CONFIG" ]] || die "Factory Grok Build config missing: $GROK_BUILD_CONFIG"
[[ -f "$AGENTIC_CHAT_PROFILE_TOOL" ]] || die "agentic chat profile tool missing: $AGENTIC_CHAT_PROFILE_TOOL"
[[ "$(tr -d '[:space:]' < "$GROK_BUILD_SOURCE_REVISION")" == "$GROK_BUILD_REF" ]] || \
  die "Factory Grok Build source revision does not match pinned deploy revision"
node "$AGENTIC_CHAT_PROFILE_TOOL" validate --root "$REPO" --product factory >/dev/null || \
  die "Factory agentic chat profile contract failed"
[[ -f "$DRAWING_REVIEW_TEMPLATE" ]] || die "drawing review template missing: $DRAWING_REVIEW_TEMPLATE"
[[ -f "$DRAWING_REVIEW_RENDERER" ]] || die "drawing review renderer missing: $DRAWING_REVIEW_RENDERER"
[[ -f "$DRAWING_PDF_RASTERIZER" ]] || die "drawing PDF rasterizer missing: $DRAWING_PDF_RASTERIZER"
[[ -f "$DRAWING_IMAGE_STAGER" ]] || die "drawing image stager missing: $DRAWING_IMAGE_STAGER"
[[ -f "$DRAWING_RECONSTRUCTOR" ]] || die "drawing reconstruction runner missing: $DRAWING_RECONSTRUCTOR"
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
git -C "$REPO/projects/Factory" apply --check --unidiff-zero --recount "$GROK_BUILD_PRIMARY_PATCH" >/dev/null 2>&1 && \
  die "Factory Grok Build patch must apply after the prior Factory edition patches"

node --test "$REPO/deploy/factory-open-design/tests/deploy-contract.test.mjs" >/dev/null || \
  die "Factory deploy contract tests failed"
node --test "$REPO/deploy/factory-open-design/tests/rasterize-pdf.test.mjs" >/dev/null || \
  die "drawing PDF rasterizer tests failed"
node --test "$REPO/deploy/factory-open-design/tests/stage-source-image.test.mjs" >/dev/null || \
  die "drawing source-image tests failed"
node --test "$REPO/deploy/factory-open-design/tests/render-review.test.mjs" >/dev/null || \
  die "drawing review renderer tests failed"
node --test "$REPO/deploy/factory-open-design/tests/reconstruct-review.test.mjs" >/dev/null || \
  die "drawing reconstruction runner tests failed"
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

for key in \
  OD_API_TOKEN OPEN_DESIGN_ALLOWED_ORIGINS FACTORY_PUBLIC_HOSTNAME FACTORY_MAIL_INTERNAL_TOKEN FACTORY_INDEXER_TOKEN \
  FACTORY_AUTH_SECRETS_DIR FACTORY_AUTH_OPERATOR_EMAIL FACTORY_AUTH_ORIGIN \
  FACTORY_CAD_EXECUTOR_TOKEN FACTORY_CAD_VERIFY_TOKEN \
  FACTORY_LLAMACPP_IMAGE FACTORY_MODEL_ROOT FACTORY_GENIUS_MODEL_PATH \
  FACTORY_GENIUS_MMPROJ_PATH FACTORY_EMBED_MODEL_PATH FACTORY_RERANK_MODEL_PATH \
  FACTORY_GBRAIN_TENANT_ID; do
  grep -qE "^${key}=.+" "$ENV_FILE" || die "$key is missing or empty in $ENV_FILE"
done
grep -qE '^FACTORY_CORPUS_HOST_ROOT=.+' "$ENV_FILE" || \
  die "FACTORY_CORPUS_HOST_ROOT is missing or empty in $ENV_FILE"
factory_corpus_host_root="$(sed -n 's/^FACTORY_CORPUS_HOST_ROOT=//p' "$ENV_FILE" | tail -n 1)"
[[ "$factory_corpus_host_root" = /* && "$factory_corpus_host_root" != "/" ]] || \
  die "FACTORY_CORPUS_HOST_ROOT must be a non-root absolute path"
[[ -d "$factory_corpus_host_root" && ! -L "$factory_corpus_host_root" && -r "$factory_corpus_host_root" ]] || \
  die "FACTORY_CORPUS_HOST_ROOT must be a readable non-symlink directory"
factory_corpus_host_root="$(realpath "$factory_corpus_host_root")"
export FACTORY_CORPUS_HOST_ROOT="$factory_corpus_host_root"
factory_genius_reasoning_budget="$(sed -n 's/^FACTORY_GENIUS_REASONING_BUDGET=//p' "$ENV_FILE" | tail -n 1)"
factory_genius_reasoning_budget="${factory_genius_reasoning_budget:-1024}"
[[ "$factory_genius_reasoning_budget" =~ ^[0-9]+$ ]] || \
  die "FACTORY_GENIUS_REASONING_BUDGET must be an integer from 128 through 4096"
(( factory_genius_reasoning_budget >= 128 && factory_genius_reasoning_budget <= 4096 )) || \
  die "FACTORY_GENIUS_REASONING_BUDGET must be an integer from 128 through 4096"
export FACTORY_GENIUS_REASONING_BUDGET="$factory_genius_reasoning_budget"
factory_auth_secrets_dir="$(sed -n 's/^FACTORY_AUTH_SECRETS_DIR=//p' "$ENV_FILE" | tail -n 1)"
[[ -n "$factory_auth_secrets_dir" && -d "$factory_auth_secrets_dir" && ! -L "$factory_auth_secrets_dir" ]] || \
  die "FACTORY_AUTH_SECRETS_DIR must be a private non-symlink directory"
[[ "$(stat -c '%a' "$factory_auth_secrets_dir")" == "700" && "$(stat -c '%u' "$factory_auth_secrets_dir")" == "1001" ]] || \
  die "FACTORY_AUTH_SECRETS_DIR must be mode 0700 and owned by uid 1001"
for factory_secret in operator-password session-signing-key cad-approval-signing-key; do
  factory_secret_path="$factory_auth_secrets_dir/$factory_secret"
  if ! sudo -n test -f "$factory_secret_path" || sudo -n test -L "$factory_secret_path"; then
    die "Factory auth secret is missing or unsafe: $factory_secret"
  fi
  [[ "$(sudo -n stat -c '%a' "$factory_secret_path")" == "600" ]] || \
    die "Factory auth secret must be mode 0600: $factory_secret"
  [[ "$(sudo -n stat -c '%u' "$factory_secret_path")" == "1001" ]] || \
    die "Factory auth secret must be owned by uid 1001: $factory_secret"
done
factory_public_hostname="$(sed -n 's/^FACTORY_PUBLIC_HOSTNAME=//p' "$ENV_FILE" | tail -n 1)"
factory_auth_origin="$(sed -n 's/^FACTORY_AUTH_ORIGIN=//p' "$ENV_FILE" | tail -n 1)"
factory_allowed_origins="$(sed -n 's/^OPEN_DESIGN_ALLOWED_ORIGINS=//p' "$ENV_FILE" | tail -n 1)"
[[ "$factory_public_hostname" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] || \
  die "FACTORY_PUBLIC_HOSTNAME must be one DNS hostname"
[[ "$factory_auth_origin" == "https://$factory_public_hostname" ]] || \
  die "FACTORY_AUTH_ORIGIN must equal https://FACTORY_PUBLIC_HOSTNAME"
[[ "$factory_allowed_origins" == "https://$factory_public_hostname" ]] || \
  die "OPEN_DESIGN_ALLOWED_ORIGINS must equal https://FACTORY_PUBLIC_HOSTNAME"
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
if grep -qE '^FACTORY_MAIL_IMAP_HOST=.+' "$ENV_FILE" && ! grep -qE '^FACTORY_MAIL_ALLOWED_IMAP_HOSTS=.+' "$ENV_FILE"; then
  die "FACTORY_MAIL_ALLOWED_IMAP_HOSTS is required when IMAP is configured"
fi

# This package has its own GPU model processes.  Never attempt a silent
# co-residency cutover with a running Corporate/Education model stack: the
# current host has one GPU and this must be a planned client-package deploy.
factory_allow_shared_gpu="$(sed -n 's/^FACTORY_ALLOW_SHARED_GPU_CORESIDENCY=//p' "$ENV_FILE" | tail -n 1)"
if docker inspect -f '{{.State.Running}}' llm-genius 2>/dev/null | grep -qx true; then
  if [[ "${FACTORY_ALLOW_SHARED_GPU_CORESIDENCY:-${factory_allow_shared_gpu:-0}}" != "1" ]]; then
    die "shared llm-genius is running; set FACTORY_ALLOW_SHARED_GPU_CORESIDENCY=1 only for an explicit GPU coexistence deployment"
  fi
  log "explicit GPU coexistence enabled; Factory still uses separate model processes, mounts, networks, and credentials"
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
git -C "$build_context" apply --check --unidiff-zero --recount "$MODEL_READINESS_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$MODEL_READINESS_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$TERMINAL_STATUS_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$TERMINAL_STATUS_PATCH"
git -C "$build_context" apply --check "$DEPENDENCY_SECURITY_PATCH"
git -C "$build_context" apply --whitespace=error-all "$DEPENDENCY_SECURITY_PATCH"
git -C "$build_context" apply --check "$GENIUS_CAD_PATCH"
git -C "$build_context" apply --whitespace=error-all "$GENIUS_CAD_PATCH"
git -C "$build_context" apply --check "$PREPARED_PROJECT_OPEN_PATCH"
git -C "$build_context" apply --whitespace=error-all "$PREPARED_PROJECT_OPEN_PATCH"
git -C "$build_context" apply --check "$CORPUS_IMPORT_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CORPUS_IMPORT_PATCH"
git -C "$build_context" apply --check "$CAD_FOLLOWUP_ROUTING_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CAD_FOLLOWUP_ROUTING_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$UI_CAD_RENDERING_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$UI_CAD_RENDERING_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$DIRECT_ARTIFACT_URL_ROUTING_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$DIRECT_ARTIFACT_URL_ROUTING_PATCH"
git -C "$build_context" apply --check --unidiff-zero --recount "$GROK_BUILD_PRIMARY_PATCH"
git -C "$build_context" apply --unidiff-zero --recount --whitespace=error-all "$GROK_BUILD_PRIMARY_PATCH"

log "building pinned Open Design engine with the SHINRAI Factory edition"
docker build \
  --build-arg NEXT_PUBLIC_SHINRAI_FACTORY_EDITION=1 \
  --file "$build_context/deploy/Dockerfile" \
  --tag "$UPSTREAM_IMAGE" \
  "$build_context"

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build --remove-orphans
# Caddy can retain stale Docker upstream state when Compose replaces the app or
# auth gateway without changing the proxy definitions. Recreate both edge hops
# after their dependencies so a completed deploy is immediately usable.
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --force-recreate --no-deps \
  factory-open-design-proxy
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --force-recreate --no-deps \
  factory-public-edge

installed_opencode="$(docker exec shinrai-factory-open-design opencode --version)"
[[ "$installed_opencode" == "$OPENCODE_VERSION" ]] || \
  die "OpenCode version mismatch: $installed_opencode"

installed_grok="$(docker exec shinrai-factory-open-design grok --version)"
[[ -n "$installed_grok" ]] || die "Grok Build binary is not invocable"
installed_grok_revision="$(docker exec shinrai-factory-open-design cat /usr/share/shinrai-factory-grok/SOURCE_REVISION)"
[[ "$installed_grok_revision" == "$GROK_BUILD_REF" ]] || \
  die "Grok Build source revision mismatch: $installed_grok_revision"
docker exec shinrai-factory-open-design grok agent --help >/dev/null || \
  die "Grok Build ACP agent command is unavailable"

factory_model_contract="$(docker exec shinrai-factory-open-design node -e '
  const config = JSON.parse(process.env.OPENCODE_CONFIG_CONTENT || "{}");
  const model = config.provider?.shinrai?.models?.["shinrai-genius"] || {};
  process.stdout.write([
    String(model.options?.cache_prompt),
    (model.modalities?.input || []).join(","),
    (model.modalities?.output || []).join(","),
  ].join("|"));
')"
[[ "$factory_model_contract" == "true|text,image|text" ]] || \
  die "Factory model must reuse the stable multimodal tool-loop prefix: $factory_model_contract"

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
      agentId: "grok-build",
      agentModels: {
        ...(current.agentModels || {}),
        "grok-build": {
          ...(current.agentModels?.["grok-build"] || {}),
          model: "shinrai-genius",
        },
        opencode: {
          ...(current.agentModels?.opencode || {}),
          model: "shinrai/shinrai-genius",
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
    process.stdout.write([
      String(updated.agentId || ""),
      String(updated.agentModels?.["grok-build"]?.model || ""),
    ].join("|"));
  })().catch((error) => {
    console.error(error.message);
    process.exit(1);
  });
')"
[[ "$factory_model_selection" == "grok-build|shinrai-genius" ]] || \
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

factory_llm_networks="$(docker inspect shinrai-factory-llm --format '{{json .NetworkSettings.Networks}}' | node -e '
  let raw = "";
  process.stdin.on("data", (chunk) => { raw += chunk; });
  process.stdin.on("end", () => process.stdout.write(Object.keys(JSON.parse(raw)).sort().join(",")));
')"
[[ "$factory_llm_networks" == *factory-ai-net* && "$factory_llm_networks" != *shinrai-net* && "$factory_llm_networks" != *llm-stack-net* ]] || \
  die "Factory LLM has an invalid independent network boundary: $factory_llm_networks"
factory_gbrain_networks="$(docker inspect shinrai-factory-gbrain --format '{{json .NetworkSettings.Networks}}' | node -e '
  let raw = "";
  process.stdin.on("data", (chunk) => { raw += chunk; });
  process.stdin.on("end", () => process.stdout.write(Object.keys(JSON.parse(raw)).sort().join(",")));
')"
[[ "$factory_gbrain_networks" == *factory-ai-net* && "$factory_gbrain_networks" == *factory-open-design-net* && "$factory_gbrain_networks" != *shinrai-net* && "$factory_gbrain_networks" != *llm-stack-net* ]] || \
  die "Factory GBrain has an invalid independent network boundary: $factory_gbrain_networks"
factory_cad_networks="$(docker inspect shinrai-factory-cad-executor --format '{{json .NetworkSettings.Networks}}' | node -e '
  let raw = "";
  process.stdin.on("data", (chunk) => { raw += chunk; });
  process.stdin.on("end", () => process.stdout.write(Object.keys(JSON.parse(raw)).sort().join(",")));
')"
[[ "$factory_cad_networks" == *factory-open-design-net* && "$factory_cad_networks" != *,* ]] || \
  die "Factory CAD executor must be attached only to its internal network: $factory_cad_networks"
cadquery_version="$(docker exec shinrai-factory-cad-executor python3 -c 'import cadquery; print(cadquery.__version__)')"
[[ "$cadquery_version" == "2.8.0" ]] || die "unexpected CadQuery version: $cadquery_version"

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
[[ ",$model_ids," == *,shinrai-genius,* ]] || \
  die "SHINRAI local model is unavailable through the isolated bridge: $model_ids"

configured_models="$(docker exec shinrai-factory-open-design opencode models 2>/dev/null | sed '/^[[:space:]]*$/d')"
[[ "$configured_models" == "shinrai/shinrai-genius" ]] || \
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
[[ "$factory_surface" == "grok-build,opencode|shinrai-genius,shinrai/shinrai-genius|0" ]] || \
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
log "healthy at upstream commit $EXPECTED_SHA with Grok Build $installed_grok (source $GROK_BUILD_REF); OpenCode $OPENCODE_VERSION remains an explicit fallback"
