#!/usr/bin/env bash
# Sync SHINRAI GitHub labels to the domain operating model.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
set -euo pipefail

REPO="${1:-jaishy0x/SHINRAI}"

upsert_label() {
  local name="$1"
  local color="$2"
  local desc="$3"
  if gh label view "$name" --repo "$REPO" >/dev/null 2>&1; then
    gh label edit "$name" --repo "$REPO" --color "$color" --description "$desc" >/dev/null
  else
    gh label create "$name" --repo "$REPO" --color "$color" --description "$desc" >/dev/null
  fi
  printf 'synced %s\n' "$name"
}

upsert_label "area:ai-appliance" "5B5FC7" "AI gateway, model serving, MCP, capacity, appliance profiles"
upsert_label "area:backend" "0E8A16" "Core BE, auth, moat, approvals, sync, API contracts"
upsert_label "area:frontend" "1D76DB" "Frontend UI, UX, design system, route behavior"
upsert_label "area:rag-ingest" "5319E7" "GBrain, ingest, ASR, citations, memory retrieval"
upsert_label "area:agent-runtime" "FBCA04" "Hermes runtime, SHINRAI tools, orchestration, memory"
upsert_label "area:infra-ops" "B60205" "Docker, deploy, backup, tunnels, workstation ops"
upsert_label "area:docs-pm" "C5DEF5" "Architecture, roadmap, operating model, PM hygiene"
upsert_label "area:qa-evals" "D4C5F9" "Browser proof, evals, security, client readiness"

upsert_label "product:corporate" "006B75" "Corporate workspace surface"
upsert_label "product:education" "7057FF" "Education workspace surface"
upsert_label "product:shared" "BFDADC" "Shared product infrastructure or code"

upsert_label "plane:edge-client" "BFD4F2" "Browser/PWA/desktop user client plane"
upsert_label "plane:product-server" "BFE5BF" "Core product server plane"
upsert_label "plane:ai-appliance" "D7BDE2" "On-prem model appliance plane"
upsert_label "plane:workstation" "FAD8C7" "WS development/deploy environment"

upsert_label "risk:security" "D93F0B" "Security, auth, secret, injection, or hardening risk"
upsert_label "risk:data-separation" "D93F0B" "Tenant/product separation or privacy risk"
upsert_label "risk:deployment" "D93F0B" "Deploy, rollback, migration, or infra risk"
upsert_label "risk:client-test" "D93F0B" "Client acceptance, UX trust, or readiness risk"
upsert_label "risk:performance" "D93F0B" "Latency, capacity, memory, or throughput risk"

upsert_label "status:blocked" "000000" "Blocked by credential, infra, decision, or dependency"
upsert_label "status:needs-browser-proof" "F9D0C4" "Needs rendered Browser verification"
upsert_label "status:needs-ws-deploy" "F9D0C4" "Needs WS deployment or live smoke"
upsert_label "status:needs-eval" "F9D0C4" "Needs eval evidence before promotion"
upsert_label "status:ready-for-review" "0E8A16" "Local verification complete and ready for review"
