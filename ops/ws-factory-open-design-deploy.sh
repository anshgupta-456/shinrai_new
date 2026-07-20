#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_REPO:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${FACTORY_OPEN_DESIGN_ENV:-/home/dev/.shinrai/factory-open-design.env}"
COMPOSE_FILE="$REPO/deploy/factory-open-design/docker-compose.yml"
UMBRELLA_COMPOSE_FILE="$REPO/deploy/factory-open-design/docker-compose.umbrella.yml"
EXPECTED_SHA="4567a0d57557b29eb79ef1f7a40826f2b801d982"
UPSTREAM_IMAGE="shinrai-factory-open-design-upstream:4567a0d"
GROK_BUILD_REF="8adf9013a0929e5c7f1d4e849492d2387837a28d"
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
SHINRAI_PROVENANCE_PATCH="$REPO/deploy/factory-open-design/patches/0019-factory-shinrai-provenance.patch"
GROK_BUILD_ONLY_PATCH="$REPO/deploy/factory-open-design/patches/0020-factory-grok-build-only.patch"
AGENT_EXPERIENCE_PATCH="$REPO/deploy/factory-open-design/patches/0021-factory-agent-experience.patch"
ERROR_SANITIZER_PATCH="$REPO/deploy/factory-open-design/patches/0022-factory-shinrai-error-sanitizer.patch"
HOME_AGENT_RAIL_PATCH="$REPO/deploy/factory-open-design/patches/0023-factory-home-agent-rail.patch"
CODEX_GRADE_AGENT_UI_PATCH="$REPO/deploy/factory-open-design/patches/0024-factory-codex-grade-agent-ui.patch"
CODEX_GRADE_RUN_CARD_PATCH="$REPO/deploy/factory-open-design/patches/0025-factory-codex-grade-run-card.patch"
CODEX_LIKE_AGENT_SURFACE_PATCH="$REPO/deploy/factory-open-design/patches/0026-factory-codex-like-agent-surface.patch"
ACP_CONTROL_EVENT_REDACTION_PATCH="$REPO/deploy/factory-open-design/patches/0027-factory-acp-control-event-redaction.patch"
HUMAN_READABLE_MCP_CARDS_PATCH="$REPO/deploy/factory-open-design/patches/0028-factory-human-readable-mcp-cards.patch"
PROSE_MCP_NAME_REDACTION_PATCH="$REPO/deploy/factory-open-design/patches/0029-factory-prose-mcp-name-redaction.patch"
MARKDOWN_MCP_NAME_REDACTION_PATCH="$REPO/deploy/factory-open-design/patches/0030-factory-markdown-mcp-name-redaction.patch"
PRODUCT_TOOL_LANGUAGE_PATCH="$REPO/deploy/factory-open-design/patches/0031-factory-product-tool-language.patch"
DISPLAY_ONLY_ERROR_PRESERVATION_PATCH="$REPO/deploy/factory-open-design/patches/0032-factory-display-only-error-preservation.patch"
THINKING_PRODUCT_LANGUAGE_PATCH="$REPO/deploy/factory-open-design/patches/0033-factory-thinking-product-language.patch"
READABLE_GENERIC_TOOL_ERRORS_PATCH="$REPO/deploy/factory-open-design/patches/0034-factory-readable-generic-tool-errors.patch"
SHINRAI_BUILD_ICON_PATH_PATCH="$REPO/deploy/factory-open-design/patches/0035-factory-shinrai-build-icon-path.patch"
DUPLICATE_RUN_FAILURE_PROSE_PATCH="$REPO/deploy/factory-open-design/patches/0036-factory-suppress-duplicate-run-failure-prose.patch"
ACP_SHELL_SIGTERM_SUCCESS_PATCH="$REPO/deploy/factory-open-design/patches/0037-factory-acp-shell-sigterm-success.patch"
HUMAN_CAD_COMPLETION_PATCH="$REPO/deploy/factory-open-design/patches/0038-factory-human-cad-completion.patch"
VERIFIED_PASS_ONLY_PATCH="$REPO/deploy/factory-open-design/patches/0039-factory-verified-pass-only.patch"
CONTINUATION_STATUS_BOUNDARY_PATCH="$REPO/deploy/factory-open-design/patches/0040-factory-continuation-status-boundary.patch"
CAD_REQUEST_ARTIFACT_BINDING_PATCH="$REPO/deploy/factory-open-design/patches/0041-factory-cad-request-artifact-binding.patch"
INTERACTIVE_CAD_VIEWER_PATCH="$REPO/deploy/factory-open-design/patches/0042-factory-interactive-cad-viewer.patch"
BILINGUAL_AGENT_SPACING_PATCH="$REPO/deploy/factory-open-design/patches/0043-factory-bilingual-agent-spacing.patch"
VISIBLE_TEXT_TO_CAD_WORKSPACE_PATCH="$REPO/deploy/factory-open-design/patches/0044-factory-visible-text-to-cad-workspace.patch"
GUIDED_CAD_PIPELINE_PATCH="$REPO/deploy/factory-open-design/patches/0045-factory-guided-cad-pipeline.patch"
GROK_BUILD_SOURCE_REVISION="$REPO/deploy/factory-open-design/grok/SOURCE_REVISION"
GROK_BUILD_CONFIG="$REPO/deploy/factory-open-design/grok/config.toml"
FACTORY_RUNTIME_ATTESTATION_TOOL="$REPO/deploy/factory-open-design/runtime-attestation.mjs"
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

