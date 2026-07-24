#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
MODEL_ENV="${SHINRAI_MODEL_RUNTIME_ENV_FILE:-/home/dev/.shinrai/model-attestation/runtime.env}"
LOCK_FILE="$REPO/deploy/shinrai-design/repositories.lock.json"
MODEL_REGISTRY="$REPO/deploy/llm-stack/model-registry.json"
DESIGN_ROOT="$REPO/projects/Shinrai-Design"
CORPORATE_COMPOSE="$REPO/projects/Shinrai-Corporate/deploy/docker-compose.yml"
EDUCATION_COMPOSE="$REPO/projects/Shinrai-Education/deploy/docker-compose.yml"
PORTAL_COMPOSE="$REPO/deploy/shinrai-design/docker-compose.candidate.yml"
FACTORY_RUNTIME_ATTESTATION_TOOL="$REPO/deploy/factory-open-design/runtime-attestation.mjs"
MODEL_ATTESTATION_SERVICE="$REPO/ops/systemd/shinrai-model-attestation-refresh.service"
MODEL_ATTESTATION_TIMER="$REPO/ops/systemd/shinrai-model-attestation-refresh.timer"
FACTORY_CAD_ARTIFACT_HMAC_KEY_CANONICAL_PATH="/var/lib/shinrai/secrets/factory/cad-artifact-hmac-key"
FACTORY_CAD_ARTIFACT_HMAC_KEY_CONTAINER_PATH="/run/secrets/shinrai-factory/cad-artifact-hmac-key"

log() { printf '[shinrai-design-candidate] %s\n' "$*"; }
die() { printf '[shinrai-design-candidate] ERROR: %s\n' "$*" >&2; exit 1; }

file_uid() {
  stat -c %u "$1" 2>/dev/null || stat -f %u "$1"
}

file_mode() {
  stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"
}

trusted_regular_file() {
  local path="$1" label="$2"
  [[ -f "$path" && ! -L "$path" ]] || die "$label must be a regular non-symlink file: $path"
  [[ "$(file_uid "$path")" == "$(id -u)" ]] || die "$label is not owned by the deployment operator: $path"
}

trusted_directory() {
  local path="$1" label="$2"
  [[ -d "$path" && ! -L "$path" ]] || die "$label must be a directory and not a symlink: $path"
  [[ "$(file_uid "$path")" == "$(id -u)" ]] || die "$label is not owned by the deployment operator: $path"
}

operator_secret_file() {
  local path="$1" label="$2"
  trusted_regular_file "$path" "$label"
  [[ "$(file_mode "$path")" == "600" ]] || die "$label must be mode 0600: $path"
}

factory_secret_file() {
  local path="$1" label="$2" parent real metadata uid gid mode size links parent_metadata parent_uid parent_gid parent_mode
  command -v sudo >/dev/null || die "sudo is required to validate Factory-owned secrets"
  sudo -n test -f "$path" || die "$label must be a regular file: $path"
  sudo -n test ! -L "$path" || die "$label must not be a symlink: $path"
  real="$(sudo -n realpath -e -- "$path")" || die "$label path is unreadable"
  [[ "$real" == "$path" ]] || die "$label must use one canonical non-symlink path"
  metadata="$(sudo -n stat -c '%u|%g|%a|%s|%h' -- "$path")" || die "$label metadata is unreadable"
  IFS='|' read -r uid gid mode size links <<<"$metadata"
  [[ "$uid" == "1001" && "$gid" == "1001" && "$mode" == "600" \
     && "$size" -gt 0 && "$size" -le 65536 && "$links" == "1" ]] || \
    die "$label must be Factory 1001:1001 mode 0600, nonempty, bounded, with one hard link"
  parent="$(dirname "$path")"
  sudo -n test -d "$parent" || die "$label parent must be a directory: $parent"
  sudo -n test ! -L "$parent" || die "$label parent must not be a symlink: $parent"
  parent_metadata="$(sudo -n stat -c '%u|%g|%a' -- "$parent")" || die "$label parent metadata is unreadable"
  IFS='|' read -r parent_uid parent_gid parent_mode <<<"$parent_metadata"
  [[ "$parent_uid" == "1001" && "$parent_gid" == "1001" && "$parent_mode" == "700" ]] || \
    die "$label parent must be Factory 1001:1001 mode 0700: $parent"
}

root_secret_file() {
  local path="$1" label="$2" metadata uid gid mode size links directory directory_metadata directory_uid directory_gid directory_mode filesystem_type
  [[ "$path" == "$FACTORY_CAD_ARTIFACT_HMAC_KEY_CANONICAL_PATH" ]] || \
    die "$label must use the canonical root-owned path"
  command -v sudo >/dev/null || die "sudo is required to validate $label"
  sudo -n test -f "$path" || die "$label must be a regular file: $path"
  sudo -n test ! -L "$path" || die "$label must not be a symlink: $path"
  metadata="$(sudo -n stat -c '%u|%g|%a|%s|%h' -- "$path")" || die "$label metadata is unreadable"
  IFS='|' read -r uid gid mode size links <<<"$metadata"
  [[ "$uid" == "0" && "$gid" == "0" && "$mode" == "400" && "$size" == "32" && "$links" == "1" ]] || \
    die "$label must be root:root mode 0400, exactly 32 bytes, with one hard link"
  command -v findmnt >/dev/null 2>&1 || die "findmnt is required to verify $label storage"
  filesystem_type="$(sudo -n findmnt -n -o FSTYPE -T "$path")" || die "$label filesystem is unreadable"
  [[ "$filesystem_type" == "ext4" ]] || die "$label must remain on WSL ext4, not $filesystem_type"
  for directory in /var/lib/shinrai /var/lib/shinrai/secrets /var/lib/shinrai/secrets/factory; do
    sudo -n test -d "$directory" || die "$label custody directory must exist: $directory"
    sudo -n test ! -L "$directory" || die "$label custody directory must not be a symlink: $directory"
    directory_metadata="$(sudo -n stat -c '%u|%g|%a' -- "$directory")" || \
      die "$label custody directory metadata is unreadable: $directory"
    IFS='|' read -r directory_uid directory_gid directory_mode <<<"$directory_metadata"
    [[ "$directory_uid" == "0" && "$directory_gid" == "0" && "$directory_mode" == "700" ]] || \
      die "$label custody directory must be root:root mode 0700: $directory"
  done
}

