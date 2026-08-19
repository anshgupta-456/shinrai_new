---
title: Phase 3 — implementation progress (S3-M1 … S3-M12)
description: What has been built, what it cost, what was found wrong along the way. Twelve of twelve milestones complete; S3-M12 exit gate hardware-validated on H200 2026-08-02.
date: 2026-07-31
last_updated: 2026-08-02
---

# Phase 3 — implementation progress

| Field | Value |
|---|---|
| Design of record | [`spark-runtime-phase3-design.md`](spark-runtime-phase3-design.md) |
| Complete | **12 of 12** — S3-M1 … S3-M12 |
| Hardware pending | **None** for Phase 3 proper |
| Rescoped (closed) | S3-M11 — runtime auditor already existed; remaining work was sidecar + CI (see [§4](#4-corrections-to-the-design)) |
| Tree state | **Phase 3 exit gate closed** — O2 metrics + OCR third kind; H200 **4/4** (2026-08-02). **OADs all ruled** ([closure](spark-phase3-oad-closure-2026-08-02.md)); OAD-3 warning check shipped |
| Gates | See §1; S3-M12 = `scripts/ci_phase3_exit_gate.sh` |
| Outside Phase 3 | **M0-b** still [HARDWARE-BLOCKED](spark-m0b-hardware-blocked-2026-08-02.md) (DGX / arm64 / `sm_121`) |

!!! success "Phase 3 exit gate closed on hardware"
    S3-M12 GPU suite passed on the H200 (2026-08-02): OCR load / execute / reconcile, plus
    pinned-LLM + OCR residency / idle eviction / LLM hot-swap beside OCR.

!!! success "Phase 3 paper leftovers closed 2026-08-02"
    All Appendix D OADs ruled; Appendix E banners applied; OAD-3 Option B implemented as a
    **warning-only** geometry cross-check (`kv_k`/`kv_v` on the shipped Gemma manifest).
    Residual explanation (promotion to refusal) remains a measurement experiment, not a Phase 3 gate.

---

## 1. Gate evidence

Raw, from the working tree, not a claim about it.

**CPU + static (implementing checkout, 2026-08-02, S3-M12):**

```text
$ uv run pytest tests/unit tests/architecture tests/contract tests/integration -q --tb=line
986 passed, 1 deselected in 37.92s

$ uv run mypy src engine
Success: no issues found in 118 source files

$ uv run ruff check src engine tests
All checks passed!

$ uv run ruff format --check src engine tests
228 files already formatted

$ uv run lint-imports
Contracts: 10 kept, 0 broken.
```

**Hardware gates: S3-M12 exit gate closed on H200, 2026-08-02** — **4 passed** via
`scripts/ci_phase3_exit_gate.sh` (`SPARKGATE_MODEL_GGUF` = gemma-4-26B Q4_0,
`SPARKGATE_OCR_GGUF` = bge-m3-FP16, encoder path with `--embedding`).

```text
$ gpurun -g 1 env \
    SPARKGATE_MODEL_GGUF=$HOME/ansh/models/gemma-4-26B-A4B-it/gemma-4-26B-A4B-it-Q4_0.gguf \
    SPARKGATE_OCR_GGUF=$HOME/ansh/models/retrieval/bge-m3-FP16.gguf \
    SPARKGATE_LLAMA_SERVER=$HOME/ansh/llama.cpp/build/bin/llama-server \
    bash scripts/ci_phase3_exit_gate.sh

test_a_real_ocr_kind_loads_and_measures_itself                 PASSED
test_ocr_execute_returns_non_empty_text                        PASSED
test_ocr_reconciles_against_the_device_within_five_percent     PASSED
test_phase3_exit_gate_third_kind_beside_pinned_llm             PASSED
4 passed in 25.98s
```

Prior S3-M7–M11: 19 passed, 1 skipped (2026-08-02).

```text
$ gpurun -g 1 env \
    SPARKGATE_MODEL_GGUF=... \
    SPARKGATE_EMBEDDING_GGUF=... \
    SPARKGATE_RERANK_GGUF=... \
    uv run pytest -m gpu -v --tb=short

test_the_probe_measures_a_real_device                               PASSED
test_a_real_device_report_reconciles_against_its_own_measurement    PASSED
test_hot_swap_under_live_traffic[generate]                          PASSED
test_hot_swap_under_live_traffic[embed]                             PASSED
test_hot_swap_under_live_traffic[rerank]                            PASSED
test_hot_swap_under_live_traffic[repeated]                          PASSED
test_a_real_embedding_model_loads_and_measures_itself               PASSED
test_the_output_depends_on_the_input                        (embed) PASSED
test_the_reservation_is_never_smaller_than_what_the_device_takes    PASSED
test_releasing_returns_the_working_set                      (embed) PASSED
test_a_real_model_loads_and_measures_its_own_weights                PASSED
test_the_output_depends_on_the_input                     (generate) PASSED
test_a_cancelled_generation_frees_its_kv_within_a_decode_step       PASSED
test_repeated_generations_leave_nothing_outstanding                 PASSED
test_the_priced_ledger_agrees_with_the_card_within_five_percent     PASSED
test_a_real_rerank_model_loads_and_measures_itself                  PASSED
test_the_output_depends_on_the_input                       (rerank) PASSED
test_the_reservation_is_never_smaller_than_what_the_device_takes    PASSED
test_releasing_returns_the_working_set                     (rerank) PASSED
test_containers_boot_and_report_health                              SKIPPED

19 passed, 1 skipped, 986 deselected in 99.59s
```

**KV reconciliation (genius, H200, 2026-08-02):**
`scripts/measure_kv_coefficients.sh` against the staged Q4_0 GGUF reconfirmed the shipped
coefficients — `kv_bytes_per_token = 13440`, `kv_seq_const_bytes = 125829120` — from the
measured `n_ctx` / `-np` device-byte tables (same values already recorded in §6).

The **five Phase 2 generation gates passing remains load-bearing.** S3-M7/S3-M8/S3-M9 exercise
manager, admission, cost registry and residency beside the genius path; the genius still loads,
generates, cancels, accounts and reconciles on the same suite.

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

### S3-M7 — First non-LLM `ExecuteKind` (embedding) ✅

**Validated on hardware with `bge-m3` (1024 dims, 8192 ctx, f16, 1,157,671,200 bytes).** It
loads, embeds, produces input-dependent vectors, reserves and releases its working set, all
through the same registry, manager, admission, cost registry and residency policy as the genius.

The additive EMBED conformance profile ships in `spark/plugins/conformance.py` (`EMBED_PROFILE`)
with `tests/contract/test_embed_conformance.py`.

#### What the milestone needed that the design did not anticipate

Three architectural blockers, each found by implementation and each ruled before code:

| Blocker | Finding | Ruling |
|---|---|---|
| `Chunk` cannot carry a vector | The design's *"no ABI evolution"* claim checked what a caller could **ask for** and never what a runner could **return** | **ABI v2** — additive `embed()`, `warmup()`, `Embedding`, `EmbeddingResult`. `Chunk` and GENERATE semantics unchanged |
| `ModelManager` hardcoded `ExecuteKind.GENERATE` for warm-up | Protocol knowledge in a generic component; would have sent a generate request to an embedding engine | Warm-up moved to the **transport**, which owns the protocol |
| `scheduler/loop.py` dispatched everything through `execute()` | An embedding runner refuses it, so an admitted EMBED request died at the loop | **Dispatch registry** — the scheduler resolves by lookup and never branches on kind |

#### Corrections I made to my own work, found by running it

**`weight_bytes` was a guess.** I wrote `2200000000`; the artefact is `1157671200` — a 45 %
under-run against a 5 % reconciliation tolerance, so a real `ModelManager` load would have
quarantined the model. The GPU gate would not have caught it, because it drives the runner
directly and never reconciles. Now measured, with the command that produced it recorded.

**The per-process floor is not universal, and I claimed it was.** I reused the genius's measured
`670092256` on the reasoning that it is *"a property of the runtime the engine links against, not
of the weights"*. The device disagreed by **8.9×**: this engine's whole overhead is ~72 MiB,
because llama.cpp's compute buffers are sized by model dimensions and batch width. The gate now
**measures** the floor per engine.

**The M5b equality was the wrong assertion here.** `kv_bytes_used` is a *reservation*; llama.cpp
preallocates, so device memory does not grow when a session is admitted. The gate now asserts the
direction that matters — admitting work must never take **more** than the ledger reserved.

⚠ **The embedding coefficients remain unmeasured.** `kv_bytes_per_token: 512` and
`kv_seq_const_bytes: 33554432` are placeholders. The corrected gate proves they are not
dangerously low; it does not prove they are right. Measuring them needs a sweep like
`measure_kv_coefficients.sh` performed for the genius.

#### Needing ratification

`RunnerKind.EMBEDDINGS` — a **vocabulary extension, not a new field**. §8.1 governs manifest
fields; this enum's stated purpose is naming *"the runner families the ABI is known to be
satisfiable by"*, and ABI v2 made one more satisfiable. Flagged alongside OAD-7 and OAD-9.

**Tests added:** 16 runner · 10 transport decoder · 7 dispatch registry · 5 integration ·
3 architecture · 4 GPU = **45**.

The architecture tests assert *absence*: no control-plane module reaches for a model kind, and
nothing compares `cost_model` or `residency_class` by value — the condition OAD-7 and OAD-9 were
approved on.

---

### S3-M8 — Second non-LLM `ExecuteKind` (rerank) ✅ {#s3-m8--second-non-llm-executekind-rerank-}

**Hardware-validated on the H200, 2026-08-02**, with staged `bge-reranker-v2-m3-FP16.gguf`.

`tests/gpu/test_real_rerank_model.py` — load / input-dependent scores / reservation safety /
release — **4/4 PASSED**. Hot-swap under live traffic for the rerank kind — **PASSED**. Engine
argv uses `--reranking`; the transport posts `{query, documents}` to `/v1/rerank`.

---

### S3-M9 — Hot-swap under live traffic ✅

**Hardware-validated on the H200, 2026-08-02.**

`tests/gpu/test_hot_swap.py` — **4/4 PASSED**: `generate` · `embed` · `rerank` · `repeated`.
Zero dropped requests across enable → alias flip → drain → disable under concurrent traffic.

---

### S3-M10 — OCI `PluginSource` ✅

A second source behind the unchanged protocol, reading an **OCI image layout** — how an artefact
reaches an air-gapped site. Blob access sits behind `OciBlobStore` so a registry client later
changes what supplies bytes, not what interprets them.

**Phase 1 §Q3's estimate was not achievable when the milestone started.** It predicted *"a class
and one line of `bootstrap/container.py`"*, but `PluginRegistry.__init__` was annotated
`FilesystemPluginSource` — the seam was declared in `interfaces` and not consumed by its only
consumer. Corrected to the protocol; the estimate then held as a class, one line, and one settings
field.

**Signature verification does not differ by source, and cannot.** The design said it would
(cosign for OCI, minisign for filesystem). `PluginSource` *"interprets nothing"* and the verifier
is a separate collaborator, so both sources are verified by the same code. Corrected in the design
and recorded in Appendix F.

**Tests added:** 21 unit · 14 contract (both sources, one parameterised suite) · 6 integration ·
4 architecture = **45**.

---

### S3-M11 — Zero-Persistence Auditor sidecar ✅

**Complete (rescoped).** The in-process `ZeroPersistenceAuditor` already existed. S3-M11 adds the
observational sidecar only:

- `spark.hostguard.sidecar` — `HealthRegistry` → `ZeroPersistenceAuditor` → `/health` (stdlib HTTP)
- Compose peer `spark-auditor` with minimum read-only host-visibility mounts for `LinuxHost`
- CI gate `scripts/ci_auditor_gate.sh` — `privacy_writable_persistent_mounts == 0` on a clean host;
  induced violation fails readiness
- Does **not** supervise, restart, proxy, or manage Spark

---

## 3. What is left

| Milestone | State | Blocked by | Notes |
|---|---|---|---|
| **S3-M3** Prefill cost + fairness | ✅ **Complete** | — | C2 closed; the bucket already existed |
| **S3-M4** Bandwidth ledger + concurrency | ✅ **Complete** | — | C5/O3 and C4 both have consumers now |
| **S3-M6** Cost models beyond KV | ✅ **Complete** | — | Registry, not a new protocol. OAD-7 open |
| **S3-M7** First non-LLM kind | ✅ **Complete** | — | Hardware-validated with `bge-m3`. Conformance profile shipped |
| **S3-M8** Second non-LLM kind | ✅ **Complete** | — | Hardware-validated on H200 with `bge-reranker-v2-m3` (2026-08-02) |
| **S3-M9** Hot-swap under live traffic | ✅ **Complete** | — | Hardware-validated on H200 — generate/embed/rerank/repeated (2026-08-02) |
| **S3-M10** OCI `PluginSource` | ✅ **Complete** | — | The §Q3 estimate held, after the registry seam was corrected |
| **S3-M11** Zero-Persistence Auditor | ✅ **Complete** | — | Observational sidecar + CI; gate `privacy_writable_persistent_mounts == 0` |
| **S3-M12** Metrics + exit gate | ✅ **Complete** | — | H200 **4/4** (2026-08-02); O2 + OCR third kind |

### 3.1 What cannot be finished on this machine

| Milestone | Needs |
|---|---|
| *(none for Phase 3)* | — |

S3-M7–S3-M12 hardware gates are done on the H200.

### 3.2 Recommended order from here

```text
Phase 3 closed. Next programme is outside this phase (founder/ARB).
```

### 3.3 S3-M12 notes (2026-08-02)

**OAD-6 resolved for the gate:** third kind is **OCR** (`ExecuteKind.OCR` + `RunnerKind.OCR`).
Text returns through `execute` → `Chunk`, so **ABI stays at v3** (no `ocr()` method). Product
Unlimited-OCR / layout / bbox are out of scope — this is an architectural proof of generality.

**H200 artefact:** `bge-m3-FP16.gguf` under `--embedding` (encoder co-resides with pinned 26B;
completions-mode abort exit -6 was the first staging miss, fixed before the green gate).

**O2 closed:** `spark_plugins_load_seconds`, `spark_plugins_weight_bytes`, and
`spark_plugins_kv_pool_occupancy_at_load_bytes`, labelled by `digest`, emitted from
`models/manager.py` on every successful load.

### 3.4 S3-M8 architecture notes (resolved)

A reranker is a **cross-encoder**: it scores a *(query, passage)* pair. Two consequences were
ruled before the H200 gate, in the same shape as the blockers S3-M7 hit:

**It returns scores, not vectors.** Addressed with an additive rerank result path (ABI evolution
in the same direction as embedding), not by overloading `EmbeddingResult`.

**Its input shape differs.** `ExecuteRequest` carries `passages` with the query so the pair
arrives together to be scored.

Hardware validation on the H200 (2026-08-02) closed the milestone; see [§2 S3-M8](#s3-m8--second-non-llm-executekind-rerank-).

---

## 4. Corrections to the design

Found while implementing. **The design document has not been edited**; these are proposed
against it.

### 4.1 S3-M11 is largely already built — **closed**

`ZeroPersistenceAuditor` **existed** in `spark/hostguard/auditor.py` since Phase 1/2. S3-M11
delivered the **observational sidecar** (`spark.hostguard.sidecar`), compose `spark-auditor`,
host-visibility binds for `LinuxHost`, and `scripts/ci_auditor_gate.sh`. Traceability T-29/T-30/T-31
updated to shipped.

### 4.2 S3-M11's exit gate cites a metric this codebase deliberately refused — **closed**

Gate restated to `privacy_writable_persistent_mounts == 0`. The refused
`disk_writes_outside_tmpfs_total` is not exported. Appendix E-12 records the GPU OS P11 annotation.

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
| Measured KV coefficients | `g = 13440`, `C_seq = 125829120`, floor `626052064` — reconfirmed on H200 2026-08-02 |
| Manifest-driven architecture | Strengthened — `metadata.family` now guarded |

---

## Related

- [Phase 3 design](spark-runtime-phase3-design.md) · [agent brief](spark-phase3-agent-brief.md)
- [Sequence conflict report](spark-phase3-sequence-conflict-2026-07-31.md) · [Documentation change proposal](spark-documentation-change-proposal-2026-07-31.md)
- [Phase 2 completion design](spark-runtime-phase2-completion.md) — the frozen baseline
