---
title: Phase 3 — implementation progress (S3-M1 … S3-M12)
description: What has been built, what it cost, what was found wrong along the way, and what is left. Six of twelve milestones complete and fully gated; the remaining six listed with their current state and blockers.
date: 2026-07-31
last_updated: 2026-07-31
---

# Phase 3 — implementation progress

| Field | Value |
|---|---|
| Design of record | [`spark-runtime-phase3-design.md`](spark-runtime-phase3-design.md) |
| Complete | **6 of 12** — S3-M1 · S3-M2 · S3-M3 · S3-M4 · S3-M5 · S3-M6 |
| Not started | **5** — S3-M7 · S3-M8 · S3-M9 · S3-M10 · S3-M12 |
| Rescoped | **1** — S3-M11, largely delivered in Phase 2. See [§4](#4-corrections-to-the-design) |
| Tree state | **Green and clean to hand off.** Nothing committed |
| Gates | **852 passed** · `mypy` clean (106 files) · `ruff` 0 · format clean · **10/10** import-linter |

!!! success "The tree is at a milestone boundary, not mid-milestone"
    Every milestone below is finished and gated. Work stopped before opening S3-M7, which needs
    a decision (OAD-6) and real weights on the box that no amount of local work supplies.

---

## 1. Gate evidence

Raw, from the working tree, not a claim about it.

```text
$ uv run --frozen pytest tests/unit tests/architecture tests/contract tests/integration -q
852 passed, 1 deselected in 53.66s

$ uv run --frozen mypy src engine
Success: no issues found in 106 source files

$ uv run --frozen ruff check src engine tests
All checks passed!

$ uv run --frozen ruff format --check src engine tests
187 files already formatted

$ uv run --frozen lint-imports
Contracts: 10 kept, 0 broken.
```

**Hardware gates not run.** No S3 milestone completed so far has a hardware clause; Phase 2's
seven remain the last hardware evidence and are unaffected by these changes.

Test count moved 820 → 852 across six milestones: **+32 net**, four new test modules.

---

## 2. What was completed

### S3-M1 — Residency policy ✅

**Objective (design §7):** give the residency state machine the policy that drives it.

Arrived **partially built and failing every gate**. What it looked like versus what it was:

| Claimed | Actual |
|---|---|
| `ResidencyPolicy` wired into `ModelManager` | True — and the eviction loop **hung the entire suite** |
| 6 new tests passing | True in isolation; the suite could not run to completion |
| — | `mypy` 5 errors, `ruff` 11 errors, 5 files unformatted |

#### The hang, because the mechanism matters

`tests/unit/test_models_manager.py::test_draining_past_its_deadline_reports_what_it_abandoned`
ran for **>180 s** where it had taken milliseconds. It did not fail — it hung, which is worse,
because a hang cannot be attributed later.

The eviction loop parks a waiter on the clock for as long as the manager lives. That test
synchronises using `clock.sleepers` as a barrier:

```python
while harness.clock.sleepers == 0:
    await asyncio.sleep(0)
harness.clock.advance(Millis(5_000))
```

With a background waiter already registered the barrier passes **before `drain` has slept**, the
advance fires into the void, and `drain` then sleeps on a clock nothing will move again.

**Fix.** `ManagerPolicy.eviction_enabled` defaults **off** — the direct-construction path, which
only tests use, now reproduces Phase 2 behaviour byte-for-byte. `ModelSettings.eviction_enabled`
defaults **on**, and `bootstrap.container` carries it. The two defaults disagree deliberately and
`test_config_loader.py` asserts it, so this is a stated arrangement rather than the "one budget,
two machines" drift the architecture revision complained about in `base.toml`.

#### Three further defects fixed

| # | Defect | Consequence had it shipped |
|---|---|---|
| 1 | `Deadline(self._clock, Millis(5_000))` — wrong signature, two `mypy` errors | The eviction loop's drain call could not execute; every eviction would have raised into the loop's own exception handler and logged forever |
| 2 | `self._registry.entry(...)` called twice without narrowing, then `.manifest` read on `RegistryEntry \| None` | `AttributeError` on any resident whose registry entry had gone |
| 3 | The eviction loop queued behind the manager lock | A swap waiting four seconds on a housekeeping timer — a real latency regression from a background task. It now skips the tick instead |

#### The classification defect — the one that mattered most

`can_admit` decided "is this an LLM" with `manifest.supports(Modality.TEXT)`.

The genius declares `[text, vision]`, so it classified correctly and every test passed. **An
embedding model consumes text and would declare it too** — so with the genius resident, S3-M7
would have failed with `max_llm_residents_exceeded` on a model that holds no KV at all. The
failure would have appeared three milestones later, in a milestone that had nothing to do with
the cause.

Now `Feature.CHAT`, read from the routing surface and never from identity, with non-LLM
residents on a separate bound (`max_non_llm_residents`, default 4) — which is what the design
requires and what makes an embedding model able to be resident *beside* the genius, the entire
point of hosting it. The limit is documented rather than hidden: it is exact for every kind
Phase 3 builds and is **not** obviously right for a future transcription or OCR model, and there
is no approved manifest field for a residency class.

#### `warmup_prompts` closed

Parsed and unread since Phase 1 — one of the *"declared control with no consumer"* defects
Arch Rev §15 names. Warm-up now runs **before** the `READY` transition, so traffic cannot arrive
during the warm-up that exists to precede it, and is **fail-soft**: a model that loaded,
reconciled and passed every gate is serviceable, and a warm-up that errors is a lost
optimisation rather than grounds to refuse it.

#### Also corrected in this document

My review of the arriving state reported the per-process floor as missing. **It was not.**
`manager.py` reserves `weight_bytes + PROCESS_FLOOR_BYTES` (`626_052_064`), so N residents charge
N floors — the acceptance criterion was already met. I had grepped for the wrong names.

**Tests added:** 11 in `test_residency_policy.py` (5 new for classification), 6 in
`test_models_manager.py`, 1 in `test_config_loader.py`.

---

### S3-M2 — Manifest completion ✅

Arrived with the four Arch Rev §8.1 fields already implemented — `metadata.family`,
`runtime.tokenizer`, `resources.kv_element_bytes`, `policy.max_batch_width` — plus the
`max_batch_width ≤ max_concurrent_sequences` rule.

!!! success "OAD-3 was respected, and this is the part worth recording"
    `kv_element_bytes` is declared and the **§8.3 cross-check is not implemented**, with a
    comment naming OAD-3 and the 8,320-versus-13,440 residual. Implementing that rule as the
    Architecture Revision specifies would have **refused the shipped, hardware-verified
    manifest** — the one action in Phase 3 that causes a regression by following the document.
    The gate held.

**What was missing:** the guard that was §8.1 C3's *condition* for approving `metadata.family` —
*"an architecture test must assert no module branches on it."* Without it the field is strictly
worse than no field: a legible, documented, already-populated way to reintroduce exactly the
model-specific branching the existing architecture test prevents. `family == "gemma"` passes
that test, because it names no family **in source** — the family is in the manifest.

Implemented with `ast` rather than a regex, after the regex version flagged its own docstring
for containing the words it forbids. An attribute access is a syntactic fact, so it is read as
one.

**Mutation-proved twice.** With a literal family name, both guards fire. With
`family.startswith("g")` — a branch naming no family — **the old guard passes and the new one
fails**, which is precisely the gap it closes.

---

### S3-M5 — mTLS identity ✅

**The production profile had not booted since Phase 1.** `identity_mode=mutual_tls` constructed a
provider that raised and the process exited 78 — documented in `docker-compose.yml` as *"the
design working, not a defect"*, which it was, for two phases.

`MutualTlsIdentityProvider` maps a **TLS-verified** client certificate to a tenant. It does not
verify the certificate: the TLS layer does that against `security.client_ca_file` before a byte
of HTTP is parsed, and re-validating here would be a second implementation of one security
decision — two implementations diverge, and the wrong one is the one nobody reads.

**The certificate is read from the transport and never from a header.** Trusting
`X-Client-Cert` from a fronting proxy is how this class would become a way to authenticate as
anyone: a header is caller-supplied unless something upstream strips it, and that assumption
holds only until a routing change. There is a test asserting the header is ignored.

Fail-closed in every branch — no transport, no certificate, no subject, a blank common name are
each a 401. The CA file is read at boot, so an unreadable one is a startup error rather than a
discovery made after traffic has already been accepted.

**Tests added:** 7, including the spoofing case and the blank-CN case (without it,
`TenantId("   ")` becomes a real tenant).

---

### S3-M3 — Prefill cost fidelity ✅

**Arrived half-done without anyone noticing.** B10 asks for a *"per-user prefill token bucket.
**Not** DRF"* — and `TokenBucketFairness` already exists and is already per-tenant. The missing
half was never the bucket; it was what the bucket charges.

`Cost` was prompt-token count. Arch Rev **C2**:

> *"Prefill is quadratic; a token-linear bucket **undercharges long contexts, which is the exact
> case the bucket exists to control**."*

`prefill_cost` is now `n + n²/scale`. Short prompts stay priced close to their token count, so
this does not silently re-tune throttling for ordinary traffic; a 200k prompt now costs more
than a hundred 2k prompts, which is the property the milestone exists for and which the tests
assert directly.

This matters more here than elsewhere: with no paged KV there is **no page-level preemption**,
so admission is the only place fairness can be enforced at all. That is what turns C2 from an
accounting nicety into the mechanism.

⚠ **The scale constant is a shape, not a measurement.** The honest prefill model is per-model
and belongs in the manifest beside the KV coefficients, weighed the way M5b weighed those. The
docstring says so rather than letting a plausible number pass as authoritative.

**Tests added:** 6, including monotonicity and super-linearity as properties.

---

### S3-M4 — Bandwidth ledger and per-model concurrency ✅

Two of the five *"declared control with no consumer"* defects Arch Rev §15 named. Phase 2 closed
three; these were the two left, and a real engine now loads.

**C5/O3 — the ledger.** `RunnerStats.bandwidth_bytes_per_step` was added in Phase 2 on the
revision's explicit advice — *"the ledger itself can defer to P3, but the field should be added
now"* — and has been present, documented and conformance-asserted, **read by nothing**.
`BandwidthLedger` is the reader. It records the **latest** sample rather than an average,
because a mean smooths exactly the signal it exists to catch: the step where batch width crossed
the knee. It distinguishes *"no data"* from *"no traffic"*, because a scheduler conflating them
would treat an unmeasured model as free.

**C4 — the cap.** `DispatchBudget` was global. It now carries `max_batch_width` from the
manifest and **refuses rather than clamps** — clamping would silently serve a narrower batch than
asked for and leave nothing to observe. GPU OS §1.4 is why it is a *latency* control:
~2.2 GB/step at batch 1 against ~15 GB/step once the expert union closes near batch 32, so a
scheduler maximising admitted work walks through the knee and reports success while every stream
gets slower.

**Tests added:** 6.

---

### S3-M6 — Cost models beyond KV ✅

**The design was wrong about the shape of this, and the code is better for it.**
`spark-runtime-phase3-design.md` §S3-M6 called for a new `CostModel` protocol above
`KVCostModel`. On reading it, `KVCostModel` *is* already that protocol — *"pure arithmetic over a
manifest"*, two methods, no GPU. A second protocol differing from the first by nothing would
have been churn against a frozen interface.

What was missing was a way for a manifest to say **which** arithmetic applies. So: `CostModelKind`
(closed set), a registry, and `resources.cost_model`.

`BatchWorkingSetCostModel` differs from the two-term model in exactly one place — where the
constant lands — and that is the whole difference. A per-sequence constant multiplied by a batch
of 512 passages reserves a fixed working set 512 times; against the measured 120 MiB constant
that is ~60 GB reserved for a model that will use a fraction, and admission would refuse traffic
the device could serve.

At batch size one the two models agree exactly, which is pinned: selecting the wrong one cannot
change the price of the smallest request, so a misconfiguration surfaces as a capacity
difference under load rather than as a confusing arithmetic error.

**The KV path is untouched** — `kv_cost.py` was not modified, and a regression test asserts the
two-term model still charges its constant per sequence.

⚠ `resources.cost_model` is **not** among Arch Rev §8.1's four approved fields — OAD-7. The
argument for it: the alternative is inferring the model from `runner_kind` or the declared
modalities, and an inference is a branch on a manifest value, which §8.2 forbids outright. A
field resolved by registry lookup is the mechanism `runner_kind` already uses. **The decision has
not been made.**

**Tests added:** 10.

---

## 3. What is left

| Milestone | State | Blocked by | Notes |
|---|---|---|---|
| **S3-M3** Prefill cost + fairness | ✅ **Complete** | — | C2 closed; the bucket already existed |
| **S3-M4** Bandwidth ledger + concurrency | ✅ **Complete** | — | C5/O3 and C4 both have consumers now |
| **S3-M6** Cost models beyond KV | ✅ **Complete** | — | Registry, not a new protocol. OAD-7 open |
| **S3-M7** First non-LLM kind | Not started | S3-M6 ✅ · **OAD-6** · real weights | **The critical path now.** Design recommends embedding |
| **S3-M8** Second non-LLM kind | Not started | S3-M7 · real weights | Must not be merged into S3-M7 |
| **S3-M9** Hot-swap under live traffic | Not started | S3-M1 ✅ S3-M7 · **hardware** | Predominantly a proof |
| **S3-M10** OCI `PluginSource` | Not started | S3-M2 ✅ | Independent. Phase 1 §Q3 predicted "a class and one line" — record whether that held |
| **S3-M11** Zero-Persistence Auditor | **Rescoped** | — | See §4 |
| **S3-M12** Metrics + exit gate | Not started | all · **hardware** | Arch Rev O2 |

### 3.1 What cannot be finished on this machine

| Milestone | Needs |
|---|---|
| S3-M7, S3-M8 | Real embedding and reranker weights staged on the H200 |
| S3-M9 | GPU — 100 requests in flight across a swap |
| S3-M12 | GPU — third-kind reconciliation within 5 % |

Everything else is buildable without a device.

### 3.2 Recommended order from here

```text
S3-M7   ← start here (needs OAD-6 ruled, and real weights staged)
S3-M8       a separate piece of work from S3-M7, never merged into it
S3-M10  ← independent of everything above; can run in parallel
S3-M11  ← rescoped to the sidecar and CI wiring only (§4.1)
S3-M9 · S3-M12   ← hardware, last
```

---

## 4. Corrections to the design

Found while implementing. **The design document has not been edited**; these are proposed
against it.

### 4.1 S3-M11 is largely already built

`ZeroPersistenceAuditor` **exists** in `spark/hostguard/auditor.py` and has since Phase 1/2. It
asserts at start, re-checks on readiness, and is wired in `bootstrap/container.py`.

Traceability rows **T-29, T-30 and T-31** say *"Compose asserted, runtime not."* That is wrong —
the runtime auditor is there. What does not exist is the **sidecar form with host visibility**
from Stateless §6.6 and the **CI wiring** from GPU OS §20 P11.

### 4.2 S3-M11's exit gate cites a metric this codebase deliberately refused

I took `disk_writes_outside_tmpfs_total == 0` from GPU OS §20 P11 and wrote it into the design as
S3-M11's completion gate. `hostguard/auditor.py` rejects that metric by name, with a reason:

> *"Deliberately named for what is measurable. A `disk_writes_outside_tmpfs_total` counter would
> need kernel tracing to be true, and a metric that cannot be honest is worse than one that is
> narrow."*

It ships `privacy_writable_persistent_mounts` instead. **I copied a gate from a higher-authority
document without checking whether a lower one had already rejected it with a stated reason** —
the same class of error the authority order exists to prevent, running in the other direction.

**Proposed:** rescope S3-M11 to the sidecar and CI wiring only; restate its gate against the
metric that actually ships; add a row to Appendix E recording the GPU OS P11 metric-name
conflict.

### 4.3 A new open decision

**OAD-9 — the residency class is inferred, not declared.** `is_llm_resident` reads
`Feature.CHAT`. That is exact for every kind Phase 3 builds and questionable for a future
transcription or OCR model, which generates but holds no conversational KV. Arch Rev §8.1
approves no residency-class field, so inferring it is the only option that does not invent
schema. Recorded rather than hidden in a helper.

---

## 5. Files changed

Nothing committed.

```text
NEW   src/spark/memory/cost.py
NEW   src/spark/models/residency_policy.py
NEW   src/spark/scheduler/bandwidth.py
NEW   tests/unit/test_memory_cost.py
NEW   tests/unit/test_residency_policy.py
NEW   tests/unit/test_scheduler_bandwidth.py
NEW   tests/unit/test_scheduler_prefill_cost.py

M     src/spark/bootstrap/container.py
M     src/spark/config/settings.py
M     src/spark/gateway/middleware/identity.py
M     src/spark/interfaces/model_manager.py
M     src/spark/models/manager.py
M     src/spark/models/manifest.py
M     src/spark/interfaces/scheduler.py
M     src/spark/models/residency.py
M     src/spark/scheduler/request.py
M     tests/architecture/test_no_model_specific_logic.py
M     tests/fixtures/runners.py
M     tests/unit/test_config_loader.py
M     tests/unit/test_gateway_middleware_identity.py
M     tests/unit/test_models_manager.py
M     tests/unit/test_models_residency.py
```

Two test fixtures were extended rather than worked around: `Harness` now exposes the `signer`
whose key the registry trusts, and `ScriptedRunner` records the requests it executed.

!!! warning "One arriving test asserted a refusal it could not reach"
    `test_max_llm_residents_is_enforced` staged its second manifest with a freshly generated
    `Signer`, so the registry rejected it as `bad_signature` and the enable failed with
    `unknown_digest` — never reaching the cap it claimed to test. It signs with the harness key
    now, which is why `Harness.signer` exists.

---

## 6. Invariants held

| Frozen | Evidence |
|---|---|
| Runtime ABI | No `ABI_VERSION` change; 19/19 conformance |
| Process split | 10/10 import-linter |
| Manifest architecture | Additive only; §8.3 cross-check **not** implemented (OAD-3). `cost_model` added under OAD-7 |
| Model Manager | Policy consulted, not reimplemented; `enable`/`swap`/`drain` untouched |
| Budget authority | Untouched |
| Admission | Extended (cost fidelity, batch-width cap); the two-term reservation path untouched |
| KV accounting | Untouched — `kv_cost.py` not modified |
| Measured KV coefficients | `g = 13440`, `C_seq = 125829120`, floor `626052064` unchanged |
| Manifest-driven architecture | Strengthened — `metadata.family` now guarded |

---

## Related

- [Phase 3 design](spark-runtime-phase3-design.md) · [agent brief](spark-phase3-agent-brief.md)
- [Sequence conflict report](spark-phase3-sequence-conflict-2026-07-31.md) · [Documentation change proposal](spark-documentation-change-proposal-2026-07-31.md)
- [Phase 2 completion design](spark-runtime-phase2-completion.md) — the frozen baseline