verify_live_factory_cad_artifact_key_mount() {
  local key_path="$1" source read_write
  source="$(docker inspect shinrai-factory-open-design --format \
    "{{range .Mounts}}{{if eq .Destination \"$FACTORY_CAD_ARTIFACT_HMAC_KEY_CONTAINER_PATH\"}}{{.Source}}{{end}}{{end}}")"
  read_write="$(docker inspect shinrai-factory-open-design --format \
    "{{range .Mounts}}{{if eq .Destination \"$FACTORY_CAD_ARTIFACT_HMAC_KEY_CONTAINER_PATH\"}}{{.RW}}{{end}}{{end}}")"
  [[ "$source" == "$key_path" && "$read_write" == "false" ]] || \
    die "accepted Factory runtime does not mount the exact CAD artifact-integrity key read-only"
  if docker inspect shinrai-factory-open-design --format '{{json .Config.Env}}' | \
    jq -e 'any(.[]; startswith("FACTORY_CAD_ARTIFACT_HMAC_KEY") or startswith("NODE_OPTIONS="))' >/dev/null; then
    die "accepted Factory daemon must not receive CAD artifact-integrity custody or NODE_OPTIONS through Config.Env"
  fi
  for container in shinrai-factory-cad-executor shinrai-factory-auth-gateway; do
    if docker inspect "$container" --format '{{json .Mounts}}' | \
      jq -e --arg destination "$FACTORY_CAD_ARTIFACT_HMAC_KEY_CONTAINER_PATH" \
        'any(.[]; .Destination == $destination)' >/dev/null; then
      die "accepted Factory $container must not mount the CAD artifact-integrity key"
    fi
    if docker inspect "$container" --format '{{json .Config.Env}}' | \
      jq -e 'any(.[]; startswith("FACTORY_CAD_ARTIFACT_HMAC_KEY"))' >/dev/null; then
      die "accepted Factory $container must not receive CAD artifact-integrity key configuration"
    fi
  done
}

verify_live_factory_daemon_privilege_boundary() {
  local daemon_pid daemon_uids daemon_gids daemon_cap_eff daemon_no_new_privs
  daemon_pid="$(docker exec shinrai-factory-open-design sh -c '
    found=""
    for comm in /proc/[0-9]*/comm; do
      candidate_pid="${comm#/proc/}"; candidate_pid="${candidate_pid%/comm}"
      [ "$candidate_pid" != "$$" ] || continue
      cmdline="$(tr "\000" " " <"${comm%/comm}/cmdline" 2>/dev/null)" || continue
      case "$cmdline" in
        *"node --max-old-space-size=768 --import /app/apps/daemon/dist/factory-cad-integrity-bootstrap.js apps/daemon/dist/cli.js --no-open"*)
          [ -z "$found" ] || exit 71
          found="$candidate_pid"
          ;;
      esac
    done
    [ -n "$found" ] || exit 72
    printf "%s" "$found"
  ')" || die "accepted Factory daemon process identity is ambiguous"
  [[ "$daemon_pid" =~ ^[0-9]+$ ]] || die "accepted Factory daemon PID is invalid"
  daemon_uids="$(docker exec shinrai-factory-open-design awk '/^Uid:/{print $2 ":" $3 ":" $4 ":" $5}' "/proc/$daemon_pid/status")"
  daemon_gids="$(docker exec shinrai-factory-open-design awk '/^Gid:/{print $2 ":" $3 ":" $4 ":" $5}' "/proc/$daemon_pid/status")"
  daemon_cap_eff="$(docker exec shinrai-factory-open-design awk '/^CapEff:/{print $2}' "/proc/$daemon_pid/status")"
  daemon_no_new_privs="$(docker exec shinrai-factory-open-design awk '/^NoNewPrivs:/{print $2}' "/proc/$daemon_pid/status")"
  [[ "$daemon_uids" == "1001:1001:1001:1001" && "$daemon_gids" == "1001:1001:1001:1001" ]] || \
    die "accepted Factory daemon effective uid/gid is not permanently 1001"
  [[ "$daemon_cap_eff" == "0000000000000000" && "$daemon_no_new_privs" == "1" ]] || \
    die "accepted Factory daemon retained effective capabilities or lacks no-new-privileges"
}

verify_factory_cad_artifact_key_independence() {
  local key_path="$1" factory_env="$2"
  sudo -n python3 - "$key_path" "$factory_env" <<'PY' || \
    die "Factory CAD artifact-integrity key must not reuse a CAD executor or verifier token"
import base64
import re
import sys
from pathlib import Path

key_path, env_path = map(Path, sys.argv[1:])
key_bytes = key_path.read_bytes()
lines = env_path.read_text(encoding="utf-8").splitlines()
for name in ("FACTORY_CAD_EXECUTOR_TOKEN", "FACTORY_CAD_VERIFY_TOKEN"):
    values = [line.split("=", 1)[1] for line in lines if line.startswith(f"{name}=")]
    if len(values) != 1 or not values[0]:
        raise SystemExit(2)
    encoded = values[0].encode("utf-8")
    candidates = [encoded]
    if re.fullmatch(rb"[0-9a-fA-F]{64}", encoded):
        candidates.append(bytes.fromhex(values[0]))
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except ValueError:
        decoded = b""
    if decoded:
        candidates.append(decoded)
    if any(candidate == key_bytes for candidate in candidates):
        raise SystemExit(3)
PY
}

install_model_attestation_refresh_timer() {
  local unit_dir="/etc/systemd/system" resolved_repo service_stage
  command -v systemctl >/dev/null || die "systemctl is required for automatic model-attestation refresh"
  command -v sudo >/dev/null || die "sudo is required to install the root-owned model-attestation timer"
  trusted_regular_file "$MODEL_ATTESTATION_SERVICE" "model-attestation refresh service"
  trusted_regular_file "$MODEL_ATTESTATION_TIMER" "model-attestation refresh timer"
  resolved_repo="$(realpath -e -- "$REPO")" || die "model-attestation refresh repository is unreadable"
  [[ "$resolved_repo" == "$REPO" ]] || die "model-attestation refresh repository must use its canonical path"
  if [[ "$REPO" != "$HOME/projects/shinrai-ws" ]]; then
    [[ "$REPO" =~ ^/home/dev/\.shinrai/releases/[a-z0-9._-]+/[a-f0-9]{40}$ ]] || \
      die "model-attestation refresh release path is outside the admitted immutable release boundary"
    [[ "$(git -C "$REPO" rev-parse HEAD)" == "$root_sha" ]] || \
      die "model-attestation refresh release does not match the attested root"
    [[ -z "$(git -C "$REPO" status --porcelain=v1 --untracked-files=all)" ]] || \
      die "model-attestation refresh release must be clean"
  fi
  service_stage="$(mktemp)"
  sed "s|/home/dev/projects/shinrai-ws|$REPO|g" "$MODEL_ATTESTATION_SERVICE" >"$service_stage"
  [[ "$(grep -Fc "$REPO" "$service_stage")" == "3" ]] || {
    rm -f -- "$service_stage"
    die "model-attestation refresh service path rendering failed"
  }
  sudo install -m 0644 "$service_stage" "$unit_dir/shinrai-model-attestation-refresh.service"
  rm -f -- "$service_stage"
  sudo install -m 0644 "$MODEL_ATTESTATION_TIMER" "$unit_dir/shinrai-model-attestation-refresh.timer"
  sudo systemctl daemon-reload
  sudo systemctl enable --now shinrai-model-attestation-refresh.timer >/dev/null
  sudo systemctl is-active --quiet shinrai-model-attestation-refresh.timer || \
    die "model-attestation refresh timer did not become active"
}

model_attestation_timer_quiesced=0
model_attestation_timer_was_active=0

quiesce_model_attestation_refresh_timer() {
  command -v systemctl >/dev/null || die "systemctl is required to coordinate model-attestation refresh"
  command -v sudo >/dev/null || die "sudo is required to coordinate model-attestation refresh"
  if sudo systemctl is-active --quiet shinrai-model-attestation-refresh.timer; then
    model_attestation_timer_was_active=1
  fi
  sudo systemctl stop shinrai-model-attestation-refresh.timer >/dev/null 2>&1 || true
  sudo systemctl stop shinrai-model-attestation-refresh.service >/dev/null 2>&1 || true
  model_attestation_timer_quiesced=1
}

restore_model_attestation_refresh_timer() {
  if [[ "$model_attestation_timer_quiesced" == "1" && "$model_attestation_timer_was_active" == "1" ]]; then
    sudo systemctl start shinrai-model-attestation-refresh.timer >/dev/null 2>&1 || true
  fi
  model_attestation_timer_quiesced=0
}

env_value() {
  local key="$1" default_value="${2:-}" count line value
  count="$(grep -Ec "^${key}=" "$ENV_FILE" || true)"
  [[ "$count" -le 1 ]] || die "$key is duplicated in $ENV_FILE"
  if [[ "$count" -eq 0 ]]; then
    [[ -n "$default_value" ]] || die "$key is missing from $ENV_FILE"
    printf '%s' "$default_value"
    return
  fi
  line="$(grep -E "^${key}=" "$ENV_FILE")"
  value="${line#*=}"
  [[ -n "$value" && "$value" != *$'\n'* && "$value" != *$'\r'* ]] || die "$key is empty or invalid"
  printf '%s' "$value"
}

assert_safe_name() {
  [[ "$2" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$ ]] || die "$1 is not a safe Docker name"
}

ensure_network() {
  local name="$1" internal="$2" actual
  if ! docker network inspect "$name" >/dev/null 2>&1; then
    if [[ "$internal" == "true" ]]; then
      docker network create --internal "$name" >/dev/null
    else
      docker network create "$name" >/dev/null
    fi
  fi
  actual="$(docker network inspect "$name" --format '{{.Internal}}')"
  [[ "$actual" == "$internal" ]] || die "network $name has Internal=$actual, expected $internal"
}

require_network() {
  local name="$1" internal="$2" actual
  docker network inspect "$name" >/dev/null 2>&1 || die "required existing network is missing: $name"
  actual="$(docker network inspect "$name" --format '{{.Internal}}')"
  [[ "$actual" == "$internal" ]] || die "network $name has Internal=$actual, expected $internal"
}

require_running_container() {
  local name="$1"
  [[ "$(docker inspect "$name" --format '{{.State.Running}}' 2>/dev/null || true)" == "true" ]] || \
    die "accepted Factory container is not already running: $name"
}

require_factory_service_container() {
  local name="$1" service="$2" project actual_service
  require_running_container "$name"
  project="$(docker inspect "$name" --format '{{ index .Config.Labels "com.docker.compose.project" }}' 2>/dev/null || true)"
  actual_service="$(docker inspect "$name" --format '{{ index .Config.Labels "com.docker.compose.service" }}' 2>/dev/null || true)"
  [[ "$project" == "shinrai-factory-open-design" ]] || \
    die "accepted Factory container $name belongs to Compose project $project"
  [[ "$actual_service" == "$service" ]] || \
    die "accepted Factory container $name has Compose service $actual_service, expected $service"
  wait_long_running_container "$name" "accepted Factory/$service"
}

factory_attestation_field() {
  local key="$1"
  FACTORY_RUNTIME_ATTESTATION="$factory_runtime_attestation" node -e '
    const attestation = JSON.parse(process.env.FACTORY_RUNTIME_ATTESTATION || "{}");
    const key = process.argv[1];
    if (!Object.hasOwn(attestation, key)) process.exit(2);
    process.stdout.write(String(attestation[key]));
  ' "$key" || die "Factory runtime attestation field is unavailable: $key"
}

verify_live_factory_runtime_attestation() {
  local container="shinrai-factory-open-design"
  local image_id actual_attestation label key expected container_value image_value
  image_id="$(docker inspect "$container" --format '{{.Image}}' 2>/dev/null || true)"
  [[ "$image_id" =~ ^sha256:[a-f0-9]{64}$ ]] || \
    die "accepted Factory container does not reference an immutable image ID: $image_id"
  actual_attestation="$(
    docker exec "$container" cat /usr/share/shinrai-factory/runtime-attestation.json 2>/dev/null || true
  )"
  [[ "$actual_attestation" == "$factory_runtime_attestation" ]] || \
    die "accepted Factory runtime is stale relative to the current root; deploy Factory separately before candidate bridging"

  while IFS='|' read -r label key; do
    expected="$(factory_attestation_field "$key")"
    container_value="$(docker inspect "$container" --format "{{ index .Config.Labels \"$label\" }}" 2>/dev/null || true)"
    image_value="$(docker image inspect "$image_id" --format "{{ index .Config.Labels \"$label\" }}" 2>/dev/null || true)"
    [[ "$container_value" == "$expected" ]] || \
      die "accepted Factory container attestation label mismatch: $label"
    [[ "$image_value" == "$expected" ]] || \
      die "accepted Factory immutable image attestation label mismatch: $label"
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

wait_http() {
  local url="$1" label="$2"
  for _ in $(seq 1 120); do
    curl -fsS "$url" >/dev/null 2>&1 && return 0
    sleep 2
  done
  die "$label did not become healthy: $url"
}

# Health probes intentionally validate only a declared response subset. A
# service may add non-authority-bearing diagnostics without breaking deploys,
# while every security- or model-relevant field below remains exact.
# shellcheck disable=SC2016
JSON_HEALTH_PROBE_JS='
(async () => {
  const { isDeepStrictEqual } = require("node:util");
  const [url, expectedJson] = process.argv.slice(1);
  const expected = JSON.parse(expectedJson);
  const response = await fetch(url, { redirect: "error", signal: AbortSignal.timeout(3_000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const contentType = response.headers.get("content-type") ?? "";
  if (!/^application\/json(?:;|$)/iu.test(contentType)) throw new Error("response is not JSON");
  const raw = await response.text();
  if (Buffer.byteLength(raw, "utf8") > 65_536) throw new Error("health response is too large");
  const actual = JSON.parse(raw);
  if (actual === null || typeof actual !== "object" || Array.isArray(actual)) throw new Error("health response must be an object");
  for (const [key, value] of Object.entries(expected)) {
    if (!Object.hasOwn(actual, key) || !isDeepStrictEqual(actual[key], value)) {
      throw new Error(`health field mismatch: ${key}`);
    }
  }
})().catch((error) => {
  process.stderr.write(`[shinrai-health-probe] ${error.message}\n`);
  process.exit(1);
});
'

# shellcheck disable=SC2016
HTTP_STATUS_PROBE_JS='
(async () => {
  const url = process.argv[1];
  const response = await fetch(url, { redirect: "error", signal: AbortSignal.timeout(3_000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const body = await response.arrayBuffer();
  if (body.byteLength > 65_536) throw new Error("probe response is too large");
})().catch((error) => {
  process.stderr.write(`[shinrai-http-probe] ${error.message}\n`);
  process.exit(1);
});
'

# shellcheck disable=SC2016
MODEL_LIST_PROBE_JS='
(async () => {
  const [url, alias] = process.argv.slice(1);
  const response = await fetch(url, { redirect: "error", signal: AbortSignal.timeout(3_000) });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const raw = await response.text();
  if (Buffer.byteLength(raw, "utf8") > 65_536) throw new Error("model response is too large");
  const actual = JSON.parse(raw);
  if (!actual || !Array.isArray(actual.data) || !actual.data.some((entry) => entry && entry.id === alias)) {
    throw new Error("approved model alias is absent");
  }
})().catch((error) => {
  process.stderr.write(`[shinrai-model-probe] ${error.message}\n`);
  process.exit(1);
});
'

compose_container_id() {
  local label="$1" compose_ref="$2" service="$3"
  local compose_indirect
  [[ "$compose_ref" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]] || die "$label Compose command reference is invalid"
  compose_indirect="${compose_ref}[@]"
  local -a compose_command=("${!compose_indirect}")
  local -a ids=()
  local container_id
  while IFS= read -r container_id; do
    [[ -n "$container_id" ]] && ids+=("$container_id")
  done < <("${compose_command[@]}" ps -a -q "$service")
  [[ "${#ids[@]}" -eq 1 && "${ids[0]}" =~ ^[a-f0-9]{12,64}$ ]] || \
    die "$label service $service must have exactly one Compose-managed container"
  printf '%s' "${ids[0]}"
}

wait_long_running_container() {
  local container="$1" label="$2" snapshot status running health_defined health_status error oom
  for _ in $(seq 1 120); do
    snapshot="$(docker inspect "$container" 2>/dev/null || true)"
    if [[ -z "$snapshot" ]]; then
      sleep 2
      continue
    fi
    status="$(jq -er '.[0].State.Status' <<<"$snapshot")" || die "$label state is unreadable"
    running="$(jq -r '.[0].State.Running' <<<"$snapshot")" || die "$label running state is unreadable"
    error="$(jq -er '.[0].State.Error // ""' <<<"$snapshot")" || die "$label error state is unreadable"
    oom="$(jq -r '.[0].State.OOMKilled' <<<"$snapshot")" || die "$label OOM state is unreadable"
    [[ "$running" == "true" || "$running" == "false" ]] || die "$label running state is invalid"
    [[ "$oom" == "true" || "$oom" == "false" ]] || die "$label OOM state is invalid"
    [[ "$oom" == "false" ]] || die "$label was OOM-killed"
    [[ -z "$error" ]] || die "$label has a Docker runtime error"
    case "$status" in
      exited|dead|removing)
        die "$label stopped before readiness (status=$status)"
        ;;
      running)
        [[ "$running" == "true" ]] || die "$label has inconsistent running state"
        health_defined="$(jq -r '.[0].Config.Healthcheck != null' <<<"$snapshot")" || \
          die "$label healthcheck definition is unreadable"
        [[ "$health_defined" == "true" || "$health_defined" == "false" ]] || \
          die "$label healthcheck definition is invalid"
        if [[ "$health_defined" == "false" ]]; then
          log "$label is running (no Docker healthcheck declared)"
          return 0
        fi
        health_status="$(jq -er '.[0].State.Health.Status' <<<"$snapshot")" || \
          die "$label defines a healthcheck without health state"
        case "$health_status" in
          healthy)
            log "$label is running and healthy"
            return 0
            ;;
          starting)
            ;;
          unhealthy)
            die "$label Docker healthcheck is unhealthy"
            ;;
          *)
            die "$label Docker healthcheck has invalid status: $health_status"
            ;;
        esac
        ;;
      created)
        ;;
      *)
        die "$label is not a stable long-running service (status=$status)"
        ;;
    esac
    sleep 2
  done
  die "$label did not reach running/healthy state"
}

wait_one_shot_success() {
  local container="$1" label="$2" snapshot status exit_code error oom restart_policy
  for _ in $(seq 1 120); do
    snapshot="$(docker inspect "$container" 2>/dev/null || true)"
    if [[ -z "$snapshot" ]]; then
      sleep 2
      continue
    fi
    status="$(jq -er '.[0].State.Status' <<<"$snapshot")" || die "$label state is unreadable"
    case "$status" in
      created|running)
        sleep 2
        continue
        ;;
      exited)
        exit_code="$(jq -er '.[0].State.ExitCode' <<<"$snapshot")" || die "$label exit code is unreadable"
        error="$(jq -er '.[0].State.Error // ""' <<<"$snapshot")" || die "$label error state is unreadable"
        oom="$(jq -r '.[0].State.OOMKilled' <<<"$snapshot")" || die "$label OOM state is unreadable"
        [[ "$oom" == "true" || "$oom" == "false" ]] || die "$label OOM state is invalid"
        restart_policy="$(jq -er '.[0].HostConfig.RestartPolicy.Name // ""' <<<"$snapshot")" || \
          die "$label restart policy is unreadable"
        [[ "$exit_code" -eq 0 && "$oom" == "false" && -z "$error" ]] || \
          die "$label did not complete successfully (exit=$exit_code)"
        [[ -z "$restart_policy" || "$restart_policy" == "no" ]] || \
          die "$label must not have a restart policy"
        log "$label completed successfully with restart disabled"
        return 0
        ;;
      *)
        die "$label entered invalid one-shot state: $status"
        ;;
    esac
  done
  die "$label did not complete successfully"
}

