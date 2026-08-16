---
title: "ADR-0011: Meetings mint byte-identity and executor gates"
tags: [adr, meetings, moat]
---

# ADR-0011: Meetings mint byte-identity and executor gates

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-02, BUG-11
- **Closes:** BUG-02, BUG-11
- **Does not widen:** Frozen `ApprovalActionKind` union (ADR-0004)

## Context

Minutes can be minted via Hermes tool args (model-authored) or explicit API. Orchestrator owns `minutes_draft` artifact. Agent can mint without a run/transcript on the bus.

## Problem

Reviewers correct: (1) model may seal paraphrased markdown ≠ draft hash; (2) orphan mints bypass orchestration.

## Decision

1. **Server-authoritative mint:** `POST /agent/meetings/runs/:run_id/mint` reads `minutes_draft` bytes from StorageManager and constructs moat body. Preferred path when `SHINRAI_MEETINGS_ORCHESTRATOR=1`.
2. **Byte-identity:** Before `insertDraft`, Core-BE computes `sha256(minutes_md)` and requires equality with registry `minutes_draft.content_hash`. Mismatch → `422 content_hash_mismatch`.
3. **Required mint body fields (additive strings in existing JSON body — no union widen):**
   - `meeting_id`, `minutes_md` (existing)
   - `run_id` (required when orchestrator ON)
   - `transcript_content_hash` (required when orchestrator ON)
   - `minutes_content_hash` (required when orchestrator ON)
   - `degraded` (`"0"`|`"1"`), `degraded_reason` (optional string) — see ADR-0016
4. **Executor gate (`executeMeetingMinutesWriteback`):** When orchestrator ON (or when `run_id` present in body):
   - Reject if `run_id` unknown / wrong ns
   - Reject if no `transcript_ir` artifact for run with matching `transcript_content_hash`
   - Reject if `minutes_content_hash` ≠ sha256(minutes_md)
   - Reject if run already has `minutes_committed` (ADR-0010)
5. **Agent tool path:** Remains for strangler (`AUTO_MINT=1`) but BE mint admission **must** apply the same hash gates when body includes `run_id`. If agent omits `run_id` while orchestrator ON → **reject** at insertDraft admission hook (fail-closed). When orchestrator OFF, legacy behaviour preserved.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| Capability token only for mint | Heavier; hash+run gate sufficient |
| Remove agent tool | Breaks strangler FE; deferred to M5 |
| Re-sign on executor | Forbidden by ADR-0004 |

## Consequences

- Agent cannot land orphan minutes under orchestrator ON.
- Auto-mint FE must pass hashes from generate response.
- Moat union unchanged; body is still string map.

## Migration Strategy

Orchestrator OFF: no change. Orchestrator ON: FE/API always send hashes; executor enforces. Legacy in-flight drafts without hashes expire (15m TTL).
