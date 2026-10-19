#!/usr/bin/env bash
# Keeps ONE OCR replica alive:  bash run_replica.sh <port>   (run from the ocr-server directory, venv at .venv)
#
# server.py exits by itself, after finishing its last page, when it grows past SHINRAI_OCR_MAX_RSS_MB; this loop starts a fresh process
# (models reloaded, memory back to ~0.5 GB). A process that dies at once, over and over (port taken, broken install), is retried slowly
# instead of spinning.
set -u
port="${1:?usage: run_replica.sh <port>}"
while :; do
  started=$(date +%s)
  .venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port "$port"
  rc=$?
  ran=$(( $(date +%s) - started ))
  echo "[run_replica] :$port exited rc=$rc after ${ran}s — starting again" >&2
  if (( ran < 20 )); then sleep 15; else sleep 1; fi
done