factory_attestation_field() {
  local key="$1"
  FACTORY_RUNTIME_ATTESTATION="$factory_runtime_attestation" node -e '
    const attestation = JSON.parse(process.env.FACTORY_RUNTIME_ATTESTATION || "{}");
    const key = process.argv[1];
    if (!Object.hasOwn(attestation, key)) process.exit(2);
    process.stdout.write(String(attestation[key]));
  ' "$key" || die "Factory runtime attestation field is unavailable: $key"
}

verify_factory_runtime_attestation() {
  local container="shinrai-factory-open-design"
  local image_id actual_attestation label key expected container_value image_value
  image_id="$(docker inspect "$container" --format '{{.Image}}' 2>/dev/null || true)"
  [[ "$image_id" =~ ^sha256:[a-f0-9]{64}$ ]] || \
    die "Factory container does not reference an immutable image ID: $image_id"
  actual_attestation="$(
    docker exec "$container" cat /usr/share/shinrai-factory/runtime-attestation.json 2>/dev/null || true
  )"
  [[ "$actual_attestation" == "$factory_runtime_attestation" ]] || \
    die "live Factory runtime attestation differs from the release source"

  while IFS='|' read -r label key; do
    expected="$(factory_attestation_field "$key")"
    container_value="$(docker inspect "$container" --format "{{ index .Config.Labels \"$label\" }}" 2>/dev/null || true)"
    image_value="$(docker image inspect "$image_id" --format "{{ index .Config.Labels \"$label\" }}" 2>/dev/null || true)"
    [[ "$container_value" == "$expected" ]] || \
      die "Factory container attestation label mismatch: $label"
    [[ "$image_value" == "$expected" ]] || \
      die "Factory immutable image attestation label mismatch: $label"
  done <<'ATTESTATION_LABELS'
com.shristyverse.shinrai.factory.attestation-schema|schema_version
org.opencontainers.image.revision|root_sha
com.shristyverse.shinrai.factory.patch-stack-sha256|patch_stack_sha256
com.shristyverse.shinrai.factory.patch-stack-order|patch_stack_order
com.shristyverse.shinrai.factory.grok-build-source-revision|grok_build_source_revision
com.shristyverse.shinrai.factory.model-alias|model_alias
com.shristyverse.shinrai.factory.model-artifact-digest|model_artifact_digest
ATTESTATION_LABELS
}

verify_factory_compiled_agent_ui() {
  local mode="$1"
  local target="$2"
  local check_script='
set -eu
root="/app/apps/web/out"
test -d "$root"
for marker in "$@"; do
  if ! grep -R -a -q -- "$marker" "$root"; then
    printf "missing compiled Shinrai agent UI marker: %s\n" "$marker" >&2
    exit 17
  fi
done
test -f "$root/agent-icons/shinrai-build.svg"
test ! -e "$root/agent-icons/grok-build.svg"
if grep -R -a -q -- "/agent-icons/grok-build.svg" "$root"; then
  printf "compiled Factory product UI still references /agent-icons/grok-build.svg\n" >&2
  exit 18
fi
'
  case "$mode" in
    image)
      docker run --rm --entrypoint sh "$target" -lc "$check_script" marker-check \
        "shinrai-work-trace" \
        "shinrai-work-trace-head" \
        "Shinrai Build stopped safely" \
        "run-error__shinrai-receipt" \
        "Diagnostic packet" \
        "Shinrai Build tool output failed" \
        "Drawing reconstruction review" \
        "op-shinrai-tool" \
        "factory_auto_continuation" \
        "Verified draft 3D CAD ready" \
        "Interactive 3D CAD" \
        "Prepare 3D CAD request" \
        "Drawing to verified 3D CAD" \
        "Start guided CAD pipeline" || \
        die "Factory upstream web build is missing Codex-grade Shinrai agent UI markers"
      ;;
    container)
      docker exec "$target" sh -lc "$check_script" marker-check \
        "shinrai-work-trace" \
        "shinrai-work-trace-head" \
        "Shinrai Build stopped safely" \
        "run-error__shinrai-receipt" \
        "Diagnostic packet" \
        "Shinrai Build tool output failed" \
        "Drawing reconstruction review" \
        "op-shinrai-tool" \
        "factory_auto_continuation" \
        "Interactive 3D CAD" \
        "Prepare 3D CAD request" \
        "Drawing to verified 3D CAD" \
        "Start guided CAD pipeline" || \
        die "Factory runtime is missing Codex-grade Shinrai agent UI markers"
      ;;
    *)
      die "unknown compiled agent UI verification mode: $mode"
      ;;
  esac
}

git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "repository not found: $REPO"
[[ -z "$(git -C "$REPO" status --porcelain --untracked-files=all)" ]] || \
  die "workspace must be clean before minting an exact root-bound Factory runtime"
[[ -f "$ENV_FILE" ]] || die "private env missing: $ENV_FILE"
factory_model_topology="$(sed -n 's/^FACTORY_MODEL_TOPOLOGY=//p' "$ENV_FILE" | tail -n 1)"
factory_model_topology="${factory_model_topology:-standalone}"
[[ "$factory_model_topology" == "standalone" || "$factory_model_topology" == "umbrella" ]] || \
  die "FACTORY_MODEL_TOPOLOGY must be standalone or umbrella"
