---
title: "ADR-0020: Meetings tenant disk quotas"
tags: [adr, meetings]
---

# ADR-0020: Meetings tenant disk quotas

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-12
- **Closes:** BUG-12

## Context

3h / 250 MiB caps are per-file, not per-tenant. Shared appliance disk is a cross-tenant failure domain.

## Problem

Reviewer correct: disk full → cascade across tenants.

## Decision

1. Env-configurable quotas (defaults for appliance):
   - `SHINRAI_MEETINGS_QUOTA_BYTES_PER_TENANT` (default e.g. 50 GiB)
   - `SHINRAI_MEETINGS_QUOTA_ACTIVE_RUNS_PER_TENANT` (default 3)
   - Global watermark: reject new uploads if free disk on meetings volume `< SHINRAI_MEETINGS_DISK_RESERVE_BYTES` (default 5 GiB)
2. Admission at upload / normalize: if over quota → **507 Insufficient Storage** with `error=quota_exceeded` or `disk_reserve`.
3. Quotas counted as sum of blob bytes under `meetings/{tenant}/` (+ orphan tmp).
4. GC extended: optional delete `raw_audio` after `succeeded` + N days (`SHINRAI_MEETINGS_RAW_RETENTION_DAYS`, default unset = keep) — **not** required for P0 close; quota alone closes availability bug.

## Alternatives considered

| Alternative | Why rejected for P0 |
|-------------|---------------------|
| Per-tenant volumes only | Ops-heavy; optional later |
| No upload until GC perfect | Still need admission control |

## Consequences

Large tenants hit 507; operator frees space or raises quota. Cross-tenant disk death mitigated.

## Migration Strategy

Env defaults conservative; existing large tenants may need quota bump on first enable.
