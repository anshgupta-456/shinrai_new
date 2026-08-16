---
title: "ADR-0016: Meetings degraded provenance in moat body"
tags: [adr, meetings, moat]
---

# ADR-0016: Meetings degraded provenance in moat body

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-07
- **Closes:** BUG-07
- **Does not widen:** Frozen `ApprovalActionKind` union

## Context

ConfidenceEngine allows degraded/fallback paths into `awaiting_approval`. Moat body lacks degraded flags.

## Problem

Reviewer correct: approved fallback looks like normal minutes in audit.

## Decision

1. Additive moat body string fields (same pattern as other action bodies):
   - `degraded`: `"0"` | `"1"` (required when orchestrator ON)
   - `degraded_codes`: comma-separated codes (e.g. `diarization_unavailable,minutes_fallback`) or empty
   - `model_id`: genius model id used (optional but recommended)
2. Values copied from MeetingIR / stage meta at mint time (ADR-0011 server mint).
3. Executor persists these fields into minutes meta JSON (already free-form).
4. FE Approvals: if `degraded=1`, require explicit acknowledge checkbox before Approve (UX gate, not BE-only).
5. BE does **not** block approve of degraded minutes if operator acknowledges — honesty over prohibition.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| Block all degraded seals | Too harsh; fallback is product-valid with disclosure |
| Separate action_kind | Widens frozen union — forbidden |

## Consequences

Audit can prove degraded path. Additive only.

## Migration Strategy

Orchestrator ON mints always set fields. Legacy drafts without field treated as `degraded=0` until expiry.
