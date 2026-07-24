#!/usr/bin/env bash
set -euo pipefail

ATTEMPTS="${SHINRAI_REBOOT_READINESS_ATTEMPTS:-30}"
DELAY_SECONDS="${SHINRAI_REBOOT_READINESS_DELAY_SECONDS:-10}"
CONTAINERS="${SHINRAI_REBOOT_CRITICAL_CONTAINERS:-llm-genius,shinrai-factory-open-design,shinrai-factory-auth-gateway,shinrai-factory-cad-executor,shinrai-factory-mail-intake}"
ENDPOINTS="${SHINRAI_REBOOT_HEALTH_ENDPOINTS:-http://127.0.0.1:3210/__candidate/health,http://127.0.0.1:8003/health,http://127.0.0.1:8220/health,http://127.0.0.1:8221/health}"

log() { printf '[shinrai-reboot-readiness] %s\n' "$*"; }
die() { printf '[shinrai-reboot-readiness] ERROR: %s\n' "$*" >&2; exit 1; }

require_integer() {
  local name="$1"
  local value="$2"
  local minimum="$3"
  local maximum="$4"
  [[ "$value" =~ ^[0-9]+$ ]] || die "$name must be an integer"
  (( value >= minimum && value <= maximum )) || die "$name is outside its admitted range"
}

require_integer "attempts" "$ATTEMPTS" 1 120
require_integer "delay seconds" "$DELAY_SECONDS" 0 60
command -v docker >/dev/null || die "docker is required"
command -v curl >/dev/null || die "curl is required"

IFS=',' read -r -a required_containers <<<"$CONTAINERS"
IFS=',' read -r -a required_endpoints <<<"$ENDPOINTS"
(( ${#required_containers[@]} > 0 )) || die "at least one critical container is required"
(( ${#required_endpoints[@]} > 0 )) || die "at least one health endpoint is required"

ready() {
  local container state endpoint
  docker info >/dev/null 2>&1 || return 1
  for container in "${required_containers[@]}"; do
    [[ -n "$container" ]] || return 1
    state="$(docker inspect \
      --format '{{.State.Running}}|{{.HostConfig.RestartPolicy.Name}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
      "$container" 2>/dev/null)" || return 1
    case "$state" in
      true'|'unless-stopped'|'healthy|true'|'unless-stopped'|'none) ;;
      *) return 1 ;;
    esac
  done
  for endpoint in "${required_endpoints[@]}"; do
    [[ "$endpoint" == http://127.0.0.1:* || "$endpoint" == http://localhost:* ]] || return 1
    curl -fsS --max-time 15 "$endpoint" >/dev/null || return 1
  done
}

for (( attempt = 1; attempt <= ATTEMPTS; attempt += 1 )); do
  if ready; then
    log "Docker restart policies converged and all local health contracts passed"
    exit 0
  fi
  if (( attempt < ATTEMPTS )); then
    log "not ready (attempt $attempt/$ATTEMPTS); retrying"
    sleep "$DELAY_SECONDS"
  fi
done

die "runtime did not become healthy after $ATTEMPTS attempts"
