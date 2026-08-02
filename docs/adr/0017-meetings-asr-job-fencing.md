---
title: "ADR-0017: Meetings ASR job fencing and cancel"
tags: [adr, meetings, asr]
---

# ADR-0017: Meetings ASR job fencing and cancel

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-08
- **Closes:** BUG-08

## Context

Recovery marks `running` stages failed on boot; ASR sidecar may still run with no job linkage.

## Problem

Reviewer correct: orphan CPU; late responses; no cancel.

## Decision

1. Every ASR invocation carries `job_id` (= `stage_attempt_id` UUID) and `generation` (= integer on `meeting_stages`, increments each attempt).
2. ASR request JSON adds optional fields: `job_id`, `generation`, `cancel_check_token` (opaque). Sidecar echoes them in response.
3. Orchestrator **ignores** ASR HTTP responses whose `job_id`/`generation` ≠ current stage attempt (late response after restart/cancel).
4. `POST /agent/meetings/runs/:run_id/cancel` (new): sets run `cancelled`; increments generation; best-effort `POST {ASR}/v1/cancel` with `job_id` (sidecar additive; if unimplemented, ignore + rely on generation fence).
5. On BE restart: Recovery marks running failed **and** increments generation so late ASR cannot commit.
6. Sidecar SHOULD track `active_job_id` and abort cooperatively when cancel received (P0 API contract; cooperative abort implementation may land with M3).

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| Kill ASR process on cancel | Too coarse; shared multi-tenant sidecar |
| No fence, only cancel | Late response still corrupts |

## Consequences

Additive ASR API fields (backward compatible). Cancel endpoint required for orchestrator ON.

## Migration Strategy

Old ASR ignoring new fields still works; fence on client side alone until sidecar cancel ships.
