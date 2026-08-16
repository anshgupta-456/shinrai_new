---
title: Meetings Architecture — Review Board Findings (Reject Gate)
tags: [meetings, architecture-review, reject-gate]
status: review
date: 2026-08-02
authority: architecture-review-board
---

# Enterprise Architecture Review Board — Findings

**Subject:** SHINRAI Meetings System Architecture (`docs/architecture/meetings/`)  
**Disposition:** **P0 REJECT gate CLOSED** — BUG-01…BUG-12 resolved by ADR-0010…ADR-0020 + normative amendments. See [P0-RESOLUTIONS.md](P0-RESOLUTIONS.md) and [NORMATIVE-AMENDMENTS-P0.md](NORMATIVE-AMENDMENTS-P0.md). Major/Medium risks (RISK-*/MED-*) remain open and are **not** part of this closure.  
**Scope:** Architectural bugs and design risks only. Not style. Not grammar. Not praise.

**Method:** Assume hostile production conditions (crash, power loss, dual upload, post-approval rerun, schema skew, multi-tenant load). Prefer “break it” over “it might work.”

Where something resists breakage, it is stated under **Robust (explicit)**.

---

# Critical Architectural Bugs

---

### BUG-01 — Post-approval replay can desync truth without invalidating commit

**Problem:** Invalidation Engine must not delete `minutes_committed`, but ASR/transcript rerun is allowed on the same `run_id`. Spec never binds **committed minutes content_hash** to **transcript content_hash**. After rerun, Brain/search/UI can show a new transcript while committed minutes remain the old prose — or FE shows both without a conflict state.

**Scenario:** Operator approves minutes → discovers ASR error → `rerun from asr_transcribe` → new `transcript_ir` → regenerates draft → old `minutes_committed` still present. Search cites new transcript; Approvals page shows old minutes as “published.”

**Impact:** TRUST violation; compliance archive lies; operators cannot know which transcript the hanko sealed.

**Probability:** High once rerun ships.

**Recommendation:** Normative invariant: `minutes_committed` records `sealed_transcript_hash`. Run enters `superseded` or requires **new run_id** for any post-commit mutation of verbatim chain. Rerun after commit = new run, not in-place invalidate.

**Breaking change?** Behavioural yes vs current “rerun same run” story.

**Priority:** P0 — reject gate.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §B/F/I/K](NORMATIVE-AMENDMENTS-P0.md).

---

### BUG-02 — Moat mint seals bytes the orchestrator does not own

**Problem:** Approval path uses Hermes `postTurn` / mint tool with model-supplied `minutes_md`. Orchestrator produces `minutes_draft` artifact, but legacy auto-mint asks the **agent** to call the tool with “exact markdown.” A model can alter bytes; moat then seals **non-artifact** content. Spec straddles both paths (`AUTO_MINT` vs explicit mint) without a **byte-identity check** against `minutes_draft` hash.

**Scenario:** Generate produces draft hash H1; agent mint sends H2 (paraphrase); approve lands H2; MeetingIR still points at H1.

**Impact:** Artifact bus law broken; audit cannot prove sealed == generated.

**Probability:** High on auto-mint path; medium on explicit mint if FE copies wrong buffer.

**Recommendation:** `ApprovalProvider.mint` **must** hash-compare body to registry `minutes_draft.content_hash` server-side; reject mismatch. Prefer mint from BE reading blob, not model args. Agent path deprecated or verify-only.

