---
title: M5 Meetings pipeline — verification report
description: >-
  Programme Milestone 5: additive Meetings hardening — TranscriptIR blob,
  dual-read minutes, GBrain source_kind, omnisearch meetings facet,
  minutes committed_at. ASR stays on product :8211 (not Spark).
date: 2026-08-06
status: complete
milestone: M5
---

# M5 Meetings pipeline — verification report

| Field | Value |
|---|---|
| Milestone | **M5 — Meetings pipeline** (programme) |
| Status | Complete — M6 SIL wiring followed (2026-08-06) |
| Constraint | No Spark/OAD/Hermes redesign · ASR keep `:8211` · no moat union widen · no full orchestrator kernel |
| Authority | User programme M5 · Era B status · meetings architecture (additive only) |

> **Scope note:** Normative `meeting_runs` / ADRs 0010–0020 orchestrator kernel is **deferred**. This slice closes the highest-value as-built gaps without a redesign.

## 1. Objective

Keep the working linear pipeline (upload → ASR → transcript → genius minutes → moat writeback) and add:

1. **Blob TranscriptIR** — full segments in `transcript_v1.json` blob; meta holds pointer + preview
2. **Dual-read** — minutes/generate + GET transcript prefer blob; legacy inline meta still works
3. **GBrain honesty** — `source_kind: "meeting_transcript"` (+ chunk `t_start`/`t_end`/`speaker`)
4. **Omnisearch meetings facet** — local-first catalog title/id search; files fallback
5. **Writeback meta** — `committed_at` on landed minutes (no `ApprovalActionKind` change)

## 2. Files changed

| File | Change |
|---|---|
| `BE/src/lib/meetingTranscript.ts` | **New** — build/persist/load/dual-read TranscriptIR |
| `BE/src/lib/blobStore.ts` | `readBlob()` helper |
| `BE/src/routes/meetings.ts` | Blob persist · dual-read · GET `/transcript` · GBrain `source_kind` |
| `BE/src/lib/meetingCatalog.ts` | `searchMeetingsFacet()` |
| `BE/src/routes/omnisearch.ts` | `meetings[]` in `/agent/search` |
| `BE/src/lib/recordExecutors.ts` | Minutes writeback stamps `committed_at` |
| `BE/tests/meeting-transcript.smoke.mjs` | **New** hermetic 6/6 |
| `BE/tests/record-executors.smoke.mjs` | Assert `committed_at` |
| `ops/laptop-meetings-m5-prove.ts` | Prove + ASR-not-Spark doctrine |
| `ops/tests/laptop-meetings-m5.test.mjs` | Shape gate 8/8 |
| `docs/implementation/m5-meetings-pipeline-report-2026-08-06.md` | This report |

## 3. Deferred (explicit)

| Item | Why |
|---|---|
| Full `meeting_runs` / stage orchestrator | Architecture M1+; large surface |
| Speaker PATCH / override invalidation | ADR-0015; needs UI + run fencing |
| Tenant disk quotas | ADR-0020 |
| Dedicated meetings MCP | Out of Era B programme |
| Genius-audio Layer 3 | Still eval-gated env flag |

## 4. Gates

| Gate | Result |
|---|---|
| `meeting-transcript.smoke.mjs` | **6/6** |
| `record-executors.smoke.mjs` | **ALL GREEN** (incl. `committed_at`) |
| `local-first-meetings.smoke.mjs` | **ALL GREEN** |
| `ops/tests/laptop-meetings-m5.test.mjs` | **8/8** |
| `ops/laptop-meetings-m5-prove.ts` | **`LAPTOP_MEETINGS_M5_PROVE_OK`** |
| ASR health `:8211` | DEGRADED this session (optional; doctrine check required) |

## 5. Doctrine checks

| Check | Result |
|---|---|
| `SHINRAI_ASR_URL` stays product ASR (not Spark `:8900`/`:8910`) | **OK** |
| Moat union unchanged (still 10 kinds) | **OK** (writeback meta only) |
| FastLane / Qwen / Factory CAD untouched | **OK** |
| Spark residency / OAD / Hermes | **unchanged** |

## 6. Ops

```bash
# Shape + hermetic prove (no live ASR required)
node ops/tests/laptop-meetings-m5.test.mjs
npx --yes tsx ops/laptop-meetings-m5-prove.ts

# Focused BE smokes
cd projects/shinrai/BE
node --experimental-strip-types tests/meeting-transcript.smoke.mjs
npm run test:record-executors
npm run test:local-first:meetings
```

## 7. Resume / next

M6 SIL cutover wiring: [m6-sil-cutover-wiring-report-2026-08-06.md](m6-sil-cutover-wiring-report-2026-08-06.md).

Later (not started here): warm-live `SIL_ORCHESTRATOR=1` when `:8700` + H200 tunnels are up; Product WS `llm-stack` retirement after sustained green.
