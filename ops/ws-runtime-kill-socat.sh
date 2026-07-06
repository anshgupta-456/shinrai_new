#!/usr/bin/env bash
# Kill stale socat bridges that shadow the live hermes gateways on docker0.
set -euo pipefail
pkill -f 'socat TCP-LISTEN:880[1-5],bind=172.17.0.1' 2>/dev/null || true
sleep 1
echo "socat bridges on 8801-8805 cleared"
