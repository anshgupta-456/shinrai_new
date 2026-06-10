#!/bin/sh
# Ensure the mounted ns volume is writable by the runtime user (compose volumes
# are created root-owned on first boot).
set -e
mkdir -p /data/gbrain
chown -R shinrai:shinrai /data/gbrain
exec runuser -u shinrai -- "$@"
