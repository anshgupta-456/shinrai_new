#!/usr/bin/env bash
set -euo pipefail

PRIVATE_KEY="${SHINRAI_IDENTITY_SIGNING_PRIVATE_KEY_FILE:-/home/dev/.shinrai/identity-ed25519-private.pem}"
PUBLIC_KEY="${SHINRAI_GATEWAY_ASSERTION_PUBLIC_KEY_FILE:-/home/dev/.shinrai/identity-ed25519-public.pem}"
NODE_BIN="${SHINRAI_NODE_BIN:-node}"

die() { printf '[shinrai-identity-keys] ERROR: %s\n' "$*" >&2; exit 1; }
log() { printf '[shinrai-identity-keys] %s\n' "$*"; }

command -v "$NODE_BIN" >/dev/null || die "Node.js is required: $NODE_BIN"
[[ "$PRIVATE_KEY" != "$PUBLIC_KEY" ]] || die "private and public key paths must differ"
[[ ! -L "$PRIVATE_KEY" && ! -L "$PUBLIC_KEY" ]] || die "identity key paths cannot be symlinks"
install -d -m 0700 "$(dirname "$PRIVATE_KEY")" "$(dirname "$PUBLIC_KEY")"

if [[ -e "$PRIVATE_KEY" || -e "$PUBLIC_KEY" ]]; then
  [[ -f "$PRIVATE_KEY" && -f "$PUBLIC_KEY" ]] || die "identity keypair is incomplete; refusing to overwrite it"
  "$NODE_BIN" -e '
    const { createPrivateKey, createPublicKey } = require("node:crypto");
    const { readFileSync } = require("node:fs");
    const privateKey = createPrivateKey(readFileSync(process.argv[1]));
    const derived = createPublicKey(privateKey).export({ format: "pem", type: "spki" });
    const actual = createPublicKey(readFileSync(process.argv[2])).export({ format: "pem", type: "spki" });
    if (!Buffer.from(derived).equals(Buffer.from(actual))) process.exit(1);
  ' "$PRIVATE_KEY" "$PUBLIC_KEY" || die "existing public key does not match the private key"
  chmod 0600 "$PRIVATE_KEY"
  chmod 0644 "$PUBLIC_KEY"
  log "existing Ed25519 identity keypair verified"
  exit 0
fi

umask 077
private_tmp="$(mktemp "${PRIVATE_KEY}.tmp.XXXXXX")"
public_tmp="$(mktemp "${PUBLIC_KEY}.tmp.XXXXXX")"
cleanup() { rm -f "$private_tmp" "$public_tmp"; }
trap cleanup EXIT
"$NODE_BIN" -e '
  const { generateKeyPairSync } = require("node:crypto");
  const { writeFileSync } = require("node:fs");
  const { privateKey, publicKey } = generateKeyPairSync("ed25519");
  writeFileSync(process.argv[1], privateKey.export({ format: "pem", type: "pkcs8" }), { mode: 0o600 });
  writeFileSync(process.argv[2], publicKey.export({ format: "pem", type: "spki" }), { mode: 0o644 });
' "$private_tmp" "$public_tmp"
chmod 0600 "$private_tmp"
chmod 0644 "$public_tmp"
mv "$private_tmp" "$PRIVATE_KEY"
mv "$public_tmp" "$PUBLIC_KEY"
trap - EXIT
log "created Ed25519 private signer and public edition verifier"