**Breaking change?** Yes for agent-authored drift (intentional).

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0011](../../adr/0011-meetings-mint-byte-identity.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §K/H](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-03 — Dual persistence (`files` + `meeting_*` + blobs) without single writer / ordering

**Problem:** Strangler dual-writes recording rows, artifact registry, MeetingIR, and blobs. No defined write order, fsync barrier, or crash recovery that reconciles partial trees.

**Scenario:** Power loss after blob write, before `meeting_artifacts` row → orphan blob. Or row without blob → replay `checkpoint_incomplete` forever. Or `files.meta.status=done` while stage table says `failed`.

**Impact:** Split brain; FE polls `files` while orchestrator reads stages → contradictory UX; GC deletes “orphans” that are live.

**Probability:** High under crash; certain under kill -9 mid-stage.

**Recommendation:** Define **write-ahead order**: registry intent → blob → commit registry → update files compat projection (derived, never source of truth when flag ON). Recovery reconciler job. When orchestrator ON, FE must not treat `files.meta.status` as authority.

**Breaking change?** No if flag-gated.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0012](../../adr/0012-meetings-dual-persistence-authority.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §C/J](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-04 — GBrain index is a side effect outside invalidation atomicity

**Problem:** `brain_index` produces `index_receipt` but search corpus lives in another DB. Invalidating `transcript_ir` does not transactionally unindex. Spec lacks fencing token / generation id for search readers.

**Scenario:** Rerun ASR; new index starts; readers query mid-replace; or old document_id left if replace fails; or two runs same `meeting_id` both index under colliding titles.

**Impact:** Wrong citations; cross-run contamination under same meeting_id.

**Probability:** High.

**Recommendation:** `document_id = hash(tenant, product, run_id, transcript_version)`. Invalidate → delete/replace **before** marking stage success. Search results carry `run_id` + `sealed` flag.

**Breaking change?** Likely document_id change.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0013](../../adr/0013-meetings-gbrain-document-fencing.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §D/H/I](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-05 — ArtifactBus is in-memory; checkpoint is not a consistent snapshot

**Problem:** Bus is “in-memory (and checkpointed)” but checkpoint writes stage row + “flush pointers,” not a single snapshot of all keys. Replay “reloads requires” — no algorithm for partial flush (half of produces written).

**Scenario:** Stage produces A and B; crash after A blob + before B; stage marked succeeded incorrectly, or failed with A orphaned; replay loads stale A with missing B.

**Impact:** Corrupt pipeline; non-deterministic recovery.

**Probability:** Medium–High.

**Recommendation:** Stage commit is atomic: write all produce blobs to temp → fsync → registry transaction listing all hashes → only then `succeeded`. Or write-ahead “intent” log. No success without complete produce set.

**Breaking change?** No.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0014](../../adr/0014-meetings-atomic-stage-commit.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §C](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-06 — `speaker_overrides` refine path races with reconstruct/rerun

**Problem:** PATCH speakers writes `speaker_overrides`; consumers include “reconstruct refine,” but overrides are not in stage graph requires/produces for `transcript_reconstruct`. Invalidation from ASR rerun may drop overrides or leave overrides applied to new segment ids.

**Scenario:** Rename S1→Tanaka; rerun ASR; new diarization maps different S1; name sticks to wrong person. Or override applied only in FE while Brain still has old labels.

**Impact:** Attribution lies; legal risk.

**Probability:** High.

**Recommendation:** Overrides keyed by **embedding cluster id** or time ranges, not ephemeral `S1`. Or invalidate overrides on any `diarize_merge` rerun. Stage graph must declare override artifact consumption explicitly.

**Breaking change?** Yes for override keying.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0015](../../adr/0015-meetings-speaker-override-invalidation.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §D/H/I — alt: invalidate on diarize; embedding keys P1](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-07 — State machine allows `degraded → awaiting_approval` without sealing degraded provenance into moat body

**Problem:** ConfidenceEngine continues on diarization unavailable / minutes fallback. Moat body schema is `meeting_id`, `minutes_md`, optional `action_items` — **no `degraded_flags` / `fallback_reason`**. Executor persists body as-is.

**Scenario:** Fallback minutes approved; later audit cannot prove model failed; looks like normal minutes.

**Impact:** Compliance / quality fraud surface.

**Probability:** High (fallback already as-built).

**Recommendation:** Extend mint body (requires **ADR** — frozen union body fields may be additive JSON inside body string). Require `provenance.degraded` in sealed meta. UI blocks approve without ack checkbox.

**Breaking change?** Additive meta if body is free-form JSON strings today — verify moat schema.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0016](../../adr/0016-meetings-degraded-provenance.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §G/K](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-08 — No cancel + RecoveryEngine marks failed → silent discard of in-flight ASR work

**Problem:** No cancellation; recovery on boot marks running failed. ASR sidecar may still be computing under `_engine_lock` with no job id linkage.

**Scenario:** BE restarts; run failed; ASR finishes 20 min later writing nowhere / or next job blocked until ASR done; orphaned CPU.

**Impact:** Resource leak; false capacity; next tenant starves.

**Probability:** High on deploy/restart.

**Recommendation:** Job id through ASR request; sidecar tracks active job; cancel/abort on lease loss; ignore late responses with wrong generation.

**Breaking change?** ASR API additive fields.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0017](../../adr/0017-meetings-asr-job-fencing.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §E/K](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-09 — SQLite single-writer + long ASR holding logical “run” creates availability SPOF without lease

**Problem:** Architecture assumes single BE; OPEN lease. Under two workers (future K8s), both claim same run. Even single process: long transactions + busy_timeout undefined for artifact writes during ASR wait.

**Scenario:** Future two replicas; both execute `minutes_generate`; two drafts; two mints.

**Impact:** Classic split-brain.

**Probability:** Low today, **certain** under “future multiple workers” without C1.

**Recommendation:** Reject multi-worker until lease protocol normative. Document **hard constraint**: Meetings orchestrator cardinality = 1 until ADR.

**Breaking change?** Constrains deployment.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0018](../../adr/0018-meetings-orchestrator-cardinality.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §E/N](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-10 — Idempotent upload vs “one ingest per run” contradiction

**Problem:** Idempotency-Key returns existing recording/run; also “Concurrency: one ingest per run.” Second different file with new key on same `meeting_id` creates **second run** or second recording — unspecified. FE historically uses `recordings[0]`.

**Scenario:** Two uploads same meeting 1s apart; two runs; FE shows wrong audio; minutes from run A, playback from run B.

**Impact:** Operator confusion; wrong seal.

**Probability:** High.

**Recommendation:** Policy: either (a) meeting has at most one **active** run; new upload cancels/supersedes prior; or (b) FE always binds to explicit `run_id`. Ban `recordings[0]` heuristics in normative FE.

**Breaking change?** FE yes.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0019](../../adr/0019-meetings-active-run-policy.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §K/J](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-11 — Layer violation: ApprovalProvider → Hermes → model can write moat without Orchestration

**Problem:** Platform moat is reachable from chat without going through MeetingOrchestrator stages. Hidden coupling: Assistant can mint minutes for arbitrary `meeting_id` without transcript_ir on bus.

**Scenario:** Malicious/confused agent mints minutes for meeting with no audio; approve lands empty-context minutes.

**Impact:** Authorization gap; encapsulation broken.

**Probability:** Medium (tool exists corporate-wide).

**Recommendation:** Executor **must** verify `run_id` + `transcript_ir` hash exists and draft matches registry; reject orphan mints. Or restrict mint tool to orchestrator-issued capability token.

**Breaking change?** Yes for free-form agent mint.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0011](../../adr/0011-meetings-mint-byte-identity.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §K — same ADR as BUG-02](NORMATIVE-AMENDMENTS-P0.md).


