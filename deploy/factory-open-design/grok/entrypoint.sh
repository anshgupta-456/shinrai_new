#!/bin/sh
set -eu

: "${GROK_HOME:?GROK_HOME must be set}"

# GROK_HOME lives on Factory's named data volume.  Always replace the mutable
# copy before launching the daemon so an earlier session cannot redirect the
# agent to a public endpoint, re-enable telemetry, or widen child roles.
mkdir -p "$GROK_HOME"
cp /usr/share/shinrai-factory-grok/config.toml "$GROK_HOME/config.toml"
cp /usr/share/shinrai-factory-grok/requirements.toml "$GROK_HOME/requirements.toml"
chmod 0600 "$GROK_HOME/config.toml"
chmod 0600 "$GROK_HOME/requirements.toml"

exec "$@"
