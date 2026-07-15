#!/bin/sh
set -eu

# A named Docker volume starts root-owned.  Prepare only this owned data leaf,
# then permanently drop to the stable service identity before Python starts.
mkdir -p /data
chown factory-auth:factory-auth /data
chmod 0700 /data
exec su-exec factory-auth "$@"