---

### BUG-12 — 3-hour hard cap vs “thousands of meetings” storage without tenant isolation of disk

**Problem:** Duration ≤ 3h validated at normalize; upload still accepts 250 MiB × N with no quota. GC only failed runs. Succeeded meetings keep raw+normalized forever.

**Scenario:** Disk full mid-checkpoint; SQLite locked; partial writes; cascade failures across tenants on shared appliance.

**Impact:** Cross-tenant availability failure (isolation bug at resource layer).

**Probability:** High on shared WS; medium on dedicated appliance.

**Recommendation:** Quotas + 507; backpressure; separate volume watermarks per tenant if multi-tenant appliance.

**Breaking change?** No.

**Priority:** P0.

!!! success "RESOLVED 2026-08-02"
    **ACCEPT** — [ADR-0020](../../adr/0020-meetings-tenant-disk-quotas.md). Amendments: [NORMATIVE-AMENDMENTS-P0 §K/N](NORMATIVE-AMENDMENTS-P0.md).


---

# Major Design Risks

---

### RISK-01 — Provider abstraction is leaky (ASR HTTP shape == stage I/O)

**Problem:** `asr_result` is “provider raw.” Stages after ASR depend on whisper/sherpa field names. Swapping provider requires IR bump while claiming “no StageSpec edit.”

**Scenario:** New ASR returns word timestamps only; `diarize_merge` breaks.

**Impact:** False extensibility; model replacement issues.

**Probability:** High at first swap.

**Recommendation:** Antiscorruption layer: provider DTO → normalized `asr_result` schema owned by Meetings, versioned.

**Breaking?** No if done now.

**Priority:** P1.

---

### RISK-02 — Optional stages create pipeline dead ends in requires expressions

**Problem:** `vad_segment` requires `normalized_audio|enhanced_audio` — informal OR. Graph engines typically lack OR; execution_order ambiguous when enhance skipped.

**Scenario:** Enhance off; VAD on; engine looks for enhanced_audio key → MissingArtifactError.

**Impact:** Config-dependent dead ends.

**Probability:** High when optional flags combine.

**Recommendation:** Formalize **artifact aliases** or **input resolution** rules in StageSpec; test matrix for all flag combinations.

**Breaking?** Spec clarification.