verify_compose_runtime_matrix() {
  local label="$1" compose_ref="$2" one_shot_service="${3:-}"
  local compose_indirect
  [[ "$compose_ref" =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]] || die "$label Compose command reference is invalid"
  compose_indirect="${compose_ref}[@]"
  local -a compose_command=("${!compose_indirect}")
  local -a services=()
  local service container
  while IFS= read -r service; do
    [[ -n "$service" ]] && services+=("$service")
  done < <("${compose_command[@]}" config --services)
  [[ "${#services[@]}" -gt 0 ]] || die "$label Compose project declares no services"
  if [[ -n "$one_shot_service" ]]; then
    [[ " ${services[*]} " == *" $one_shot_service "* ]] || \
      die "$label one-shot service is not declared: $one_shot_service"
  fi
  for service in "${services[@]}"; do
    container="$(compose_container_id "$label" "$compose_ref" "$service")"
    if [[ "$service" == "$one_shot_service" ]]; then
      wait_one_shot_success "$container" "$label/$service"
    else
      wait_long_running_container "$container" "$label/$service"
    fi
  done
}

wait_container_json() {
  local container="$1" url="$2" expected_json="$3" label="$4"
  for _ in $(seq 1 120); do
    docker exec "$container" node -e "$JSON_HEALTH_PROBE_JS" "$url" "$expected_json" >/dev/null 2>&1 && {
      log "$label endpoint is ready"
      return 0
    }
    sleep 2
  done
  docker exec "$container" node -e "$JSON_HEALTH_PROBE_JS" "$url" "$expected_json" >&2 || true
  die "$label endpoint did not satisfy its readiness contract: $url"
}

