---
title: "ADR-0013: Meetings GBrain document fencing"
tags: [adr, meetings, gbrain]
---

# ADR-0013: Meetings GBrain document fencing

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-04
- **Closes:** BUG-04

## Context

`brain_index` writes an external GBrain DB. Invalidation of `transcript_ir` does not define search side effects.

## Problem

Reviewer correct: stale citations / cross-run collision on `meeting_id`.

## Decision

1. **document_id** (normative):
   `mtg_{sha256(tenant_id|product|run_id|transcript_content_hash)[0:32]}`
2. Before `brain_index` success: `replace_document` / delete+index that `document_id` only (GBrain existing transactional replace).
3. On invalidation of `transcript_ir` (or verbatim rerun on unsealed run): enqueue **compensation** `brain_unindex` for previous `document_id` from prior `index_receipt`; must complete before new index success (or same replace if hash-based id already unique per version — then old id naturally orphaned → explicit delete of previous receipt’s document_id required).
4. `index_receipt` stores `{ document_id, transcript_content_hash, chunk_count, indexed_at }`.
5. Search hit metadata **should** include `run_id` and `transcript_content_hash` when indexing (chunk meta / document title suffix). UI may filter to latest non-superseded run.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| document_id = transcript file_id only | Collides across versions |
| Soft-leave old docs | TRUST violation |

## Consequences

Reindex always addresses unique doc per transcript version. Slightly more GBrain deletes.

## Migration Strategy

New indexes use new ids. Old docs remain until manual GC or next full reindex of meeting.
