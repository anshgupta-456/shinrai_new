#!/usr/bin/env bash
# Emit product-plane env for Spark/H200 + laptop cutover (FULL — not retrieval-only).
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# Usage:
#   source <(bash ops/h200-spark-product-cutover-env.sh | sed 's/^/export /')
#   bash ops/h200-spark-product-cutover-env.sh               # print fragment
#   bash ops/h200-spark-product-cutover-env.sh --apply       # write/merge ~/.shinrai/spark-cutover.env
#   bash ops/h200-spark-product-cutover-env.sh --scrub FILE  # remove stale Qwen/FastLane keys from FILE
#
# Prerequisites on H200: bash ops/h200-server-bringup.sh && bash ops/h200-genius-openai-proxy.sh --background
# Laptop tunnel must forward 8900/8910/9010/8211/8209 (see ops/h200-spark-laptop-tunnel.sh).
#
# Defaults (Era B / B1):
#   - Genius OpenAI → :8910 proxy (Hermes/BE/Factory) — NOT bare Spark /v1/generate
#   - Fast-lane COLLAPSED (explicit empty) → genius fallback
#   - Qwen9B OPTIONAL OFF (explicit empty) → no llm-qwen9b DNS / connection attempts
#   - Embed/rerank → Spark :8900
#   - OCR/ASR → H200 siblings via tunnel
#   - Factory CAD :8420–8422 stays on laptop product CPU (not this fragment)
#   - SIL sidecar :8700 OPTIONAL OFF — Spark native :8900 + product OCR; Core
#     strangler stays Hermes until SIL_ORCHESTRATOR=1 is set explicitly
#
# Optional (M3 — set only when sidecar is warm; otherwise leave empty):
#   SHINRAI_QWEN9B_DOC_URL / FACTORY_QWEN9B_* / FACTORY_VISION_BACKEND=qwen9b
#   SHINRAI_FASTLANE_URL / SHINRAI_BE_FASTLANE_URL  (requires founder gate / new OAD for Spark co-resident)
# Optional (M6 — SIL laptop bring-up):
#   bash ops/ws-sil-ga-env.sh → sil.env; then uncomment SIL_ORCHESTRATOR + SIL_BASE_URL
#   Prove: npx tsx ops/laptop-sil-m6-prove.ts
set -euo pipefail

GATEWAY="${SHINRAI_SPARK_URL:-http://127.0.0.1:8900}"
GENIUS_OPENAI="${SHINRAI_GENIUS_URL:-http://127.0.0.1:8910/v1}"
# Laptop+tunnel → H200 bare OCR :9010. WS compose publish remains :9011.
OCR_HOST="${SIL_PRODUCT_OCR_URL:-http://127.0.0.1:9010/v1/parse}"
ASR_HOST="${SHINRAI_ASR_URL:-http://127.0.0.1:8211}"
CUTOVER_TOKEN="${SHINRAI_SPARK_TOKEN:?set SHINRAI_SPARK_TOKEN in the environment}"
OUT_FILE="${SHINRAI_SPARK_CUTOVER_ENV_FILE:-$HOME/.shinrai/spark-cutover.env}"
APPLY=0
SCRUB_FILE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --scrub)
      SCRUB_FILE="${2:-}"
      [[ -n "$SCRUB_FILE" ]] || { echo "ERROR: --scrub requires a file path" >&2; exit 1; }
      shift 2
      ;;
    -h|--help)
      sed -n '2,28p' "$0"
      exit 0
      ;;
    *)
      echo "ERROR: unknown arg: $1" >&2
      exit 1
      ;;
  esac
done

# Keys that must not linger pointing at Era A DNS / ports under Era B cutover.
STALE_KEY_RE='^(SHINRAI_FASTLANE_URL|SHINRAI_BE_FASTLANE_URL|SHINRAI_FASTLANE_MODEL|SHINRAI_QWEN9B_DOC_URL|SHINRAI_QWEN9B_DOC_MODEL|FACTORY_QWEN9B_VL_URL|FACTORY_QWEN9B_DOC_URL|FACTORY_QWEN9B_VL_MODEL|FACTORY_QWEN9B_DOC_MODEL)='
STALE_VALUE_RE='llm-qwen9b|:8004/|:8009/'