wait_container_http() {
  local container="$1" url="$2" label="$3"
  for _ in $(seq 1 120); do
    docker exec "$container" node -e "$HTTP_STATUS_PROBE_JS" "$url" >/dev/null 2>&1 && {
      log "$label endpoint is ready"
      return 0
    }
    sleep 2
  done
  docker exec "$container" node -e "$HTTP_STATUS_PROBE_JS" "$url" >&2 || true
  die "$label endpoint did not satisfy its readiness contract: $url"
}

wait_container_model_alias() {
  local container="$1" url="$2" alias="$3" label="$4"
  for _ in $(seq 1 120); do
    docker exec "$container" node -e "$MODEL_LIST_PROBE_JS" "$url" "$alias" >/dev/null 2>&1 && {
      log "$label exposes the approved model alias"
      return 0
    }
    sleep 2
  done
  docker exec "$container" node -e "$MODEL_LIST_PROBE_JS" "$url" "$alias" >&2 || true
  die "$label did not expose approved model alias $alias"
}

seed_corporate_demo_calendar() {
  local container="$1"
  log "seeding candidate-only Corporate demo calendar"
  docker exec -i \
    -e SHINRAI_DEMO_TENANT=demo-corporate \
    -e SHINRAI_DEMO_CALENDAR_ACCOUNT_ID=shinrai-demo-calendar \
    -e SHINRAI_DEMO_CALENDAR_ID=calendar-shinrai-demo-work \
    "$container" node --input-type=module - <<'SEED_JS' >/dev/null
import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { CommunicationStore } from "/opt/shinrai-communications/src/store.mjs";
import { CredentialVault } from "/opt/shinrai-communications/src/security.mjs";

const tenant = process.env.SHINRAI_DEMO_TENANT;
const accountId = process.env.SHINRAI_DEMO_CALENDAR_ACCOUNT_ID;
const calendarId = process.env.SHINRAI_DEMO_CALENDAR_ID;
if (tenant !== "demo-corporate") throw new Error("demo calendar seed is restricted to Corporate demo tenant");
if (!/^[A-Za-z0-9_-]{1,128}$/u.test(accountId ?? "")) throw new Error("invalid demo calendar account id");
if (!/^[A-Za-z0-9_.:@-]{1,256}$/u.test(calendarId ?? "")) throw new Error("invalid demo calendar id");

const dbPath = process.env.SHINRAI_COMMUNICATION_DB ?? "/var/lib/shinrai-communications/communications.db";
const keyPath = process.env.SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE ?? "/run/secrets/connector_credential_key";
const encodedCredentialKey = readFileSync(keyPath);
const credentialKey = encodedCredentialKey.length === 32 ? encodedCredentialKey : Buffer.from(encodedCredentialKey.toString("utf8").trim(), "base64");
const vault = new CredentialVault(credentialKey);
const store = new CommunicationStore(dbPath);

const baseUrl = "https://shinrai.shristyverse.com/caldav-demo/";
const collectionUrl = new URL("calendars/demo/work/", baseUrl).toString();
const encrypted = vault.encrypt({
  url: baseUrl,
  username: "shinrai-demo-calendar",
  password: `candidate-demo-${randomUUID()}`
}, { tenant, account_id: accountId });

store.saveAccount("calendar", tenant, {
  id: accountId,
  label: "Shinrai Demo Calendar",
  encrypted_credentials: encrypted
});
store.saveCalendarSnapshot(tenant, accountId, {
  calendars: [{
    id: calendarId,
    account_id: accountId,
    label: "Shinrai Demo Calendar",
    remote_url: collectionUrl
  }],
  events: [{
    id: "event-shinrai-demo-kickoff",
    calendar_id: calendarId,
    uid: "event-shinrai-demo-kickoff@shinrai.local",
    title: "Shinrai Design acceptance kickoff",
    description: "Candidate-only seeded event for Corporate Calendar UI, draft, conflict, and approval verification.",
    location: "Shinrai WS",
    starts_at: "2026-08-01T08:00:00.000Z",
    ends_at: "2026-08-01T08:30:00.000Z",
    timezone: "UTC",
    all_day: false,
    attendees: ["acceptance@example.com"],
    remote_url: new URL("event-shinrai-demo-kickoff.ics", collectionUrl).toString(),
    etag: "\"shinrai-demo-seed-1\""
  }]
});

const calendars = store.listCalendars(tenant);
const events = store.listEvents(tenant);
if (!calendars.some((calendar) => calendar.id === calendarId) || !events.some((event) => event.calendar_id === calendarId)) {
  throw new Error("Corporate demo calendar seed did not persist");
}
SEED_JS
  log "candidate-only Corporate demo calendar is ready"
}

