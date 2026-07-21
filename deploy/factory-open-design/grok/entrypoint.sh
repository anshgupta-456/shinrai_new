#!/bin/sh
set -eu
umask 077

: "${GROK_HOME:?GROK_HOME must be set}"
[ "$GROK_HOME" = "/app/.od/agent-home/.grok" ] || {
  printf '%s\n' "unexpected Factory Grok home" >&2
  exit 70
}

if [ "${NODE_OPTIONS+x}" = x ]; then
  unset NODE_OPTIONS
  printf '%s\n' "Factory daemon rejects inherited NODE_OPTIONS before authority handoff" >&2
  exit 70
fi
unset NODE_OPTIONS

if [ "${FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE+x}" = x ] || \
   [ "${FACTORY_CAD_ARTIFACT_HMAC_KEY_FD+x}" = x ] || \
   [ "${FACTORY_CAD_ARTIFACT_HMAC_KEY+x}" = x ]; then
  unset FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE FACTORY_CAD_ARTIFACT_HMAC_KEY_FD FACTORY_CAD_ARTIFACT_HMAC_KEY
  printf '%s\n' "Factory daemon rejects configured CAD authority custody variables" >&2
  exit 70
fi
unset FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE FACTORY_CAD_ARTIFACT_HMAC_KEY_FD FACTORY_CAD_ARTIFACT_HMAC_KEY

if [ "${1:-}" = "--prepare-shinrai-grok-home" ]; then
  [ "$#" = "1" ] && [ "$(id -u)" = "1001" ] && [ "$(id -g)" = "1001" ] || {
    printf '%s\n' "Factory Grok-home preparation must run only as UID/GID 1001" >&2
    exit 70
  }
  # This child runs before the authority descriptor is opened. It cannot make
  # root follow a mutable volume path, and it exits before the FD3 handoff.
  mkdir -p "$GROK_HOME"
  rm -f -- "$GROK_HOME/config.toml" "$GROK_HOME/requirements.toml"
  cp /usr/share/shinrai-factory-grok/config.toml "$GROK_HOME/config.toml"
  cp /usr/share/shinrai-factory-grok/requirements.toml "$GROK_HOME/requirements.toml"
  chmod 0600 "$GROK_HOME/config.toml" "$GROK_HOME/requirements.toml"
  exit 0
fi

[ "$#" = "3" ] && [ "$1" = "node" ] && \
  [ "$2" = "apps/daemon/dist/cli.js" ] && [ "$3" = "--no-open" ] || {
  printf '%s\n' "Factory daemon command is not the admitted preload chain" >&2
  exit 70
}
[ "$(id -u)" = "0" ] && [ "$(id -g)" = "0" ] || {
  printf '%s\n' "Factory custody entrypoint must begin as root" >&2
  exit 70
}

artifact_key_file="/run/secrets/shinrai-factory/cad-artifact-hmac-key"

validate_artifact_key_metadata() {
  [ -f "$artifact_key_file" ] && [ ! -L "$artifact_key_file" ] || return 1
  [ "$(stat -c %u "$artifact_key_file")" = "0" ] && \
    [ "$(stat -c %g "$artifact_key_file")" = "0" ] && \
    [ "$(stat -c %a "$artifact_key_file")" = "400" ] && \
    [ "$(stat -c %s "$artifact_key_file")" = "32" ] && \
    [ "$(stat -c %h "$artifact_key_file")" = "1" ]
}

validate_artifact_key_metadata || {
  printf '%s\n' "Factory CAD artifact-integrity key metadata is invalid" >&2
  exit 70
}

# The only preparatory child is complete before FD3 exists. Revalidate the
# authority after it exits, then use only shell builtins until same-PID exec.
su-exec 1001:1001 "$0" --prepare-shinrai-grok-home
validate_artifact_key_metadata || {
  printf '%s\n' "Factory CAD artifact-integrity key changed during preparation" >&2
  exit 70
}

exec 3<"$artifact_key_file"
unset artifact_key_file FACTORY_CAD_ARTIFACT_HMAC_KEY_FILE FACTORY_CAD_ARTIFACT_HMAC_KEY
FACTORY_CAD_ARTIFACT_HMAC_KEY_FD=3
export FACTORY_CAD_ARTIFACT_HMAC_KEY_FD
exec su-exec 1001:1001 node --max-old-space-size=768 --import /app/apps/daemon/dist/factory-cad-integrity-bootstrap.js apps/daemon/dist/cli.js --no-open