scrub_file() {
  local f="$1"
  [[ -f "$f" ]] || return 0
  local tmp
  tmp="$(mktemp)"
  local enable_qwen=0
  if grep -q '^SHINRAI_CUTOVER_ENABLE_QWEN=1' "$f" 2>/dev/null \
    || [[ "${SHINRAI_CUTOVER_ENABLE_QWEN:-0}" == "1" ]]; then
    enable_qwen=1
  fi
  if [[ "$enable_qwen" -eq 1 ]]; then
    # M3: preserve optional Qwen keys; still scrub FastLane (:8004) only
    grep -Ev '^(SHINRAI_FASTLANE_URL|SHINRAI_BE_FASTLANE_URL|SHINRAI_FASTLANE_MODEL)=' "$f" \
      | grep -Ev ':8004/' >"$tmp" || true
  else
    # Drop stale optional keys entirely; fragment re-adds explicit empties on --apply.
    grep -Ev "$STALE_KEY_RE" "$f" | grep -Ev "$STALE_VALUE_RE" >"$tmp" || true
  fi
  if ! cmp -s "$f" "$tmp" 2>/dev/null; then
    mv "$tmp" "$f"
    echo "scrubbed stale FastLane/Qwen keys: $f (enable_qwen=$enable_qwen)"
  else
    rm -f "$tmp"
    echo "no stale FastLane/Qwen keys: $f"
  fi
}