wait_host_json() {
  local url="$1" expected_json="$2" label="$3"
  for _ in $(seq 1 120); do
    node -e "$JSON_HEALTH_PROBE_JS" "$url" "$expected_json" >/dev/null 2>&1 && {
      log "$label endpoint is ready"
      return 0
    }
    sleep 2
  done
  node -e "$JSON_HEALTH_PROBE_JS" "$url" "$expected_json" >&2 || true
  die "$label endpoint did not satisfy its readiness contract: $url"
}

canonical_json_sha256() {
  # shellcheck disable=SC2016
  node -e '
    const { createHash } = require("node:crypto");
    const { readFileSync } = require("node:fs");
    const canonical = (value) => {
      if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
      if (value !== null && typeof value === "object") return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`).join(",")}}`;
      return JSON.stringify(value);
    };
    const document = JSON.parse(readFileSync(process.argv[1], "utf8"));
    process.stdout.write(`sha256:${createHash("sha256").update(canonical(document)).digest("hex")}`);
  ' "$1"
}

main() {

command -v docker >/dev/null || die "Docker is required"
command -v node >/dev/null || die "Node.js is required"
command -v git >/dev/null || die "Git is required"
command -v curl >/dev/null || die "curl is required"
command -v jq >/dev/null || die "jq is required"
[[ -d "$REPO/.git" || -f "$REPO/.git" ]] || die "workspace repository not found: $REPO"
trusted_regular_file "$ENV_FILE" "candidate environment"
[[ "$(file_mode "$ENV_FILE")" == "600" ]] || die "candidate environment must be mode 0600"
for path in "$LOCK_FILE" "$MODEL_REGISTRY" "$CORPORATE_COMPOSE" "$EDUCATION_COMPOSE" "$PORTAL_COMPOSE" "$FACTORY_RUNTIME_ATTESTATION_TOOL"; do
  [[ -f "$path" ]] || die "required candidate source is missing: $path"
done

platform_sha="$(jq -er '.platform.commit | select(test("^[a-f0-9]{40}$"))' "$LOCK_FILE")"
root_sha="$(git -C "$REPO" rev-parse HEAD)"
[[ -z "$(git -C "$REPO" status --porcelain --untracked-files=all)" ]] || die "WS source must be clean before candidate deployment"
node "$REPO/ops/verify-shinrai-design-repositories.mjs"
node "$REPO/ops/verify-shinrai-capability-packs.mjs"
while IFS='|' read -r relative_path lock_selector required_file; do
  vendor_root="$REPO/projects/Shinrai-Corporate/$relative_path"
  expected_vendor_sha="$(jq -er "$lock_selector | select(test(\"^[a-f0-9]{40}$\"))" "$LOCK_FILE")"
  [[ -e "$vendor_root/.git" ]] || \
    die "Corporate vendor submodule is not initialized: $relative_path"
  actual_vendor_sha="$(git -C "$vendor_root" rev-parse HEAD 2>/dev/null || true)"
  [[ "$actual_vendor_sha" == "$expected_vendor_sha" ]] || \
    die "Corporate vendor $relative_path is $actual_vendor_sha, expected $expected_vendor_sha"
  [[ -f "$vendor_root/$required_file" ]] || \
    die "Corporate vendor build input is missing: $relative_path/$required_file"
done <<'CORPORATE_VENDOR_MATRIX'
services/mail-calendar|.corporate_vendors.mail_calendar.commit|Dockerfile
vendors/meetily|.corporate_vendors.meeting_companion.commit|LICENSE.md
CORPORATE_VENDOR_MATRIX
node "$REPO/ops/agentic-chat-profiles.mjs" validate --root "$REPO" >/dev/null
for edition in Shinrai-Corporate Shinrai-Education Shinrai-Factory-Edition; do
  node "$DESIGN_ROOT/scripts/verify-edition-repo.mjs" "$REPO/projects/$edition" "$platform_sha" >/dev/null
done
factory_runtime_attestation="$(node "$FACTORY_RUNTIME_ATTESTATION_TOOL" expected --repo "$REPO")" || \
  die "Factory release attestation could not be derived from the current root"
[[ "$(factory_attestation_field root_sha)" == "$root_sha" ]] || \
  die "Factory release attestation is not bound to the current root SHA"

identity_private="$(env_value SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE)"
identity_public="$(env_value SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE)"
SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE="$identity_private" \
SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE="$identity_public" \
  "$REPO/ops/ws-shinrai-identity-keys.sh" >/dev/null

secret_path_keys=(
  SHINRAI_OPERATOR_PASSWORD_FILE
  SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE
  SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE
  SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE
  SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE
  SHINRAI_CORPORATE_GENIUS_UPSTREAM_TOKEN_FILE
  SHINRAI_EDUCATION_GENIUS_UPSTREAM_TOKEN_FILE
  SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE
  SHINRAI_CORPORATE_APPROVAL_KEY_FILE
  SHINRAI_MEETING_DRAFT_SIGNING_PRIVATE_KEY_FILE
  SHINRAI_MEETING_DRAFT_SIGNING_PUBLIC_KEY_FILE
  SHINRAI_APPROVAL_EXECUTION_PRIVATE_KEY_FILE
  SHINRAI_APPROVAL_EXECUTION_PUBLIC_KEY_FILE
  SHINRAI_EDUCATION_APPROVAL_KEY_FILE
  SHINRAI_EDUCATION_APPROVAL_EXECUTION_TOKEN_FILE
)
for key in "${secret_path_keys[@]}"; do
  value="$(env_value "$key")"
  [[ "$value" = /* ]] || die "$key must be an absolute path"
  trusted_regular_file "$value" "$key"
done

factory_secret_path_keys=(
  SHINRAI_FACTORY_OPERATOR_PASSWORD_FILE
  SHINRAI_FACTORY_SESSION_SIGNING_KEY_FILE
  SHINRAI_FACTORY_CAD_APPROVAL_SIGNING_KEY_FILE
  SHINRAI_FACTORY_CAD_BRIDGE_TOKEN_FILE
)
factory_secret_paths=()
for key in "${factory_secret_path_keys[@]}"; do
  value="$(env_value "$key")"
  [[ "$value" = /* ]] || die "$key must be an absolute path"
  factory_secret_file "$value" "$key"
  factory_secret_paths+=("$value")
done

factory_cad_artifact_hmac_key="$(env_value FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE)"
root_secret_file "$factory_cad_artifact_hmac_key" "FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE"

operator_secret_path_keys=(
  SHINRAI_OPERATOR_PASSWORD_FILE
  SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE
  SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE
  SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE
  SHINRAI_CORPORATE_GENIUS_UPSTREAM_TOKEN_FILE
  SHINRAI_EDUCATION_GENIUS_UPSTREAM_TOKEN_FILE
  SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE
  SHINRAI_CORPORATE_APPROVAL_KEY_FILE
  SHINRAI_MEETING_DRAFT_SIGNING_PRIVATE_KEY_FILE
  SHINRAI_APPROVAL_EXECUTION_PRIVATE_KEY_FILE
  SHINRAI_EDUCATION_APPROVAL_KEY_FILE
  SHINRAI_EDUCATION_APPROVAL_EXECUTION_TOKEN_FILE
)
for key in "${operator_secret_path_keys[@]}"; do
  operator_secret_file "$(env_value "$key")" "$key"
done

operator_email="$(env_value SHINRAI_OPERATOR_EMAIL)"
[[ "$operator_email" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || die "SHINRAI_OPERATOR_EMAIL is invalid"
factory_platform_origin="$(env_value SHINRAI_FACTORY_PLATFORM_ORIGIN)"
[[ "$factory_platform_origin" == "https://shinrai.shristyverse.com" ]] || \
  die "SHINRAI_FACTORY_PLATFORM_ORIGIN must be the canonical HTTPS platform origin"
factory_env="$(env_value FACTORY_OPEN_DESIGN_ENV /home/dev/.shinrai/factory-open-design.env)"
operator_secret_file "$factory_env" "Factory environment"
factory_auth_secrets_dir_count="$(grep -Ec '^FACTORY_AUTH_SECRETS_DIR=' "$factory_env" || true)"
[[ "$factory_auth_secrets_dir_count" -eq 1 ]] || \
  die "Factory environment must declare FACTORY_AUTH_SECRETS_DIR exactly once"
factory_auth_secrets_dir="$(grep -E '^FACTORY_AUTH_SECRETS_DIR=' "$factory_env")"
factory_auth_secrets_dir="${factory_auth_secrets_dir#*=}"
[[ "$factory_auth_secrets_dir" = /* ]] || die "Factory auth-secret directory must be absolute"
factory_auth_secrets_dir="$(sudo -n realpath -e -- "$factory_auth_secrets_dir")" || \
  die "Factory auth-secret directory is unreadable"
for factory_secret_path in "${factory_secret_paths[@]}"; do
  [[ "$(dirname "$factory_secret_path")" == "$factory_auth_secrets_dir" ]] || \
    die "candidate Factory auth-secret paths must all use FACTORY_AUTH_SECRETS_DIR"
done
factory_env_cad_artifact_key_count="$(grep -Ec '^FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=' "$factory_env" || true)"
[[ "$factory_env_cad_artifact_key_count" -eq 1 ]] || \
  die "Factory environment must declare FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE exactly once"
factory_env_cad_artifact_key="$(grep -E '^FACTORY_CAD_ARTIFACT_HMAC_KEY_HOST_FILE=' "$factory_env")"
factory_env_cad_artifact_key="${factory_env_cad_artifact_key#*=}"
[[ "$factory_env_cad_artifact_key" == "$factory_cad_artifact_hmac_key" ]] || \
  die "candidate and accepted Factory environments must bind the same CAD artifact-integrity key path"
verify_factory_cad_artifact_key_independence "$factory_cad_artifact_hmac_key" "$factory_env"
[[ "$(grep -Ec '^FACTORY_MODEL_TOPOLOGY=umbrella$' "$factory_env" || true)" -eq 1 ]] || \
  die "Factory environment must select FACTORY_MODEL_TOPOLOGY=umbrella"
factory_allowed_origins="$(sed -n 's/^OPEN_DESIGN_ALLOWED_ORIGINS=//p' "$factory_env" | tail -n 1)"
[[ -n "$factory_allowed_origins" && ",$factory_allowed_origins," == *",$factory_platform_origin,"* ]] || \
  die "accepted Factory daemon does not admit the canonical platform browser origin"

edge_network="$(env_value SHINRAI_EDGE_NETWORK shinrai-edge-candidate)"
identity_network="$(env_value SHINRAI_PLATFORM_IDENTITY_NETWORK shinrai-platform-identity-net)"
meeting_identity_network="$(env_value SHINRAI_MEETING_IDENTITY_NETWORK shinrai-meeting-identity-net)"
factory_edge_network="$(env_value SHINRAI_FACTORY_EDGE_NETWORK shinrai-factory-edge)"
factory_auth_edge_network="$(env_value SHINRAI_FACTORY_AUTH_EDGE_NETWORK shinrai-factory-open-design_factory-auth-edge-net)"
connector_network="$(env_value SHINRAI_CORPORATE_CONNECTOR_NETWORK shinrai-corporate-connectors-candidate)"
assert_safe_name SHINRAI_EDGE_NETWORK "$edge_network"
assert_safe_name SHINRAI_PLATFORM_IDENTITY_NETWORK "$identity_network"
assert_safe_name SHINRAI_MEETING_IDENTITY_NETWORK "$meeting_identity_network"
assert_safe_name SHINRAI_FACTORY_EDGE_NETWORK "$factory_edge_network"
assert_safe_name SHINRAI_FACTORY_AUTH_EDGE_NETWORK "$factory_auth_edge_network"
assert_safe_name SHINRAI_CORPORATE_CONNECTOR_NETWORK "$connector_network"
ensure_network llm-stack-net false
ensure_network "$edge_network" true
ensure_network "$identity_network" true
ensure_network "$meeting_identity_network" true
ensure_network "$connector_network" false
require_network "$factory_edge_network" false
require_network "$factory_auth_edge_network" true

# Blue/green means the candidate may observe and bridge the complete accepted
# Factory package, but it must not build, start, restart, or force-recreate any
# accepted Factory runtime service. Every long-running base/umbrella service is
# bound to its exact Compose project and service label before candidate work begins.
while IFS='|' read -r container service; do
  require_factory_service_container "$container" "$service"
done <<'FACTORY_RUNTIME_MATRIX'
shinrai-factory-open-design|factory-open-design
shinrai-factory-auth-gateway|factory-auth-gateway
shinrai-factory-cad-executor|factory-cad-executor
shinrai-factory-open-design-proxy|factory-open-design-proxy
shinrai-factory-public-edge|factory-public-edge
shinrai-factory-mail-intake|factory-mail-intake
shinrai-factory-llm|factory-llm
shinrai-factory-embed|factory-embed
shinrai-factory-rerank|factory-rerank
shinrai-factory-llm-proxy|factory-llm-proxy
shinrai-factory-gbrain|factory-gbrain
shinrai-factory-evidence-indexer|factory-evidence-indexer
FACTORY_RUNTIME_MATRIX
verify_live_factory_daemon_privilege_boundary
verify_live_factory_cad_artifact_key_mount "$factory_cad_artifact_hmac_key"
[[ "$(docker inspect shinrai-factory-llm --format '{{.Config.Image}}' 2>/dev/null || true)" == caddy:2-alpine* ]] || \
  die "accepted Factory is not already attached to the umbrella model topology"
for bridge in shinrai-factory-embed shinrai-factory-rerank; do
  [[ "$(docker inspect "$bridge" --format '{{.Config.Image}}' 2>/dev/null || true)" == caddy:2-alpine* ]] || \
    die "accepted Factory bridge $bridge is not attached to the umbrella model topology"
done
verify_live_factory_runtime_attestation
log "accepted Factory container/image attestation matches the current root; candidate bridging is admitted"
if docker inspect shinrai-factory-platform-edge >/dev/null 2>&1; then
  die "an existing Factory platform-edge container is attached or retained; candidate alias would be ambiguous"
fi

log "verifying the already-running exact signed Shinrai Models runtime without recreation"
"$REPO/ops/ws-llm-switch.sh" verify
trusted_regular_file "$MODEL_ENV" "signed model runtime environment"
[[ "$(file_mode "$MODEL_ENV")" == "600" ]] || die "signed model runtime environment must be mode 0600"
[[ "$(grep -Ec "^SHINRAI_(GENIUS_UPSTREAM|MODEL_UPSTREAM_IDENTITY|SERVING_CONFIG_DIGEST|MODEL_RUNTIME_ATTESTATION_FILE|MODEL_ATTESTATION_PUBLIC_KEY_FILE|MODEL_ATTESTATION_PUBLIC_DIR)='[^']+'$" "$MODEL_ENV" || true)" -eq 6 ]] || \
  die "signed model runtime environment has an unexpected schema"
[[ "$(grep -Ec '^SHINRAI_' "$MODEL_ENV" || true)" -eq 6 ]] || die "signed model runtime environment contains undeclared variables"
set -a
# shellcheck disable=SC1090
source "$MODEL_ENV"
set +a
trusted_directory "$SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR" "public model-attestation directory"
[[ "$(file_mode "$SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR")" == "755" ]] || \
  die "public model-attestation directory must be mode 0755"
trusted_regular_file "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE" "signed model runtime attestation"
[[ "$(file_mode "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE")" == "444" ]] || \
  die "signed model runtime attestation must be mode 0444"
trusted_regular_file "$SHINRAI_MODEL_ATTESTATION_PUBLIC_KEY_FILE" "model attestation public key"
[[ "$(file_mode "$SHINRAI_MODEL_ATTESTATION_PUBLIC_KEY_FILE")" == "444" ]] || \
  die "model attestation public key must be mode 0444"
[[ "$(dirname "$(realpath "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE")")" == "$(realpath "$SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR")" ]] || \
  die "signed runtime attestation is outside the public publication directory"
[[ "$(dirname "$(realpath "$SHINRAI_MODEL_ATTESTATION_PUBLIC_KEY_FILE")")" == "$(realpath "$SHINRAI_MODEL_ATTESTATION_PUBLIC_DIR")" ]] || \
  die "attestation public key is outside the public publication directory"

short_platform="${platform_sha:0:12}"
short_root="${root_sha:0:12}"
export SHINRAI_PLATFORM_SHA="$platform_sha"
export SHINRAI_DESIGN_IMAGE="shinrai-design-native:$short_platform"
export SHINRAI_GROK_RUNTIME_IMAGE="shinrai-grok-build:$short_platform"
export SHINRAI_MODEL_PROXY_IMAGE="shinrai-model-proxy:$short_platform"
export SHINRAI_PORTAL_IMAGE="shinrai-design-portal:$short_platform"
export SHINRAI_FACTORY_PLATFORM_EDGE_IMAGE="shinrai-factory-platform-edge-candidate:$short_root"
export SHINRAI_EDGE_IMAGE="shinrai-design-candidate-edge:$short_root"
SHINRAI_GBRAIN_IMAGE="$(env_value SHINRAI_GBRAIN_IMAGE "shinrai-gbrain:$short_root")"
export SHINRAI_GBRAIN_IMAGE
SHINRAI_INGEST_IMAGE="$(env_value SHINRAI_INGEST_IMAGE "shinrai-ingest:$short_root")"
export SHINRAI_INGEST_IMAGE
export SHINRAI_EDGE_NETWORK="$edge_network"
export SHINRAI_PLATFORM_IDENTITY_NETWORK="$identity_network"
export SHINRAI_MEETING_IDENTITY_NETWORK="$meeting_identity_network"
export SHINRAI_FACTORY_EDGE_NETWORK="$factory_edge_network"
export SHINRAI_FACTORY_AUTH_EDGE_NETWORK="$factory_auth_edge_network"
export SHINRAI_CORPORATE_CONNECTOR_NETWORK="$connector_network"

log "building one Shinrai Design platform image set at $platform_sha"
docker build --file "$DESIGN_ROOT/runtime/shell/Dockerfile" \
  --build-arg "SHINRAI_PLATFORM_SHA=$platform_sha" \
  --tag "$SHINRAI_DESIGN_IMAGE" "$DESIGN_ROOT"
docker build --file "$DESIGN_ROOT/runtime/grok/Dockerfile" \
  --tag "$SHINRAI_GROK_RUNTIME_IMAGE" "$DESIGN_ROOT"
docker build --file "$DESIGN_ROOT/runtime/model-proxy/Dockerfile" \
  --tag "$SHINRAI_MODEL_PROXY_IMAGE" "$DESIGN_ROOT"
docker build --file "$DESIGN_ROOT/runtime/portal/Dockerfile" \
  --tag "$SHINRAI_PORTAL_IMAGE" "$DESIGN_ROOT"
docker build --file "$REPO/deploy/factory-open-design/platform-edge/Dockerfile" \
  --tag "$SHINRAI_FACTORY_PLATFORM_EDGE_IMAGE" "$REPO/deploy/factory-open-design/platform-edge"
docker build --file "$REPO/deploy/shinrai-design/Dockerfile.edge" \
  --tag "$SHINRAI_EDGE_IMAGE" "$REPO/deploy/shinrai-design"
docker build --tag "$SHINRAI_GBRAIN_IMAGE" "$REPO/services/gbrain"
docker build --tag "$SHINRAI_INGEST_IMAGE" "$REPO/services/document-ingest"

corporate=(docker compose --env-file "$ENV_FILE" -f "$CORPORATE_COMPOSE")
education=(docker compose --env-file "$ENV_FILE" -f "$EDUCATION_COMPOSE")
portal=(docker compose --env-file "$ENV_FILE" -f "$PORTAL_COMPOSE")
"${corporate[@]}" config -q
"${education[@]}" config -q
"${portal[@]}" config -q

# Builds can legitimately exceed the 15-minute startup lease. Republish from
# the still-live container immediately before proxy creation, re-source the
# resulting digest, then independently cross-check signed instance/image IDs
# against Docker inspect. No Docker socket enters an edition container.
log "refreshing and live-verifying the signed model lease immediately before proxy startup"
quiesce_model_attestation_refresh_timer
trap restore_model_attestation_refresh_timer EXIT
"$REPO/ops/ws-model-runtime-attestation.sh" refresh
set -a
# shellcheck disable=SC1090
source "$MODEL_ENV"
set +a
"$REPO/ops/ws-model-runtime-attestation.sh" verify

log "starting isolated Corporate and Education replacement candidates"
"${corporate[@]}" up -d --build --remove-orphans
"${education[@]}" up -d --build --remove-orphans

log "starting a candidate-only Factory SSO edge without mutating the accepted Factory runtime"
log "starting the loopback-only unified launcher and candidate edge"
"${portal[@]}" up -d --remove-orphans
candidate_port="$(env_value SHINRAI_CANDIDATE_PORT 3210)"
[[ "$candidate_port" =~ ^[0-9]+$ && "$candidate_port" -ge 1024 && "$candidate_port" -le 65535 ]] || die "SHINRAI_CANDIDATE_PORT is invalid"

log "verifying the fail-closed candidate service-health matrix"
verify_compose_runtime_matrix "Corporate" corporate
verify_compose_runtime_matrix "Education" education
verify_compose_runtime_matrix "Platform" portal identity-seed

corporate_edition_id="$(compose_container_id "Corporate" corporate edition)"
corporate_communications_id="$(compose_container_id "Corporate" corporate communications)"
corporate_meeting_id="$(compose_container_id "Corporate" corporate meeting)"
education_edition_id="$(compose_container_id "Education" education edition)"
portal_id="$(compose_container_id "Platform" portal portal)"
identity_broker_id="$(compose_container_id "Platform" portal identity-device-broker)"
factory_platform_edge_id="$(compose_container_id "Platform" portal factory-platform-edge-candidate)"

seed_corporate_demo_calendar "$corporate_communications_id"

model_alias="$(jq -er '.production.alias | select(. == "shinrai-genius")' "$MODEL_REGISTRY")"
model_artifact_digest="$(jq -er '.production.artifact_digest | select(test("^sha256:[a-f0-9]{64}$"))' "$MODEL_REGISTRY")"
runtime_attestation_digest="$(canonical_json_sha256 "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE")"
[[ "$runtime_attestation_digest" =~ ^sha256:[a-f0-9]{64}$ ]] || die "model runtime attestation digest is invalid"
runtime_container_id="$(jq -er '.statement.container_id | select(test("^[a-f0-9]{64}$"))' "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE")"
runtime_image_id="$(jq -er '.statement.image_id | select(test("^sha256:[a-f0-9]{64}$"))' "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE")"
runtime_attestation_expires_at="$(jq -er '.statement.expires_at | select(type == "string")' "$SHINRAI_MODEL_RUNTIME_ATTESTATION_FILE")"

corporate_model_health="$(jq -cn \
  --arg product corporate \
  --arg alias "$model_alias" \
  --arg artifact "$model_artifact_digest" \
  --arg upstream "$SHINRAI_MODEL_UPSTREAM_IDENTITY" \
  --arg serving "$SHINRAI_SERVING_CONFIG_DIGEST" \
  --arg attestation "$runtime_attestation_digest" \
  --arg container "$runtime_container_id" \
  --arg image "$runtime_image_id" \
  --arg expires "$runtime_attestation_expires_at" \
  '{status:"ready", product:$product, model_alias:$alias, model_artifact_digest:$artifact, model_container_id:$container, model_image_id:$image, model_upstream_identity:$upstream, serving_config_digest:$serving, runtime_attestation_digest:$attestation, runtime_attestation_expires_at:$expires, stateful:false}')"
education_model_health="$(jq -cn \
  --arg product education \
  --arg alias "$model_alias" \
  --arg artifact "$model_artifact_digest" \
  --arg upstream "$SHINRAI_MODEL_UPSTREAM_IDENTITY" \
  --arg serving "$SHINRAI_SERVING_CONFIG_DIGEST" \
  --arg attestation "$runtime_attestation_digest" \
  --arg container "$runtime_container_id" \
  --arg image "$runtime_image_id" \
  --arg expires "$runtime_attestation_expires_at" \
  '{status:"ready", product:$product, model_alias:$alias, model_artifact_digest:$artifact, model_container_id:$container, model_image_id:$image, model_upstream_identity:$upstream, serving_config_digest:$serving, runtime_attestation_digest:$attestation, runtime_attestation_expires_at:$expires, stateful:false}')"

corporate_shell_health="$(jq -cn --arg platform "$platform_sha" \
  '{status:"ready", edition:"corporate", platform_sha:$platform, workspace:"design-engine-native", design_engine_ready:true, agent_host_ready:true, approvals_ready:true}')"
education_shell_health="$(jq -cn --arg platform "$platform_sha" \
  '{status:"ready", edition:"education", platform_sha:$platform, workspace:"design-engine-native", design_engine_ready:true, agent_host_ready:true, approvals_ready:true}')"

wait_container_json "$corporate_edition_id" "http://127.0.0.1:8080/health" "$corporate_shell_health" "Corporate product shell"
wait_container_json "$corporate_edition_id" "http://agent-runner:8787/healthz" \
  '{"status":"ok","edition_id":"corporate","runtime":"shinrai-build-acp","attribution":{"label":"Built by Shinrai","producer":"Shinrai"},"memory_fabric":"ready"}' \
  "Corporate Shinrai Build ACP host"
wait_container_json "$corporate_edition_id" "http://model-proxy:8000/health" "$corporate_model_health" \
  "Corporate signed model proxy"
wait_container_json "$corporate_edition_id" "http://ingest:8209/health" \
  '{"status":"healthy","service":"shinrai-ingest"}' "Corporate document ingest"
wait_container_json "$corporate_edition_id" "http://gbrain:8210/health" \
  '{"ok":true,"service":"shinrai-gbrain","embed_configured":true,"rerank_configured":true}' "Corporate GBrain"
wait_container_json "$corporate_edition_id" "http://communications:8080/health" \
  '{"status":"ready","writes":"approval_only","native_ui":"same_origin_ready","connectors":"read_only_ready"}' \
  "Corporate Mail and Calendar"
wait_container_json "$corporate_edition_id" "http://meeting:8080/health" \
  '{"status":"ready","product":"corporate","audio_retention_days":30,"writes":"approval_only","native_ui":"same_origin"}' \
  "Corporate Meeting"
wait_container_json "$corporate_meeting_id" \
  "http://shinrai-meeting-identity-broker:8081/internal/v1/meeting-device-code/health" \
  '{"status":"ready","product":"corporate","purpose":"meeting-device"}' "Corporate Meeting device-code broker path"
wait_container_json "$corporate_edition_id" "http://approval-executor:8080/health" \
  '{"status":"ready","product":"corporate","authority":"human_only","external_writes":"approval_executor_only"}' \
  "Corporate approval executor"

wait_container_json "$education_edition_id" "http://127.0.0.1:8080/health" "$education_shell_health" "Education product shell"
wait_container_json "$education_edition_id" "http://agent-runner:8787/healthz" \
  '{"status":"ok","edition_id":"education","runtime":"shinrai-build-acp","attribution":{"label":"Built by Shinrai","producer":"Shinrai"},"memory_fabric":"ready"}' \
  "Education Shinrai Build ACP host"
wait_container_json "$education_edition_id" "http://model-proxy:8000/health" "$education_model_health" \
  "Education signed model proxy"
wait_container_json "$education_edition_id" "http://ingest:8209/health" \
  '{"status":"healthy","service":"shinrai-ingest"}' "Education document ingest"
wait_container_json "$education_edition_id" "http://gbrain:8210/health" \
  '{"ok":true,"service":"shinrai-gbrain","embed_configured":true,"rerank_configured":true}' "Education GBrain"
wait_container_json "$education_edition_id" "http://assessment:8080/health" \
  '{"status":"ready","writes":"approval_only"}' "Education grading and exams"
wait_container_json "$education_edition_id" "http://approval-executor:8080/health" \
  '{"status":"ready","product":"education","authority":"human_only"}' "Education approval executor"

wait_container_json "$portal_id" "http://127.0.0.1:8080/health" \
  '{"status":"ready","service":"shinrai-identity-portal"}' "platform identity portal"
wait_container_json "$identity_broker_id" "http://127.0.0.1:8081/internal/v1/meeting-device-code/health" \
  '{"status":"ready","product":"corporate","purpose":"meeting-device"}' "platform Meeting device-code broker"
wait_container_json "$factory_platform_edge_id" "http://127.0.0.1:7462/health" \
  '{"status":"ready","service":"shinrai-factory-platform-edge"}' "Factory platform edge"
wait_container_json "shinrai-factory-open-design" "http://127.0.0.1:7456/api/ready" \
  '{"ok":true,"ready":true}' "Factory product shell"
wait_container_http "shinrai-factory-open-design" "http://factory-auth-gateway:7461/health" \
  "Factory auth gateway"
wait_container_json "shinrai-factory-open-design" "http://factory-cad-executor:7470/health" \
  '{"ok":true}' "Factory CAD executor"
wait_container_json "shinrai-factory-open-design" "http://factory-mail-intake:7460/ready" \
  '{"ready":true}' "Factory mail intake readiness"
wait_container_model_alias "shinrai-factory-open-design" "http://factory-llm-proxy:8080/v1/models" \
  "$model_alias" "Factory model proxy"
wait_container_json "shinrai-factory-open-design" "http://factory-gbrain:8210/health" \
  '{"ok":true,"service":"shinrai-gbrain","embed_configured":true,"rerank_configured":true}' "Factory GBrain"
wait_http "http://127.0.0.1:7457/factory/login" "Factory accepted loopback proxy"
wait_host_json "http://127.0.0.1:${candidate_port}/__candidate/health" \
  '{"status":"ready","platform":"shinrai-design","mode":"blue-green-candidate"}' "candidate loopback edge"
wait_http "http://127.0.0.1:${candidate_port}/login" "platform login"

for route in corporate education; do
  status="$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:${candidate_port}/${route}")"
  [[ "$status" == "303" ]] || \
    die "$route unauthenticated browser route returned unexpected HTTP $status"
done

for route in factory; do
  status="$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:${candidate_port}/${route}")"
  [[ "$status" == "200" || "$status" == "302" || "$status" == "401" ]] || \
    die "$route route returned unexpected HTTP $status"
done

install_model_attestation_refresh_timer
model_attestation_timer_quiesced=0
log "root-owned automatic 10-minute signed model lease refresh is active; expired proxies fail closed"

log "candidate ready on http://127.0.0.1:${candidate_port} at root=$root_sha platform=$platform_sha"
log "Cloudflare remains unchanged; legacy Corporate/Education data remains untouched"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