**Priority:** P1.

---

### RISK-03 — Retry of non-idempotent mint / index

**Problem:** RetryEngine retries `uses_model` stages; `brain_index` retryable; mint not retryable in table but human double-click mint API is.

**Scenario:** Index timeout after success on GBrain side → retry → duplicate work; mint network timeout → second draft.

**Impact:** Duplicate drafts; approval confusion.

**Probability:** Medium.

**Recommendation:** Idempotency keys on provider calls; mint returns existing draft_id for same content_hash.

**Breaking?** No.

**Priority:** P1.

---

### RISK-04 — MeetingIR envelope updated “after major stages” races with readers

**Problem:** MeetingIR is refined by orchestrator continuously; no reader fencing. Export during run sees torn envelope.

**Scenario:** Compliance export API (future) reads MeetingIR while stage writes.

**Impact:** Corrupt export.

**Probability:** Medium later; design now.

**Recommendation:** Immutable MeetingIR snapshots per checkpoint version; readers take version pin.

**Breaking?** No.

**Priority:** P1.

---

### RISK-05 — Auto-mint + awaiting_approval state machine incomplete

**Problem:** States include `awaiting_approval` → `succeeded` on commit. Reject path? Expire path? Re-mint path? Not in state diagram.

**Scenario:** Operator rejects draft; run stuck `awaiting_approval`; or TTL expires; status lies.

**Impact:** State machine bugs; FE dead ends.

**Probability:** High.

**Recommendation:** Explicit transitions: `rejected`, `draft_expired`, `awaiting_approval → running` (regenerate), terminal `abandoned`.

**Breaking?** Additive states.

**Priority:** P1.

---

### RISK-06 — Caching MP3 playback vs raw replace

**Problem:** Playback cache `{file_id}.mp3`; new upload new file_id OK, but same file_id overwrite undefined; warmPlaybackCache fail-soft.

**Scenario:** Corrupt cache served forever; or cache for deleted raw.

**Impact:** Wrong audio in UI.

**Probability:** Medium.

**Recommendation:** Cache key = `file_id + content_hash`; delete cache on invalidate.

**Breaking?** No.

**Priority:** P1.

---

### RISK-07 — Schema evolution dual-read without writer epoch

**Problem:** “Dual-read migration” for transcript meta→blob; no epoch saying writers only write blob. Old FE/BE can rewrite inline segments after M1.

**Scenario:** Rolling upgrade; old BE writes inline; new BE reads blob pointer missing.

**Impact:** Migration problems; data loss of long transcripts.

**Probability:** High during strangler.

**Recommendation:** Migration epochs: M1 write-both; M2 write-blob-only; M3 read-blob-only; kill switch.

**Breaking?** Coordinated.

**Priority:** P1.

---

### RISK-08 — GPU contention with product chat undocumented as hard scheduler

**Problem:** Minutes use shared genius; “serialise per tenant” insufficient vs Factory/chat.

**Scenario:** Live Assistant turn + minutes generate → OOM or 180s timeout → fallback minutes approved.

**Impact:** Quality collapse under load.

**Probability:** High on single GPU appliance.

**Recommendation:** Global GPU admission; Meetings priority class; fail mint if fallback not allowed under load.

**Breaking?** No.

**Priority:** P1.

---

### RISK-09 — Forward compatibility: streaming IR not reserved in graph

**Problem:** Future streaming listed; stage graph is batch-only. Partial transcript revisions will fork architecture.

**Scenario:** Live meetings force second orchestrator.

**Impact:** Extensibility / maintenance risk.

**Probability:** High if product roadmap includes live.

**Recommendation:** Reserve `revision` on TranscriptIR now; forbid second orchestrator.

**Breaking?** Avoided.

**Priority:** P1.

---

### RISK-10 — Tenant isolation fails at ASR process boundary

**Problem:** ASR sidecar is shared process with one `_engine_lock`. Tenant A’s audio and Tenant B’s audio share memory address space; side-channel / crash blast radius.

**Scenario:** ASR segfault from malformed media kills all tenants’ transcription.

**Impact:** Cross-tenant availability; potential memory disclosure class bugs in native code.

**Probability:** Medium crash; low disclosure (depends on native stack).

**Recommendation:** Treat ASR as **security domain**; harden input; consider per-job process isolation later; never log audio.

**Breaking?** Isolation upgrade later.

**Priority:** P1.

---

### RISK-11 — Authorization: any corporate principal operates any meeting_id