fragment() {
  cat <<EOF
# Spark + H200 product cutover — genius OpenAI proxy + retrieval + OCR/ASR
# Matrix: docs/implementation/product-ws-to-spark-local-matrix.md
# Audit M1: docs/implementation/multi-model-topology-audit-2026-08-05.md
SHINRAI_SPARK_URL=${GATEWAY}
SHINRAI_SPARK_EMBED_MODEL=embed
SHINRAI_SPARK_RERANK_MODEL=rerank
# Must match H200 ~/.shinrai/spark-dev-tokens.txt when H200_SPARK_TOKEN_IDENTITY=1
SHINRAI_SPARK_TOKEN=${CUTOVER_TOKEN}
SHINRAI_SPARK_TOKEN_MAP={"tenant-corp":{"token":"${CUTOVER_TOKEN}","spark_tenant":"dev-tenant"}}
SHINRAI_EMBED_URL=${GATEWAY}
SHINRAI_EMBED_BACKEND=spark
SHINRAI_RERANK_URL=${GATEWAY}
SHINRAI_RERANK_BACKEND=spark
# Genius OpenAI (Hermes / BE llm.ts / Factory QA) — authenticated proxy, not WS :8003
SHINRAI_GENIUS_URL=${GENIUS_OPENAI}
SHINRAI_BE_GENIUS_URL=${GENIUS_OPENAI}
SHINRAI_GENIUS_MODEL=${SHINRAI_GENIUS_MODEL:-shinrai-genius}
# Bearer for OpenAI clients (Hermes custom provider + BE llm.ts)
OPENAI_API_KEY=${CUTOVER_TOKEN}
SHINRAI_GENIUS_API_KEY=${CUTOVER_TOKEN}
# ── Optional OFF (Era B) — explicit empty prevents base-compose llm-qwen9b / :8004 defaults ──
# Do NOT set these unless an optional sidecar is warm (M3) or founder opens a fast-lane gate.
SHINRAI_FASTLANE_URL=
SHINRAI_BE_FASTLANE_URL=
SHINRAI_QWEN9B_DOC_URL=
FACTORY_QWEN9B_VL_URL=
FACTORY_QWEN9B_DOC_URL=
FACTORY_VISION_BACKEND=gemma
FACTORY_WORKER_DEFAULT=gemma
# Product OCR ≠ Spark /v1/ocr (P5-C4)
SIL_PRODUCT_OCR_URL=${OCR_HOST}
SHINRAI_UNLIMITED_OCR_URL=${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}
SHINRAI_ASR_URL=${ASR_HOST}
SHINRAI_INGEST_URL=${SHINRAI_INGEST_URL:-http://127.0.0.1:8209}
SHINRAI_BRAIN_URL=${SHINRAI_BRAIN_URL:-http://127.0.0.1:8210}
# ── SIL (M6) — Spark-native generate/embed/rerank; NOT Genius OpenAI :8910 ──
# SIL talks Spark public HTTP at :8900 (aliases genius/embed/rerank). Hermes/BE
# llm / Factory stay on :8910 OpenAI proxy. Token mirrors SHINRAI_SPARK_TOKEN.
SIL_SPARK_BASE_URL=${GATEWAY}
SIL_SPARK_TOKEN=${CUTOVER_TOKEN}
# Core strangler DEFAULT OFF — enable only when SIL sidecar :8700 is warm:
#   bash ops/ws-sil-ga-env.sh --apply
#   SIL_ORCHESTRATOR=1
#   SIL_BASE_URL=http://127.0.0.1:8700
#   SIL_INTEL_TOKEN=<from sil sidecar / secrets>
# Do NOT default SIL_ORCHESTRATOR=1 in cutover (unstarted :8700 would break chat).
# Factory CAD product plane (laptop CPU) — bash ops/laptop-factory-cutover-up.sh --up
SHINRAI_FACTORY_URL=${SHINRAI_FACTORY_URL:-http://127.0.0.1:8420}
# Factory → same genius proxy; conductor collapses to genius
FACTORY_GENIUS_URL=${GENIUS_OPENAI}
FACTORY_QA_URL=${GENIUS_OPENAI}
FACTORY_DESIGNER_URL=${GENIUS_OPENAI}
FACTORY_CONDUCTOR_URL=${GENIUS_OPENAI}
FACTORY_CONDUCTOR_MODEL=${SHINRAI_GENIUS_MODEL:-shinrai-genius}
FACTORY_UNLIMITED_OCR_URL=${SHINRAI_UNLIMITED_OCR_URL:-http://127.0.0.1:9010}
# Factory CAD stays on laptop product plane (:8420/:8421/:8422) — not tunneled here
# Bring-up: bash ops/laptop-factory-cutover-up.sh --up
# Prove:     npx tsx ops/laptop-factory-cutover-prove.ts
# Rollback:  bash ops/laptop-factory-cutover-up.sh --down
# ── Moat + read channel — SHARED SECRETS, must MATCH the H200 runtime homes ──
# Generated on the H200 by ops/h200-hermes-gbrain-bringup.sh and persisted 0600:
#   ~/.shinrai/moat-secret.txt          → SHINRAI_MOAT_SECRET
#   ~/.shinrai/runtime-service-key.txt  → SHINRAI_RUNTIME_SERVICE_KEY
# Copy both onto this plane before starting Core. They are shared, not per-plane,
# and a mismatch fails in a way that does not look like a config error:
#   · moat      — Core VERIFIES the token hermes minted and never re-signs it, so
#                 a different secret makes every approval fail signature check.
#                 That reads as "the moat is broken", not "the variable is wrong".
#   · read key  — Core's /internal/read authenticates the runtime with it; a
#                 mismatch is a 401 and the agent silently loses its eyes, which
#                 reads as "the model ignored the document".
# Empty here on purpose: Core fails CLOSED on both, which is the right failure.
SHINRAI_MOAT_SECRET=${SHINRAI_MOAT_SECRET:-}
SHINRAI_RUNTIME_SERVICE_KEY=${SHINRAI_RUNTIME_SERVICE_KEY:-}
# One runtime per product (Edu⟂Corp by construction). The laptop tunnel forwards
# 8801/8802/8805; Core refuses to fall back, so a missing one answers 503.
SHINRAI_AGENT_RUNTIME_URL_CORPORATE=${SHINRAI_AGENT_RUNTIME_URL_CORPORATE:-http://127.0.0.1:8801}
SHINRAI_AGENT_RUNTIME_URL_EDUCATION=${SHINRAI_AGENT_RUNTIME_URL_EDUCATION:-http://127.0.0.1:8802}
SHINRAI_AGENT_RUNTIME_URL_FACTORY=${SHINRAI_AGENT_RUNTIME_URL_FACTORY:-http://127.0.0.1:8805}
# Per-product runtime API keys — H200 ~/.shinrai/runtime-key-<product>.txt
SHINRAI_AGENT_RUNTIME_KEY_CORPORATE=${SHINRAI_AGENT_RUNTIME_KEY_CORPORATE:-}
SHINRAI_AGENT_RUNTIME_KEY_EDUCATION=${SHINRAI_AGENT_RUNTIME_KEY_EDUCATION:-}
SHINRAI_AGENT_RUNTIME_KEY_FACTORY=${SHINRAI_AGENT_RUNTIME_KEY_FACTORY:-}
# ── Education routines + webhook ingress (E5.1 / E5.2) — DEFAULT OFF ─────────
# Both run in Core BE on THIS plane, not on the H200. Left off deliberately: a
# scheduler that starts agent turns, and a public ingress that accepts signed
# payloads, are not capabilities a bring-up should hand you by default. Whatever
# they cause is still only a MINTED DRAFT behind the moat — neither can land a
# grade — but the human should choose to switch them on.
#
# Overnight pre-grade + reminder digest. Hours are LOCAL to the box running Core.
# Verify: N pending approvals and ZERO committed grade records.
# SHINRAI_ROUTINES_ENABLED=1
# SHINRAI_ROUTINES_HOUR_START=1
# SHINRAI_ROUTINES_HOUR_END=5
# SHINRAI_ROUTINES_INTERVAL_S=1800
# SHINRAI_ROUTINES_MAX_PER_RUN=20
# SHINRAI_ROUTINES_MIN_AGE_MIN=30
# SHINRAI_ROUTINES_STALE_DAYS=3
#
# Webhook ingress: POST /hooks/<route>, HMAC over "<x-shinrai-timestamp>.<raw body>".
# The namespace is bound HERE and never read from the request body, so one leaked
# route secret cannot become a cross-tenant write. Secret must be >= 32 chars; a
# route missing any field stays 404. deliver_only runs no model.
# SHINRAI_WEBHOOK_ROUTES=lms-submission
# SHINRAI_WEBHOOK_SECRET_LMS_SUBMISSION=
# SHINRAI_WEBHOOK_TENANT_LMS_SUBMISSION=
# SHINRAI_WEBHOOK_PRODUCT_LMS_SUBMISSION=education
# SHINRAI_WEBHOOK_MODE_LMS_SUBMISSION=deliver_only
# Optional Qwen9B on H200 (example — leave commented until sidecar warm):
# SHINRAI_QWEN9B_DOC_URL=http://127.0.0.1:8009/v1
# FACTORY_QWEN9B_VL_URL=http://127.0.0.1:8009/v1
# FACTORY_QWEN9B_DOC_URL=http://127.0.0.1:8009/v1
# FACTORY_VISION_BACKEND=qwen9b
# FACTORY_WORKER_DEFAULT=qwen9b
# Optional laptop local-first (B1–B6 strangler) — requires SHINRAI_DATA_ROOT
# SHINRAI_LOCAL_FIRST=1
# SHINRAI_DATA_ROOT=\$HOME/.shinrai/workspaces
EOF
}

if [[ -n "$SCRUB_FILE" ]]; then
  scrub_file "$SCRUB_FILE"
  exit 0
fi

if [[ "$APPLY" -eq 1 ]]; then
  mkdir -p "$(dirname "$OUT_FILE")"
  if [[ -f "$OUT_FILE" ]]; then
    scrub_file "$OUT_FILE"
  fi
  if [[ -f "$OUT_FILE" ]] && grep -q '^SHINRAI_SPARK_URL=' "$OUT_FILE" 2>/dev/null; then
    # Merge hygiene empties if missing after scrub
    for key in SHINRAI_FASTLANE_URL SHINRAI_BE_FASTLANE_URL SHINRAI_QWEN9B_DOC_URL FACTORY_QWEN9B_VL_URL FACTORY_QWEN9B_DOC_URL; do
      if ! grep -q "^${key}=" "$OUT_FILE" 2>/dev/null; then
        echo "${key}=" >>"$OUT_FILE"
      fi
    done
    for key in FACTORY_VISION_BACKEND FACTORY_WORKER_DEFAULT; do
      if ! grep -q "^${key}=" "$OUT_FILE" 2>/dev/null; then
        echo "${key}=gemma" >>"$OUT_FILE"
      fi
    done
    # M6: ensure SIL Spark wiring present (do not flip SIL_ORCHESTRATOR)
    if ! grep -q '^SIL_SPARK_BASE_URL=' "$OUT_FILE" 2>/dev/null; then
      echo "SIL_SPARK_BASE_URL=${GATEWAY}" >>"$OUT_FILE"
    fi
    if ! grep -q '^SIL_SPARK_TOKEN=' "$OUT_FILE" 2>/dev/null; then
      echo "SIL_SPARK_TOKEN=${CUTOVER_TOKEN}" >>"$OUT_FILE"
    fi
    echo "hygiene merged (not overwritten): $OUT_FILE"
  else
    fragment >>"$OUT_FILE"
    echo "wrote $OUT_FILE"
  fi
  exit 0
fi

fragment
