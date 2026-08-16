---
title: "ADR-0018: Meetings orchestrator single-writer cardinality"
tags: [adr, meetings, deployment]
---

# ADR-0018: Meetings orchestrator single-writer cardinality

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-09
- **Closes:** BUG-09

## Context

Architecture assumes one Core-BE; leases left OPEN. Future multi-replica risks split-brain.

## Problem

Reviewer correct that multi-worker without leases is unsafe.

## Decision

1. **Hard deployment constraint until superseded:** At most **one** process may execute MeetingOrchestrator stage workers against a given Core DB path.
2. Document in ops: `replicas: 1` for core-be when Meetings orchestrator enabled; or pin Meetings workers to a singleton sidecar process.
3. Lease protocol (C1) remains **OPEN** as a future ADR; **not** required for single-replica ship.
4. Attempting to enable orchestrator with detected multi-writer (optional advisory lock file `meeting_orchestrator.lock` with pid) → boot WARN or fail-closed via env `SHINRAI_MEETINGS_REQUIRE_SINGLE_WRITER=1` (default 1 when orchestrator ON).

## Alternatives considered

| Alternative | Why rejected for P0 |
|-------------|---------------------|
| Full Redis/SQLite lease now | Scope expansion; delays gate |
| Allow multi-worker hope | Certain split-brain |

## Consequences

Constrains HA topology for Meetings. Acceptable for on-prem appliance v1.

## Migration Strategy

Ops docs + optional lock file in M2. Lease ADR later for HA.
