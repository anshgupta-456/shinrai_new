#!/usr/bin/env bash
set -euo pipefail

REPO="${SHINRAI_WS_ROOT:-/home/dev/projects/shinrai-ws}"
ENV_FILE="${SHINRAI_DESIGN_CANDIDATE_ENV:-/home/dev/.shinrai/shinrai-design-candidate.env}"
SECRET_ROOT="${SHINRAI_DESIGN_SECRET_ROOT:-/home/dev/.shinrai/shinrai-design-secrets}"
NODE_BIN="${SHINRAI_NODE_BIN:-node}"

log() { printf '[shinrai-design-secrets] %s\n' "$*"; }
die() { printf '[shinrai-design-secrets] ERROR: %s\n' "$*" >&2; exit 1; }

file_uid() {
  stat -c %u "$1" 2>/dev/null || stat -f %u "$1"
}

file_mode() {
  stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1"
}

env_value() {
  local key="$1" count line value
  count="$(grep -Ec "^${key}=" "$ENV_FILE" || true)"
  [[ "$count" -eq 1 ]] || die "$key must occur exactly once in $ENV_FILE"
  line="$(grep -E "^${key}=" "$ENV_FILE")"
  value="${line#*=}"
  [[ -n "$value" && "$value" = /* ]] || die "$key must be a non-empty absolute path"
  printf '%s' "$value"
}

normalize_path() {
  "$NODE_BIN" -e 'process.stdout.write(require("node:path").resolve(process.argv[1]))' "$1"
}

safe_secret_parent() {
  local path="$1" normalized root_normal parent parent_real root_real
  normalized="$(normalize_path "$path")"
  root_normal="$(normalize_path "$SECRET_ROOT")"
  case "$normalized" in
    "$root_normal"/*) ;;
    *) die "generated secret escapes SHINRAI_DESIGN_SECRET_ROOT: $path" ;;
  esac
  parent="$(dirname "$normalized")"
  mkdir -p "$parent"
  [[ -d "$parent" && ! -L "$parent" ]] || die "secret parent is not a regular directory: $parent"
  root_real="$(realpath "$SECRET_ROOT")"
  parent_real="$(realpath "$parent")"
  case "$parent_real" in
    "$root_real"|"$root_real"/*) ;;
    *) die "secret parent resolves outside SHINRAI_DESIGN_SECRET_ROOT: $parent" ;;
  esac
  printf '%s' "$normalized"
}

validate_secret() {
  local path="$1" kind="$2"
  [[ -f "$path" && ! -L "$path" ]] || die "secret is not a regular non-symlink file: $path"
  [[ "$(file_uid "$path")" == "$(id -u)" ]] || die "secret is not owned by the deployment operator: $path"
  [[ "$(file_mode "$path")" == "600" ]] || die "secret must be mode 0600: $path"
  "$NODE_BIN" - "$path" "$kind" <<'NODE'
const { readFileSync } = require('node:fs');
const [path, kind] = process.argv.slice(2);
const bytes = readFileSync(path);
const text = bytes.toString('utf8').trim();
if (kind === 'raw32' && bytes.length !== 32) process.exit(1);
if (kind === 'hex32' && !/^[a-f0-9]{64}$/.test(text)) process.exit(1);
if (kind === 'base64-32' && Buffer.from(text, 'base64').length !== 32) process.exit(1);
if (kind === 'password' && Buffer.byteLength(text, 'utf8') < 20) process.exit(1);
NODE
}

ensure_secret() {
  local requested="$1" kind="$2" path temporary
  path="$(safe_secret_parent "$requested")"
  if [[ -e "$path" || -L "$path" ]]; then
    validate_secret "$path" "$kind" || die "existing secret has the wrong format: $path"
    return
  fi
  temporary="$(mktemp "${path}.tmp.XXXXXX")"
  cleanup_secret() { rm -f "$temporary"; }
  trap cleanup_secret RETURN
  "$NODE_BIN" - "$temporary" "$kind" <<'NODE'
const { randomBytes } = require('node:crypto');
const { writeFileSync } = require('node:fs');
const [path, kind] = process.argv.slice(2);
let value;
if (kind === 'raw32') value = randomBytes(32);
else if (kind === 'hex32') value = `${randomBytes(32).toString('hex')}\n`;
else if (kind === 'base64-32') value = `${randomBytes(32).toString('base64')}\n`;
else if (kind === 'password') value = `${randomBytes(24).toString('base64url')}\n`;
else process.exit(2);
writeFileSync(path, value, { mode: 0o600 });
NODE
  chmod 0600 "$temporary"
  [[ ! -e "$path" && ! -L "$path" ]] || die "secret appeared concurrently: $path"
  mv "$temporary" "$path"
  trap - RETURN
  validate_secret "$path" "$kind" || die "generated secret failed validation: $path"
  log "created $(basename "$path")"
}

validate_ed25519_pair() {
  local private_key="$1" public_key="$2"
  "$NODE_BIN" - "$private_key" "$public_key" <<'NODE'
const { createPrivateKey, createPublicKey } = require('node:crypto');
const { readFileSync } = require('node:fs');
const privateKey = createPrivateKey(readFileSync(process.argv[2]));
const publicKey = createPublicKey(readFileSync(process.argv[3]));
if (privateKey.asymmetricKeyType !== 'ed25519' || publicKey.asymmetricKeyType !== 'ed25519') process.exit(1);
const derived = createPublicKey(privateKey).export({ format: 'der', type: 'spki' });
const actual = publicKey.export({ format: 'der', type: 'spki' });
if (!Buffer.from(derived).equals(Buffer.from(actual))) process.exit(1);
NODE
}

ensure_ed25519_pair() {
  local requested_private="$1" requested_public="$2" private_key public_key private_tmp public_tmp
  private_key="$(safe_secret_parent "$requested_private")"
  public_key="$(safe_secret_parent "$requested_public")"
  [[ "$private_key" != "$public_key" ]] || die "Ed25519 private and public paths must differ"
  if [[ -e "$private_key" || -L "$private_key" || -e "$public_key" || -L "$public_key" ]]; then
    [[ -f "$private_key" && ! -L "$private_key" && -f "$public_key" && ! -L "$public_key" ]] || \
      die "Ed25519 keypair is incomplete"
    [[ "$(file_uid "$private_key")" == "$(id -u)" && "$(file_uid "$public_key")" == "$(id -u)" ]] || \
      die "Ed25519 keypair ownership is invalid"
    chmod 0600 "$private_key"
    chmod 0644 "$public_key"
    validate_ed25519_pair "$private_key" "$public_key" || die "Ed25519 keypair does not match"
    return
  fi
  private_tmp="$(mktemp "${private_key}.tmp.XXXXXX")"
  public_tmp="$(mktemp "${public_key}.tmp.XXXXXX")"
  cleanup_pair() { rm -f "$private_tmp" "$public_tmp"; }
  trap cleanup_pair RETURN
  "$NODE_BIN" - "$private_tmp" "$public_tmp" <<'NODE'
const { generateKeyPairSync } = require('node:crypto');
const { writeFileSync } = require('node:fs');
const { privateKey, publicKey } = generateKeyPairSync('ed25519');
writeFileSync(process.argv[2], privateKey.export({ format: 'pem', type: 'pkcs8' }), { mode: 0o600 });
writeFileSync(process.argv[3], publicKey.export({ format: 'pem', type: 'spki' }), { mode: 0o644 });
NODE
  chmod 0600 "$private_tmp"
  chmod 0644 "$public_tmp"
  [[ ! -e "$private_key" && ! -e "$public_key" ]] || die "Ed25519 keypair appeared concurrently"
  mv "$private_tmp" "$private_key"
  mv "$public_tmp" "$public_key"
  trap - RETURN
  validate_ed25519_pair "$private_key" "$public_key" || die "generated Ed25519 keypair does not match"
  log "created $(basename "$private_key") and $(basename "$public_key")"
}

command -v "$NODE_BIN" >/dev/null || die "Node.js is required"
[[ -f "$ENV_FILE" && ! -L "$ENV_FILE" ]] || die "candidate environment is missing or unsafe: $ENV_FILE"
[[ "$(file_uid "$ENV_FILE")" == "$(id -u)" && "$(file_mode "$ENV_FILE")" == "600" ]] || \
  die "candidate environment must be operator-owned mode 0600"
mkdir -p "$SECRET_ROOT"
[[ -d "$SECRET_ROOT" && ! -L "$SECRET_ROOT" ]] || die "SHINRAI_DESIGN_SECRET_ROOT must be a non-symlink directory"
chmod 0700 "$SECRET_ROOT"

identity_private="$(env_value SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE)"
identity_public="$(env_value SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE)"
SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE="$identity_private" \
SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE="$identity_public" \
  "$REPO/ops/ws-shinrai-identity-keys.sh" >/dev/null

ensure_secret "$(env_value SHINRAI_OPERATOR_PASSWORD_FILE)" password
ensure_secret "$(env_value SHINRAI_CORPORATE_MODEL_PROXY_TOKEN_FILE)" hex32
ensure_secret "$(env_value SHINRAI_EDUCATION_MODEL_PROXY_TOKEN_FILE)" hex32
ensure_secret "$(env_value SHINRAI_CORPORATE_GENIUS_UPSTREAM_TOKEN_FILE)" hex32
ensure_secret "$(env_value SHINRAI_EDUCATION_GENIUS_UPSTREAM_TOKEN_FILE)" hex32
ensure_secret "$(env_value SHINRAI_CONNECTOR_CREDENTIAL_KEY_FILE)" raw32
ensure_secret "$(env_value SHINRAI_CORPORATE_APPROVAL_KEY_FILE)" raw32
ensure_secret "$(env_value SHINRAI_EDUCATION_APPROVAL_KEY_FILE)" base64-32
ensure_secret "$(env_value SHINRAI_EDUCATION_APPROVAL_EXECUTION_TOKEN_FILE)" hex32
ensure_ed25519_pair \
  "$(env_value SHINRAI_MEETING_DRAFT_SIGNING_PRIVATE_KEY_FILE)" \
  "$(env_value SHINRAI_MEETING_DRAFT_SIGNING_PUBLIC_KEY_FILE)"
ensure_ed25519_pair \
  "$(env_value SHINRAI_APPROVAL_EXECUTION_PRIVATE_KEY_FILE)" \
  "$(env_value SHINRAI_APPROVAL_EXECUTION_PUBLIC_KEY_FILE)"

log "stable candidate secrets verified under $SECRET_ROOT"
log "the operator password value was not printed; read or replace its 0600 file locally before login"