**Problem:** meeting_id is calendar event id; no ACL binding attendees/owner.

**Scenario:** User A uploads under User B’s event_id if known/guessable.

**Impact:** Integrity / confidentiality.

**Probability:** Medium in shared tenant.

**Recommendation:** Bind runs to `created_by`; approve requires role; event_id not secret but write ACL needed.

**Breaking?** Behavioural.

**Priority:** P1 (P0 for GA enterprise).

---

### RISK-12 — Checkpoint corruption / bitrot

**Problem:** Hash at write; no scrub; GC may delete “failed” runs incorrectly classified.

**Scenario:** Bitrot on transcript blob; replay fails; committed minutes remain; cannot regenerate without raw audio (also rotten).

**Impact:** Permanent loss of regenerability.

**Probability:** Low–Medium over 5 years.

**Recommendation:** Scrubber + dual hashes; keep raw_audio for committed meetings indefinitely or archive.

**Breaking?** Retention cost.

**Priority:** P1.

---

# Medium Risks

---

### MED-01 — Infinite retry adjacent: RetryEngine + operator rerun loops

No budget on **human** reruns per day; CPU burn.  
**Rec:** Quotas on reruns; cost hint already in plan — enforce.  
**Priority:** P2 · **Breaking?** No

---

### MED-02 — Parallel scheduler v2 merge barrier underspecified

Diarization “global” vs per-shard merge can deadlock mentally / produce inconsistent speakers.  
**Rec:** Keep parallel **non-normative** until algorithm specified.  
**Priority:** P2 · **Breaking?** No

---

### MED-03 — EventBus in-process loses events on crash

FE poll is source of truth — OK — but progress lies.  
**Rec:** Progress from stage table only.  
**Priority:** P2 · **Breaking?** No

---

### MED-04 — Logging gaps enable silent security incidents

“No transcript in logs” good; no mandatory audit on export/download audio.  
**Rec:** Audit every audio GET and transcript GET.  
**Priority:** P2 · **Breaking?** No

---

### MED-05 — Observability without trace sampling policy

High volume traces fill disk (`trace.jsonl` per run).  
**Rec:** Retention on traces separate from artifacts; sample detail_json.  
**Priority:** P2 · **Breaking?** No

---

### MED-06 — Feature flag `ORCHESTRATOR=0/1` split-brain with FE

FE may assume run APIs while flag off.  
**Rec:** Capability endpoint; FE feature detect.  
**Priority:** P2 · **Breaking?** No

---

### MED-07 — Old MeetingIR + new provider

Provenance fields change; validation may fail-closed on unknown provider ids.  
**Rec:** Provenance open; validation on IR data not provider enum.  
**Priority:** P2 · **Breaking?** No

---

### MED-08 — New provider + old MeetingIR

Missing fields; enhance optional nulls OK; required new fields break.  
**Rec:** Consumer must ignore unknown; producer must default.  
**Priority:** P2 · **Breaking?** No

---

### MED-09 — Operator edits transcript (not in graph)

No API for transcript text edit; if added later without versioning, seals lie.  
**Rec:** Forbid silent edit; edited transcript = new artifact version + remint required.  
**Priority:** P2 · **Breaking?** N/A until feature

---

### MED-10 — Disk full during SQLite WAL

Busy/locked undefined; appliance wedged.  
**Rec:** Doctor preflight; fail closed new uploads.  
**Priority:** P2 · **Breaking?** No

---

### MED-11 — Version rollback of pipeline_version mid-flight

Run started on 1.0.0; binary rolled back; resume undefined.  
**Rec:** Refuse resume if binary < run.pipeline_version; force rerun.  
**Priority:** P2 · **Breaking?** No

---

### MED-12 — Testing blind spot: property tests for invalidation closure

Unit tests listed; no requirement that invalidate(asr) includes minutes_draft **and** index_receipt **and** knowledge_ir.  
**Rec:** Table-driven closure tests.  
**Priority:** P2 · **Breaking?** No

---

### MED-13 — Hidden coupling to Google calendar id stability

meeting_id = event_id; Google recycles/changes ids rarely but sync rewrites possible.  
**Rec:** Internal stable uuid meeting PK; calendar id as alias.  
**Priority:** P2 · **Breaking?** Additive entity

---

### MED-14 — Dependency inversion incomplete

Stages depend on ProviderRegistry; orchestrator depends on concrete StorageManager facade — OK — but HTTP routes still call `transcribeJob` in as-built strangler creating two entrypoints.  
**Rec:** Single entry: API → Orchestrator only when flag on; delete direct job spawn.  
**Priority:** P2 · **Breaking?** Internal