SHINRAI_GBRAIN_IMAGE="$(sed -n 's/^SHINRAI_GBRAIN_IMAGE=//p' "$ENV_FILE" | tail -n 1)"
SHINRAI_GBRAIN_IMAGE="${SHINRAI_GBRAIN_IMAGE:-shinrai-factory-gbrain:1}"
[[ "$SHINRAI_GBRAIN_IMAGE" =~ ^[a-zA-Z0-9._/-]+:[a-zA-Z0-9._-]+$ ]] || \
  die "SHINRAI_GBRAIN_IMAGE must be an explicit local image tag"
export SHINRAI_GBRAIN_IMAGE
compose=(docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE")
if [[ "$factory_model_topology" == "umbrella" ]]; then
  [[ -f "$UMBRELLA_COMPOSE_FILE" ]] || die "Factory umbrella model override is missing"
  compose+=(-f "$UMBRELLA_COMPOSE_FILE")
fi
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
[[ -f "$SHINRAI_PROVENANCE_PATCH" ]] || die "Factory Shinrai provenance patch missing: $SHINRAI_PROVENANCE_PATCH"
[[ -f "$GROK_BUILD_ONLY_PATCH" ]] || die "Factory Grok Build-only patch missing: $GROK_BUILD_ONLY_PATCH"
[[ -f "$AGENT_EXPERIENCE_PATCH" ]] || die "Factory agent experience patch missing: $AGENT_EXPERIENCE_PATCH"
[[ -f "$ERROR_SANITIZER_PATCH" ]] || die "Factory error sanitizer patch missing: $ERROR_SANITIZER_PATCH"
[[ -f "$HOME_AGENT_RAIL_PATCH" ]] || die "Factory home agent rail patch missing: $HOME_AGENT_RAIL_PATCH"
[[ -f "$CODEX_GRADE_AGENT_UI_PATCH" ]] || die "Factory Codex-grade agent UI patch missing: $CODEX_GRADE_AGENT_UI_PATCH"
[[ -f "$CODEX_GRADE_RUN_CARD_PATCH" ]] || die "Factory Codex-grade run card patch missing: $CODEX_GRADE_RUN_CARD_PATCH"
[[ -f "$CODEX_LIKE_AGENT_SURFACE_PATCH" ]] || die "Factory Codex-like agent surface patch missing: $CODEX_LIKE_AGENT_SURFACE_PATCH"
[[ -f "$ACP_CONTROL_EVENT_REDACTION_PATCH" ]] || die "Factory ACP control-event redaction patch missing: $ACP_CONTROL_EVENT_REDACTION_PATCH"
[[ -f "$HUMAN_READABLE_MCP_CARDS_PATCH" ]] || die "Factory human-readable MCP cards patch missing: $HUMAN_READABLE_MCP_CARDS_PATCH"
[[ -f "$PROSE_MCP_NAME_REDACTION_PATCH" ]] || die "Factory prose MCP name redaction patch missing: $PROSE_MCP_NAME_REDACTION_PATCH"
[[ -f "$MARKDOWN_MCP_NAME_REDACTION_PATCH" ]] || die "Factory Markdown MCP name redaction patch missing: $MARKDOWN_MCP_NAME_REDACTION_PATCH"
[[ -f "$PRODUCT_TOOL_LANGUAGE_PATCH" ]] || die "Factory product tool-language patch missing: $PRODUCT_TOOL_LANGUAGE_PATCH"
[[ -f "$DISPLAY_ONLY_ERROR_PRESERVATION_PATCH" ]] || die "Factory display-only error preservation patch missing: $DISPLAY_ONLY_ERROR_PRESERVATION_PATCH"
[[ -f "$THINKING_PRODUCT_LANGUAGE_PATCH" ]] || die "Factory thinking product-language patch missing: $THINKING_PRODUCT_LANGUAGE_PATCH"
[[ -f "$READABLE_GENERIC_TOOL_ERRORS_PATCH" ]] || die "Factory readable generic tool-errors patch missing: $READABLE_GENERIC_TOOL_ERRORS_PATCH"
[[ -f "$SHINRAI_BUILD_ICON_PATH_PATCH" ]] || die "Factory Shinrai Build icon-path patch missing: $SHINRAI_BUILD_ICON_PATH_PATCH"
[[ -f "$DUPLICATE_RUN_FAILURE_PROSE_PATCH" ]] || die "Factory duplicate run-failure prose patch missing: $DUPLICATE_RUN_FAILURE_PROSE_PATCH"
[[ -f "$ACP_SHELL_SIGTERM_SUCCESS_PATCH" ]] || die "Factory ACP shell-SIGTERM success patch missing: $ACP_SHELL_SIGTERM_SUCCESS_PATCH"
[[ -f "$HUMAN_CAD_COMPLETION_PATCH" ]] || die "Factory human CAD-completion patch missing: $HUMAN_CAD_COMPLETION_PATCH"
[[ -f "$VERIFIED_PASS_ONLY_PATCH" ]] || die "Factory verified-pass-only patch missing: $VERIFIED_PASS_ONLY_PATCH"
[[ -f "$CONTINUATION_STATUS_BOUNDARY_PATCH" ]] || die "Factory continuation status-boundary patch missing: $CONTINUATION_STATUS_BOUNDARY_PATCH"
[[ -f "$CAD_REQUEST_ARTIFACT_BINDING_PATCH" ]] || die "Factory CAD request-artifact binding patch missing: $CAD_REQUEST_ARTIFACT_BINDING_PATCH"
[[ -f "$INTERACTIVE_CAD_VIEWER_PATCH" ]] || die "Factory interactive CAD viewer patch missing: $INTERACTIVE_CAD_VIEWER_PATCH"
[[ -f "$BILINGUAL_AGENT_SPACING_PATCH" ]] || die "Factory bilingual agent-spacing patch missing: $BILINGUAL_AGENT_SPACING_PATCH"
[[ -f "$VISIBLE_TEXT_TO_CAD_WORKSPACE_PATCH" ]] || die "Factory visible text-to-CAD workspace patch missing: $VISIBLE_TEXT_TO_CAD_WORKSPACE_PATCH"
[[ -f "$GUIDED_CAD_PIPELINE_PATCH" ]] || die "Factory guided CAD pipeline patch missing: $GUIDED_CAD_PIPELINE_PATCH"
[[ -f "$GROK_BUILD_SOURCE_REVISION" ]] || die "Factory Grok Build source revision missing: $GROK_BUILD_SOURCE_REVISION"
[[ -f "$GROK_BUILD_CONFIG" ]] || die "Factory Grok Build config missing: $GROK_BUILD_CONFIG"
[[ -f "$FACTORY_RUNTIME_ATTESTATION_TOOL" ]] || die "Factory runtime attestation tool missing: $FACTORY_RUNTIME_ATTESTATION_TOOL"
[[ -f "$AGENTIC_CHAT_PROFILE_TOOL" ]] || die "agentic chat profile tool missing: $AGENTIC_CHAT_PROFILE_TOOL"
[[ "$(tr -d '[:space:]' < "$GROK_BUILD_SOURCE_REVISION")" == "$GROK_BUILD_REF" ]] || \
  die "Factory Grok Build source revision does not match pinned deploy revision"
node "$AGENTIC_CHAT_PROFILE_TOOL" validate --root "$REPO" --product factory >/dev/null || \
  die "Factory agentic chat profile contract failed"
factory_runtime_attestation="$(node "$FACTORY_RUNTIME_ATTESTATION_TOOL" expected --repo "$REPO")" || \
  die "Factory release attestation could not be derived"
SHINRAI_FACTORY_ROOT_SHA="$(factory_attestation_field root_sha)"
SHINRAI_FACTORY_PATCH_STACK_SHA256="$(factory_attestation_field patch_stack_sha256)"
SHINRAI_FACTORY_PATCH_STACK_ORDER="$(factory_attestation_field patch_stack_order)"
SHINRAI_FACTORY_GROK_BUILD_SOURCE_REVISION="$(factory_attestation_field grok_build_source_revision)"
SHINRAI_FACTORY_MODEL_ALIAS="$(factory_attestation_field model_alias)"
SHINRAI_FACTORY_MODEL_ARTIFACT_DIGEST="$(factory_attestation_field model_artifact_digest)"
export SHINRAI_FACTORY_ROOT_SHA SHINRAI_FACTORY_PATCH_STACK_SHA256 SHINRAI_FACTORY_PATCH_STACK_ORDER
export SHINRAI_FACTORY_GROK_BUILD_SOURCE_REVISION SHINRAI_FACTORY_MODEL_ALIAS SHINRAI_FACTORY_MODEL_ARTIFACT_DIGEST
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
node --test "$REPO/deploy/factory-open-design/tests/runtime-attestation.test.mjs" >/dev/null || \
  die "Factory runtime attestation tests failed"
node --test "$REPO/deploy/factory-open-design/tests/rasterize-pdf.test.mjs" >/dev/null || \
  die "drawing PDF rasterizer tests failed"
node --test "$REPO/deploy/factory-open-design/tests/stage-source-image.test.mjs" >/dev/null || \
  die "drawing source-image tests failed"
node --test "$REPO/deploy/factory-open-design/tests/render-review.test.mjs" >/dev/null || \
  die "drawing review renderer tests failed"
node --test "$REPO/deploy/factory-open-design/tests/reconstruct-review.test.mjs" >/dev/null || \
  die "drawing reconstruction runner tests failed"
node --test "$REPO/deploy/factory-open-design/tests/factory-review-mcp.test.mjs" >/dev/null || \
  die "Factory Review MCP tests failed"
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
  FACTORY_LLAMACPP_IMAGE FACTORY_LLAMACPP_IMAGE_ID FACTORY_MODEL_ROOT FACTORY_GENIUS_MODEL_PATH \
  FACTORY_GENIUS_MMPROJ_PATH FACTORY_GENIUS_CHAT_TEMPLATE_PATH FACTORY_GENIUS_WEIGHTS_SHA256 FACTORY_GENIUS_MMPROJ_SHA256 \
  FACTORY_GENIUS_ARTIFACT_DIGEST FACTORY_EMBED_MODEL_PATH FACTORY_RERANK_MODEL_PATH \
  FACTORY_GBRAIN_TENANT_ID; do
  grep -qE "^${key}=.+" "$ENV_FILE" || die "$key is missing or empty in $ENV_FILE"
done
factory_model_root="$(sed -n 's/^FACTORY_MODEL_ROOT=//p' "$ENV_FILE" | tail -n 1)"
factory_llamacpp_image="$(sed -n 's/^FACTORY_LLAMACPP_IMAGE=//p' "$ENV_FILE" | tail -n 1)"
factory_llamacpp_image_id="$(sed -n 's/^FACTORY_LLAMACPP_IMAGE_ID=//p' "$ENV_FILE" | tail -n 1)"
[[ "$factory_llamacpp_image" == "shinrai/llama.cpp-turboquant:f272689" ]] || \
  die "FACTORY_LLAMACPP_IMAGE differs from the attested Shinrai runtime"
[[ "$factory_llamacpp_image_id" == "sha256:b7d403de5a2ca19c2d760386f1def391bb24c98f729cfdc4f9e23419efe7b5a3" ]] || \
  die "FACTORY_LLAMACPP_IMAGE_ID differs from the attested Shinrai runtime"
[[ "$(docker image inspect --format '{{.Id}}' "$factory_llamacpp_image" 2>/dev/null || true)" == "$factory_llamacpp_image_id" ]] || \
  die "Factory TurboQuant image ID is unavailable or mismatched"
[[ "$factory_model_root" = /* && -d "$factory_model_root" && ! -L "$factory_model_root" ]] || \
  die "FACTORY_MODEL_ROOT must be an existing non-symlink absolute directory"
factory_model_root="$(realpath "$factory_model_root")"
factory_weights_sha="$(sed -n 's/^FACTORY_GENIUS_WEIGHTS_SHA256=//p' "$ENV_FILE" | tail -n 1)"
factory_mmproj_sha="$(sed -n 's/^FACTORY_GENIUS_MMPROJ_SHA256=//p' "$ENV_FILE" | tail -n 1)"
factory_artifact_digest="$(sed -n 's/^FACTORY_GENIUS_ARTIFACT_DIGEST=//p' "$ENV_FILE" | tail -n 1)"
factory_chat_template_path="$(sed -n 's/^FACTORY_GENIUS_CHAT_TEMPLATE_PATH=//p' "$ENV_FILE" | tail -n 1)"
[[ "$factory_chat_template_path" == "/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14/chat_template.jinja" ]] || \
  die "Factory chat template path differs from Shinrai Design"
[[ "$factory_weights_sha" == "4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5" ]] || \
  die "Factory genius weights contract differs from Shinrai Design"
[[ "$factory_mmproj_sha" == "d8e2de16e17515d9061b23c9a002715f996f9e0c87b93a9354264611bfab9239" ]] || \
  die "Factory genius projector contract differs from Shinrai Design"
[[ "$factory_artifact_digest" == "51ff5654bb2f6c152fbf9155d16a4e489c2639809c48b7f0d6372d474133013b" ]] || \
  die "Factory genius artifact digest differs from Shinrai Design"
SHINRAI_MODEL_ROOT="$factory_model_root" "$REPO/ops/ws-model-registry-verify.sh" all
grep -qE '^FACTORY_CORPUS_HOST_ROOT=.+' "$ENV_FILE" || \
  die "FACTORY_CORPUS_HOST_ROOT is missing or empty in $ENV_FILE"
factory_corpus_host_root="$(sed -n 's/^FACTORY_CORPUS_HOST_ROOT=//p' "$ENV_FILE" | tail -n 1)"
[[ "$factory_corpus_host_root" = /* && "$factory_corpus_host_root" != "/" ]] || \
  die "FACTORY_CORPUS_HOST_ROOT must be a non-root absolute path"
[[ -d "$factory_corpus_host_root" && ! -L "$factory_corpus_host_root" && -r "$factory_corpus_host_root" ]] || \
  die "FACTORY_CORPUS_HOST_ROOT must be a readable non-symlink directory"
factory_corpus_host_root="$(realpath "$factory_corpus_host_root")"
export FACTORY_CORPUS_HOST_ROOT="$factory_corpus_host_root"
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
factory_platform_origin="$(sed -n 's/^FACTORY_PLATFORM_ORIGIN=//p' "$ENV_FILE" | tail -n 1)"
[[ "$factory_public_hostname" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] || \
  die "FACTORY_PUBLIC_HOSTNAME must be one DNS hostname"
[[ "$factory_auth_origin" == "https://$factory_public_hostname" ]] || \
  die "FACTORY_AUTH_ORIGIN must equal https://FACTORY_PUBLIC_HOSTNAME"
expected_factory_origins="$factory_auth_origin"
if [[ -n "$factory_platform_origin" ]]; then
  [[ "$factory_platform_origin" =~ ^https://([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] || \
    die "FACTORY_PLATFORM_ORIGIN must be one exact HTTPS origin"
  if [[ "$factory_platform_origin" != "$factory_auth_origin" ]]; then
    expected_factory_origins+=",$factory_platform_origin"
  fi
fi
[[ "$factory_allowed_origins" == "$expected_factory_origins" ]] || \
  die "OPEN_DESIGN_ALLOWED_ORIGINS must contain exactly the standalone and declared platform origins"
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

# The WS has one 48 GB GPU. Standalone Factory owns private model processes;
# umbrella Factory owns only product-local bridges to the shared stateless
# model plane. Duplicate GPU model copies are never admitted.
if [[ "$factory_model_topology" == "umbrella" ]]; then
  "$REPO/ops/ws-llm-switch.sh" product >/dev/null
  for shared in llm-genius llm-embed llm-rerank; do
    [[ "$(docker inspect "$shared" --format '{{.State.Health.Status}}' 2>/dev/null || true)" == "healthy" ]] || \
      die "umbrella model service is not healthy: $shared"
  done
  log "Factory umbrella topology selected: product-local bridges use the attested shared model plane"
else
  for shared in llm-genius llm-embed llm-rerank; do
    if [[ "$(docker inspect "$shared" --format '{{.State.Running}}' 2>/dev/null || true)" == "true" ]]; then
      die "shared model service $shared is running; stop the umbrella model plane before standalone Factory deploy"
    fi
  done
  log "Factory standalone topology selected: package-local model processes"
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
git -C "$build_context" apply --check "$SHINRAI_PROVENANCE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$SHINRAI_PROVENANCE_PATCH"
git -C "$build_context" apply --check "$GROK_BUILD_ONLY_PATCH"
git -C "$build_context" apply --whitespace=error-all "$GROK_BUILD_ONLY_PATCH"
git -C "$build_context" apply --check "$AGENT_EXPERIENCE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$AGENT_EXPERIENCE_PATCH"
git -C "$build_context" apply --check "$ERROR_SANITIZER_PATCH"
git -C "$build_context" apply --whitespace=error-all "$ERROR_SANITIZER_PATCH"
git -C "$build_context" apply --check "$HOME_AGENT_RAIL_PATCH"
git -C "$build_context" apply --whitespace=error-all "$HOME_AGENT_RAIL_PATCH"
git -C "$build_context" apply --check "$CODEX_GRADE_AGENT_UI_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CODEX_GRADE_AGENT_UI_PATCH"
git -C "$build_context" apply --check "$CODEX_GRADE_RUN_CARD_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CODEX_GRADE_RUN_CARD_PATCH"
git -C "$build_context" apply --check "$CODEX_LIKE_AGENT_SURFACE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CODEX_LIKE_AGENT_SURFACE_PATCH"
git -C "$build_context" apply --check "$ACP_CONTROL_EVENT_REDACTION_PATCH"
git -C "$build_context" apply --whitespace=error-all "$ACP_CONTROL_EVENT_REDACTION_PATCH"
git -C "$build_context" apply --check "$HUMAN_READABLE_MCP_CARDS_PATCH"
git -C "$build_context" apply --whitespace=error-all "$HUMAN_READABLE_MCP_CARDS_PATCH"
git -C "$build_context" apply --check "$PROSE_MCP_NAME_REDACTION_PATCH"
git -C "$build_context" apply --whitespace=error-all "$PROSE_MCP_NAME_REDACTION_PATCH"
git -C "$build_context" apply --check "$MARKDOWN_MCP_NAME_REDACTION_PATCH"
git -C "$build_context" apply --whitespace=error-all "$MARKDOWN_MCP_NAME_REDACTION_PATCH"
git -C "$build_context" apply --check "$PRODUCT_TOOL_LANGUAGE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$PRODUCT_TOOL_LANGUAGE_PATCH"
git -C "$build_context" apply --check "$DISPLAY_ONLY_ERROR_PRESERVATION_PATCH"
git -C "$build_context" apply --whitespace=error-all "$DISPLAY_ONLY_ERROR_PRESERVATION_PATCH"
git -C "$build_context" apply --check "$THINKING_PRODUCT_LANGUAGE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$THINKING_PRODUCT_LANGUAGE_PATCH"
git -C "$build_context" apply --check "$READABLE_GENERIC_TOOL_ERRORS_PATCH"
git -C "$build_context" apply --whitespace=error-all "$READABLE_GENERIC_TOOL_ERRORS_PATCH"
git -C "$build_context" apply --check "$SHINRAI_BUILD_ICON_PATH_PATCH"
git -C "$build_context" apply --whitespace=error-all "$SHINRAI_BUILD_ICON_PATH_PATCH"
git -C "$build_context" apply --check "$DUPLICATE_RUN_FAILURE_PROSE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$DUPLICATE_RUN_FAILURE_PROSE_PATCH"
git -C "$build_context" apply --check "$ACP_SHELL_SIGTERM_SUCCESS_PATCH"
git -C "$build_context" apply --whitespace=error-all "$ACP_SHELL_SIGTERM_SUCCESS_PATCH"
git -C "$build_context" apply --check "$HUMAN_CAD_COMPLETION_PATCH"
git -C "$build_context" apply --whitespace=error-all "$HUMAN_CAD_COMPLETION_PATCH"
git -C "$build_context" apply --check "$VERIFIED_PASS_ONLY_PATCH"
git -C "$build_context" apply --whitespace=error-all "$VERIFIED_PASS_ONLY_PATCH"
git -C "$build_context" apply --check "$CONTINUATION_STATUS_BOUNDARY_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CONTINUATION_STATUS_BOUNDARY_PATCH"
git -C "$build_context" apply --check "$CAD_REQUEST_ARTIFACT_BINDING_PATCH"
git -C "$build_context" apply --whitespace=error-all "$CAD_REQUEST_ARTIFACT_BINDING_PATCH"
git -C "$build_context" apply --check "$INTERACTIVE_CAD_VIEWER_PATCH"
git -C "$build_context" apply --whitespace=error-all "$INTERACTIVE_CAD_VIEWER_PATCH"
git -C "$build_context" apply --check "$BILINGUAL_AGENT_SPACING_PATCH"
git -C "$build_context" apply --whitespace=error-all "$BILINGUAL_AGENT_SPACING_PATCH"
git -C "$build_context" apply --check "$VISIBLE_TEXT_TO_CAD_WORKSPACE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$VISIBLE_TEXT_TO_CAD_WORKSPACE_PATCH"
git -C "$build_context" apply --check "$GUIDED_CAD_PIPELINE_PATCH"
git -C "$build_context" apply --whitespace=error-all "$GUIDED_CAD_PIPELINE_PATCH"

log "building pinned Open Design engine with the SHINRAI Factory edition"
upstream_cache_args=(--no-cache)
if [[ "${SHINRAI_FACTORY_ALLOW_UPSTREAM_CACHE:-0}" == "1" ]]; then
  upstream_cache_args=()
fi
docker build \
  "${upstream_cache_args[@]}" \
  --build-arg NEXT_PUBLIC_SHINRAI_FACTORY_EDITION=1 \
  --file "$build_context/deploy/Dockerfile" \
  --tag "$UPSTREAM_IMAGE" \
  "$build_context"
verify_factory_compiled_agent_ui image "$UPSTREAM_IMAGE"

log "building the reusable Shinrai GBrain service image"
docker build --tag "$SHINRAI_GBRAIN_IMAGE" "$REPO/services/gbrain"

"${compose[@]}" config -q
# Replace the model-facing services first, then refresh the second-hop proxy
# before the dependency-gated full start. Otherwise an existing Caddy process
# can retain the removed bridge IP and block the full deployment.
"${compose[@]}" up -d --remove-orphans \
  factory-llm factory-embed factory-rerank
"${compose[@]}" up -d --force-recreate --no-deps \
  factory-llm-proxy
"${compose[@]}" up -d --build --remove-orphans
# Caddy can retain stale Docker upstream state when Compose replaces the app or
# auth gateway without changing the proxy definitions. Recreate both edge hops
# after their dependencies so a completed deploy is immediately usable.
"${compose[@]}" up -d --force-recreate --no-deps \
  factory-open-design-proxy
"${compose[@]}" up -d --force-recreate --no-deps \
  factory-public-edge

current_factory_runtime_attestation="$(node "$FACTORY_RUNTIME_ATTESTATION_TOOL" expected --repo "$REPO")" || \
  die "Factory release attestation could not be re-derived after build"
[[ "$current_factory_runtime_attestation" == "$factory_runtime_attestation" ]] || \
  die "Factory release source changed while the runtime was being built"
verify_factory_runtime_attestation
verify_factory_compiled_agent_ui container shinrai-factory-open-design
log "attested immutable Factory runtime: $factory_runtime_attestation"

installed_grok="$(docker exec shinrai-factory-open-design grok --version)"
[[ -n "$installed_grok" ]] || die "Grok Build binary is not invocable"
installed_grok_revision="$(docker exec shinrai-factory-open-design cat /usr/share/shinrai-factory-grok/SOURCE_REVISION)"
[[ "$installed_grok_revision" == "$GROK_BUILD_REF" ]] || \
  die "Grok Build source revision mismatch: $installed_grok_revision"
docker exec shinrai-factory-open-design grok agent --help >/dev/null || \
  die "Grok Build ACP agent command is unavailable"
expected_grok_config_sha="$(sha256sum "$GROK_BUILD_CONFIG" | awk '{print $1}')"
installed_grok_config_sha="$(docker exec shinrai-factory-open-design sha256sum /usr/share/shinrai-factory-grok/config.toml | awk '{print $1}')"
[[ "$installed_grok_config_sha" == "$expected_grok_config_sha" ]] || \
  die "Grok Build managed configuration differs from the reviewed source"
factory_review_mcp="$(docker exec shinrai-factory-open-design grok mcp list --json | node -e '
  let input = "";
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => { input += chunk; });
  process.stdin.on("end", () => {
    const parsed = JSON.parse(input);
    const servers = Array.isArray(parsed) ? parsed : (parsed.servers || []);
    const match = servers.find((server) => server.name === "shinrai_factory_review");
    process.stdout.write(match && match.enabled !== false ? "configured" : "missing");
  });
')"
[[ "$factory_review_mcp" == "configured" ]] || \
  die "product-local Factory Review MCP is not configured"
docker exec shinrai-factory-open-design grok mcp doctor shinrai_factory_review --json >/dev/null || \
  die "product-local Factory Review MCP failed its runtime handshake"
if docker exec shinrai-factory-open-design sh -c \
  'command -v opencode >/dev/null 2>&1 || command -v opencode-cli >/dev/null 2>&1'; then
  die "retired OpenCode executable remains in the Factory runtime"
fi
if docker exec shinrai-factory-open-design env | grep -q '^OPENCODE_'; then
  die "retired OpenCode configuration remains in the Factory runtime"
fi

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
        "grok-build": {
          ...(current.agentModels?.["grok-build"] || {}),
          model: "shinrai-genius",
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
if [[ "$factory_model_topology" == "umbrella" ]]; then
  [[ "$factory_llm_networks" == *factory-ai-net* && "$factory_llm_networks" == *llm-stack-net* && "$factory_llm_networks" != *shinrai-net* ]] || \
    die "Factory model bridge has an invalid umbrella network boundary: $factory_llm_networks"
  [[ "$(docker inspect shinrai-factory-llm --format '{{.Config.Image}}')" == "caddy:2-alpine" ]] || \
    die "Factory umbrella model bridge unexpectedly runs a model image"
else
  [[ "$factory_llm_networks" == *factory-ai-net* && "$factory_llm_networks" != *shinrai-net* && "$factory_llm_networks" != *llm-stack-net* ]] || \
    die "Factory LLM has an invalid independent network boundary: $factory_llm_networks"
fi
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
cad_executor_image="$(docker inspect shinrai-factory-cad-executor --format '{{.Config.Image}}')"
cad_validation_probe="$(docker run --rm --network none --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=128m \
  --entrypoint python3 "$cad_executor_image" -c '
import hashlib
import importlib.metadata
import os
import sys
from pathlib import Path

vendor_root = Path("/opt/shinrai/vendor/text-to-cad-0.3.9")
expected_vendor = {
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
}
actual_paths = sorted(str(path.relative_to(vendor_root)) for path in vendor_root.rglob("*") if path.is_file())
assert actual_paths == sorted(expected_vendor)
assert not any(path.is_symlink() for path in vendor_root.rglob("*"))
for relative_path, digest in expected_vendor.items():
    assert hashlib.sha256((vendor_root / relative_path).read_bytes()).hexdigest() == digest
capsule_digest_input = b"".join(
    relative_path.encode("utf-8") + b"\0" + expected_vendor[relative_path].encode("ascii") + b"\n"
    for relative_path in sorted(expected_vendor)
)
assert hashlib.sha256(capsule_digest_input).hexdigest() == "5dbb2fab5bc320d5e4cf3bf0057a5f74447122e412a90d1c8dcc14bec1a2c7cb"
assert sys.version_info[:3] == (3, 12, 13)
assert importlib.metadata.version("cadquery") == "2.8.0"
assert importlib.metadata.version("cadquery-ocp") == "7.9.3.1.1"
assert os.environ["SHINRAI_CAD_RUNTIME_LOCK_SHA256"] == "sha256:2bb0ae915c31a558bc9797a46ddbb291f78bb452042d1219a1e5be3467c338dc"

import server

request = {
    "schemaVersion": 1,
    "units": "mm",
    "partName": "release-probe",
    "assumptions": [],
    "evidence": [{"source": "deploy", "claim": "isolated release probe dimensions and holes"}],
    "unresolvedDecisions": [],
    "geometry": {
        "kind": "sketch_extrude_v1",
        "depth": 3,
        "outer": {"kind": "rectangle", "width": 40, "height": 20},
        "holes": [
            {"x": -12, "y": 0, "diameter": 4},
            {"x": 9, "y": 0, "diameter": 6},
            {"x": 0, "y": 6, "diameter": 2},
        ],
    },
}
step, stl, preview, verification = server.build_cad(server.validate_request(request))
validation = verification["shinraiCadValidation"]
assert validation["engine"] == "Shinrai CAD"
assert validation["validatorVersion"] == "0.3.9"
assert validation["validatorCapsuleSha256"] == "sha256:5dbb2fab5bc320d5e4cf3bf0057a5f74447122e412a90d1c8dcc14bec1a2c7cb"
assert validation["runtimeLockSha256"] == "sha256:2bb0ae915c31a558bc9797a46ddbb291f78bb452042d1219a1e5be3467c338dc"
assert validation["mode"] == "read_only_step_round_trip"
assert validation["solidCount"] == 1
assert validation["boundingBoxMm"] == {"x": 40.0, "y": 20.0, "z": 3.0}
assert validation["holeFeatures"] == [
    {"x": -12.0, "y": 0.0, "radius": 2.0},
    {"x": 0.0, "y": 6.0, "radius": 1.0},
    {"x": 9.0, "y": 0.0, "radius": 3.0},
]
assert validation["stl"]["watertight"] is True
assert validation["stl"]["consistentWinding"] is True
assert validation["stl"]["connectedComponents"] == 1
assert verification["artifactSha256"]["step"] == server.sha256(step)
assert verification["artifactSha256"]["stl"] == server.sha256(stl)
assert verification["artifactSha256"]["staticPreview"] == server.sha256(preview)
print("Shinrai CAD 0.3.9 isolated STEP round-trip: PASS")
')"
[[ "$cad_validation_probe" == "Shinrai CAD 0.3.9 isolated STEP round-trip: PASS" ]] || \
  die "Factory CAD isolated STEP validation probe failed: $cad_validation_probe"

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
  "${compose[@]}" ps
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
[[ "$factory_surface" == "grok-build|shinrai-genius|0" ]] || \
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
log "healthy at upstream commit $EXPECTED_SHA with Grok Build $installed_grok (source $GROK_BUILD_REF) as the sole Factory coding/agent runtime"
