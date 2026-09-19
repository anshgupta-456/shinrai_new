#!/usr/bin/env bash
# h200-box-audit.sh — who is consuming this H200, and what is free for SHINRAI.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Run ON the H200:
#   bash ops/h200-box-audit.sh
#   bash ~/audit.sh   # home wrapper → this file
set -euo pipefail

echo "=== top CPU consumers by user ==="
ps -eo user:20,pcpu --no-headers \
  | awk '{a[$1]+=$2} END {for (u in a) if (a[u] > 20) printf "  %-22s %8.0f%% cpu (= %.1f cores)\n", u, a[u], a[u]/100}' \
  | sort -k2 -rn | head -10

echo
echo "=== our own footprint ==="
ps -u "$(whoami)" -o pcpu,rss,args --no-headers 2>/dev/null \
  | awk '{c+=$1; m+=$2} END {printf "  %.1f cores, %.1f GB rss\n", c/100, m/1048576}'

echo
echo "=== idle capacity estimate ==="
CORES=$(nproc)
BUSY=$(ps -eo pcpu --no-headers | awk '{s+=$1} END {print s/100}')
echo "  cores: $CORES   busy: ${BUSY}   free: $(awk -v c="$CORES" -v b="$BUSY" 'BEGIN{printf "%.0f", c-b}')"

echo
echo "=== memory headroom ==="
free -g | awk '/^Mem:/ {printf "  total %s GB, available %s GB\n", $2, $7}'

echo
echo "=== GPU ownership ==="
gpurun --status 2>/dev/null | head -8 || echo "  gpurun not on PATH"

echo
echo "=== per-GPU device nodes ==="
ls -l /dev/nvidia[0-9] 2>/dev/null | awk '{print "  " $NF}' || echo "  no /dev/nvidia*"