---

# Minor Issues

---

### MIN-01 — Progress percent = stage_i/N ignores stage duration skew  
ASR is 95% of time; UI “72%” lies. · **Rec:** Time-weighted or indeterminate spinner for ASR. · P3

---

### MIN-02 — `adhoc-workspace` singleton collision across users in same tenant  
All ad-hoc share one meeting_id. · **Rec:** `adhoc-{user}-{uuid}`. · P3 · **Breaking?** Yes for id

---

### MIN-03 — Error envelope `details?` underspecified for i18n JA/EN  
ASR returns en/ja; BE inconsistently. · **Rec:** Align bilingual errors. · P3

---

### MIN-04 — Package path `stage_graph.py|.ts` signals indecision in tree layout  
Confuses scaffolding. · **Rec:** ADR then one extension. · P3

---

### MIN-05 — DX: no prescribed debugger for ScopedBus violations  
Hard for new engineers. · **Rec:** Dev-mode bus trace. · P3

---

# What-if matrix (selected)

| What if… | Architecture outcome today | Verdict |
|----------|----------------------------|---------|
| ASR crashes mid-job | Run may stay running until boot recovery; sidecar lock sticky | **BUG-08** |
| GPU / genius crashes | Fallback minutes or 503; can be approved unmarked | **BUG-07** |
| Blob deleted under registry | Replay `checkpoint_incomplete`; committed minutes orphaned from regen | **RISK-12** |
| Meeting reruns before approval | Invalidation path OK **if** atomic index + bus commit fixed | Blocked by **BUG-04/05** |
| Rerun after approval | Desync sealed minutes vs transcript | **BUG-01** reject |
| Minutes regenerated | New draft; old draft TTL; state machine incomplete | **RISK-05** |
| Transcript changes | Must bump version; FE `[0]` heuristic unsafe | **BUG-10** |
| Provider changes | Leaky `asr_result` | **RISK-01** |
| Schema changes mid-strangler | Dual-read without epoch | **RISK-07** |
| Replay interrupted | Partial produces | **BUG-05** |
| Checkpoint corrupted | No scrub | **RISK-12** |
| Power loss | Dual persistence split brain | **BUG-03** |
| Disk full | Cross-tenant outage | **BUG-12** |
| SQLite locked | Undefined | **MED-10** |
| Two uploads simultaneous | Ambiguous active run | **BUG-10** |
| Operator edits speakers | Wrong person after rerun | **BUG-06** |
| Operator edits transcript | Unspecified | **MED-09** |
| >3 hours | Fail normalize; upload already spent disk | **BUG-12** adjacent |
| Thousands of meetings | Disk/GC/retention thin | **BUG-12** |
| Multiple tenants | ASR blast radius | **RISK-10** |
| Version rollback | Resume unsafe | **MED-11** |
| Future streaming / live / K8s workers | Underspecified; SPOF | **BUG-09**, **RISK-09** |

---

# Robust (explicit) — hard to break as specified

1. **Sidecar purity (ASR never writes GBrain)** — Correct dependency direction; survives ASR compromise for brain integrity (availability still shared).  
2. **Moat CAS one-shot approve** — Replay of same draft → 409 is a real fence **for that draft token**; does **not** fence artifact/bus drift (**BUG-02** still applies).  
3. **Edu⟂Corp via ns open** — Sound **if** all new tables include `(tenant_id, product)` PK as drafted; do not introduce global tables.  
4. **Write-only traces for control flow** — Avoids feedback loops / heisenbugs from trace readers; good.  
5. **CPU ASR / GPU minutes split** — Conceptually sound for contention class separation **if** GPU admission exists (**RISK-08**).  
6. **Content-hash as identity** — Right primitive; undermined only when commits don’t seal the hash (**BUG-01/02**).

---

# Board disposition

| Gate | Status |
|------|--------|
| Approve for implementation | **REJECT** |
| Conditional approve | Only after **BUG-01 … BUG-12** closed by normative amendments + ADRs |
| Major risks | Must have owners and dates before flag default ON |
| Medium/Minor | Track in backlog; do not block skeleton spike **except** MED items tied to strangler epochs |

**One-line verdict:** The stage-graph *shape* is borrowable from Factory; the *consistency model* across moat seal, transcript identity, search side effects, and dual storage is not yet an architecture — it is a hazard map. Do not staff 100 engineers on it until BUG-01/02/03/04/05 are settled on paper.
