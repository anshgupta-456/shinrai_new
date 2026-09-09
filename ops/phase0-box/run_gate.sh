#!/usr/bin/env bash
set -u
cd ~/temp_data/src/projects/shinrai/factory
OUT=~/temp_data/gate_out_$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT"
~/.local/bin/uv run --python 3.12 --with httpx python eval/run_stl_gate.py --pairs ~/temp_data/stl --api http://127.0.0.1:8420 --timeout 1500 --out "$OUT" 2>&1 | tee "$OUT/gate.log"
echo "GATE_DONE $OUT"
