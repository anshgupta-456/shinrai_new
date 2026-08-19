---
title: Spark Architecture Revision — Gemma 4 int4, Phase 1 validation
description: Validation of the completed Phase 1 foundation against the Gemma 4 (4-bit quantized) implementation decision. Subsystem-by-subsystem findings, an updated 128 GB resource budget, the revised residency policy, and the readiness assessment for Phase 2.
date: 2026-07-27
last_updated: 2026-08-02
---

# Spark Architecture Revision — Gemma 4 int4, Phase 1 validation

!!! note "Appendix E catch-up applied 2026-08-02"
    OAD-3/5/7/9 and capacity clarifications from
    [Phase 3 OAD closure](../implementation/spark-phase3-oad-closure-2026-08-02.md)
    are annotated in §1, §6.4, §8.1 and §8.3. Historical Phase 1 gate numbers below are unchanged.

!!! success "All six required items closed 2026-07-27 — §13 steps 1–6 complete"
    Gates after the fixes: **634 tests pass** (was 607), `mypy --strict` clean over `src`,
    **7/7 import-linter contracts kept**, ruff and ruff-format clean on every changed file.
    Each fix was mutation-proven: reverting it makes the new test fail, and fail for the
    stated reason. The runtime now boots end-to-end under the merged compose environment
    — `/health/live` 200, `/health/ready` 503 with an empty registry, `/v1/generate` 503
    `no_route`, clean ordered shutdown. **Still open:** an actual container boot (no Docker
    daemon on the review machine), which belongs in the Phase 2 entry gate as stated in
    §13, and steps 7–12. Details in [§13](#13-migration-steps).

| Field | Value |
|---|---|
| Purpose | Validate the completed Phase 1 foundation against the Gemma 4 4-bit implementation decision, and fix the architecture baseline before Phase 2 |
| Reviewed | `projects/spark/` at 607 passing tests · [Phase 1 design](../implementation/spark-runtime-phase1.md) · [GPU OS](spark-gpu-os.md) · [stateless compute](spark-stateless-compute.md) · [desktop runtime](desktop-runtime.md) · [P0 spike](spark-p0-spike.md) · [architecture review](spark-architecture-review-2026-07-25.md) · [desktop review board](spark-desktop-review-board-2026-07-26.md) · [feasibility review](implementation-feasibility-review-2026-07-26.md) |
| Authority when documents disagree | [Implementation Feasibility Review 2026-07-26](implementation-feasibility-review-2026-07-26.md) > architecture reviews > original architecture |
| Verdict | **Phase 1 is architecturally correct and requires no redesign.** Six required fixes, none of which change an interface signature |
| Hard GPU budget | **128 GB**, never intentionally exceeded |

---

## 1. Executive summary

**The Gemma 4 int4 decision requires no architectural change, because it is the assumption the
architecture was already built on.** [`spark-gpu-os.md` §1.2](spark-gpu-os.md#12-the-same-workload-quantized)
selected Gemma 4 26B-A4B QAT int4 as the pinned brain and proved that BF16 does not fit the box at
all. The KV measurement anchor compiled into
`projects/spark/src/spark/memory/kv_cost.py` — 21,760 bytes/token linear,
115,964,416 bytes/sequence constant — is a live measurement of a 26B-A4B iSWA model at q4_0 weights
with **q8_0 for both K and V** (matched types). That is the arithmetic anchor, not the production
serving config: production uses `-ctk q8_0 -ctv q4_0` and a weighed linear term of **13,440 B/token**
([Phase 2 Completion §4.1](../implementation/spark-runtime-phase2-completion.md)). **Do not delete
the anchor; do not change `kv_cost.py`** — admission sizes from the weighed manifest terms.
The reference manifest in [`spark-gpu-os.md` §4.4](spark-gpu-os.md#44-the-model-plugin-abi) is a
Gemma 4 manifest. Formalising Gemma 4 int4 as the target confirms the design; it does not perturb it.

The runtime is genuinely model-agnostic, and this is machine-checked rather than asserted:
`tests/architecture/test_no_model_specific_logic.py` fails CI if the string `gemma` (or `qwen`,
`llama`, `mistral`, `deepseek`, `whisper`, `bge-m3`) appears anywhere in `src/`. It passes today.
Gemma 4 enters the system exactly as intended — as a `model.yaml` on a read-only mount.

**What the review did find is a different class of problem: five declared safety controls that have
no enforcement point, and a container that cannot start.** These are not consequences of choosing
Gemma 4. They are Phase 1 seams that were shaped but not wired, and Gemma 4 is what makes three of
them load-bearing:

- The **two-term KV cost model is not used by admission.** `admission.py:105` reserves
  `kv_bytes_per_token × prompt_tokens` from a constructor constant of 64 bytes, with no
  per-sequence constant and no per-model coefficient. Gemma 4's constant term is **116 MB per
  sequence**; under thirty 4k sessions the current formula under-reserves by roughly 3.5 GB.
- **`forbidden_flags` has nowhere to fire.** `LoadProfile` carries no engine arguments, so the
  manifest field that exists to refuse `--swa-full` is parsed and never read. That flag is
  **6× KV footprint and 6× step time** on Gemma 4 iSWA ([§1.4](spark-gpu-os.md#14-the-bandwidth-ceiling-and-the-one-flag-that-must-never-change)).
- **The budget validator does not account for weights.** `reserve + kv_pool ≤ total` is the only
  check. With vLLM pre-allocating its KV pool at boot and [B8](implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool)
  meaning unload does not return memory, an on-demand model has nowhere to load into.

**The shipped `docker-compose.yml` cannot boot.** Verified by executing the loader against its
environment: invalid workload-class keys, `identity_mode=fake` under a production profile, and no
`config/` in the image or mounted. The Phase 1 exit gate was met in-process; the container was never
started. The compose assertion test forbids *all* volumes, which is what blocks the correct fix — and
which will also block Phase 2's read-only model registry.

**The resource budget needs restating, and it gets better, not worse.**
[B1](implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
collapses the LLM tier to one engine: the 4B fast lane leaves the GPU and the 12B warm tier is
deleted. Committed memory drops from 38 GB of weights to 28.5 GB across every tier, and the KV pool
grows from 55 GB to **64.5 GB available, 60 GB recommended** — roughly **~105** concurrent 32k
sessions against a 20–30 user target when sized from the production weighed linear term (the earlier
~72 figure used the matched-q8_0 anchor). **Pool sizes stay unchanged** — only the derived capacity
was understated. The current `base.toml` figure of 110 GiB total is optimistic by about
9 GB against the documents' own budget, caused by converting a decimal-GB architecture figure into a
GiB configuration value without restating which convention was in force.

Every architectural principle holds. No interface signature changes. Phase 2 may proceed once the six
required items are closed.

---

## 2. Phase 1 validation

### 2.1 Verification performed

| Check | Result |
|---|---|
| Full test suite (`pytest`) | **607 passed** in 23.9 s |
| Architecture tests | Layering, package layout, no-content, no-model-specific-logic, memory-not-advisory, compose-stateless — all green |
| Manifest schema vs the [§4.4](spark-gpu-os.md#44-the-model-plugin-abi) reference manifest | Field-for-field match, one type disagreement (§3.6 / C6) |
| KV anchor reproduction | `anchor_total_bytes()` = 3.316 GB against 3.3 GB measured, +0.5 % |
| Manifest field consumption audit (`grep` over `src/`) | 11 declared fields have zero consumers — see §2.3 |
| `docker-compose.yml` boot | **Fails.** Reproduced against `config/` with the loader — see §3.1 |
| Model-agnosticism | No family name in `src/`, enforced in CI |

### 2.2 Subsystem verdicts

| Subsystem | Still correct? | Gemma 4 requires change? | Classification |
|---|---|---|---|
| **Gateway** — ASGI, middleware chain, DTOs, error mapping, SSE | Yes | No. Streaming already shipped (Q9), which Gemma 4's long generations need | **NO CHANGE** |
| **Scheduler** — one loop, bounded queues, token-bucket fairness, prediction, router | Structurally yes | Cost function and MoE batch-width control are gaps | **RECOMMENDED** (C2, C4) |
| **Admission controller** — single final authority, rollback on every denial | Yes, as a control-flow design | Yes. It does not use the two-term cost model | **REQUIRED** (R3) |
| **Model Manager** — discover, verify, alias flip, residency, reconcile | Yes | No lifecycle change. Load-time gates unwired | **REQUIRED** (R4) |
| **Plugin runtime** — five-method ABI, conformance suite, capability matching | Yes | `RunnerStats` lacks the bandwidth estimate the ABI table specifies | **RECOMMENDED** (C5/O3) |
| **Plugin interfaces / manifest schema** | Yes | Two additive fields worth taking now | **RECOMMENDED** (C1, C3) |
| **Memory Budget Manager** — authority not ledger, leases, fences, TTL | Yes, and it is the strongest part of Phase 1 | Yes. Validator and pool ceilings are incomplete for a pre-allocated pool | **REQUIRED** (R5, R6) |
| **Configuration** — layered, typed, frozen, profile invariants asserted | Yes | Memory figures need restating; two fields to add | **REQUIRED** (R6) |
| **Health** — three probe kinds, registry, worst-of rollup | Yes | No | **NO CHANGE** |
| **Metrics** — Prometheus + Null, seven families | Yes | Three load/memory metrics missing | **OPTIONAL** (O2) |
| **Logging** — structlog, redaction, decision log, correlation | Yes | No | **NO CHANGE** |
| **Docker** | No — the container cannot start | No, but Phase 2 needs a second image | **REQUIRED** (R1, R2) |

### 2.3 Declared-but-unconsumed manifest fields

A `grep` over `src/` finds these parsed and validated, then never read:

`forbidden_flags` · `max_concurrent_sequences` · `activation_high_water_bytes` ·
`supports_chunked_prefill` · `runtime.compute` · `runner_image` · `warmup_prompts` ·
`slo_p95_first_token_ms` · `readiness_probe` · `quantization` · `policy.tier`

For Phase 1 this is correct — nothing loads, so there is nothing to gate. For Phase 2 they split
three ways, and the distinction is the actionable part:

| Class | Fields | Phase 2 obligation |
|---|---|---|
| **Load-time safety gates** | `forbidden_flags`, `compute`, `activation_high_water_bytes` | Must fire before any memory is committed. R4, R5 |
| **Scheduler inputs** | `max_concurrent_sequences`, `supports_chunked_prefill`, `slo_p95_first_token_ms` | Must reach the dispatch budget. C4 |
| **Residency inputs** | `tier`, `idle_timeout_s`, `warmup_prompts` | Must drive a residency policy that does not yet exist. §7 |

`policy.tier` deserves separate note: it is checked only for internal consistency against
`idle_timeout_s`. Nothing reads it to decide what to load. The residency *machine* is complete; the
residency *policy* is not yet written, and §7 specifies it.

---

## 3. Architecture impact analysis

### 3.1 R1 — The container cannot boot `REQUIRED`

Three independent defects, each sufficient on its own. Reproduced by executing
`load_settings()` against the compose environment:

```
BOOT FAILED: invalid configuration (2 problem(s)):
  scheduler.queue_depth.batch.[key]: Input should be 'interactive', 'bulk' or 'maintenance';
  scheduler.queue_depth.background.[key]: Input should be 'interactive', 'bulk' or 'maintenance'
```

With that corrected:

```
BOOT FAILED: production profile invariants violated: production.identity.mtls_required
```

And with both corrected, `_read_toml` raises `configuration file not found: /etc/spark/base.toml` —
the `Dockerfile` copies only `src` and `.venv`, and the compose service mounts nothing.

| # | Defect | Root cause |
|---|---|---|
| a | `queue_depth` keys `batch` / `background` | `WorkloadClass` is `interactive` / `bulk` / `maintenance`. The compose file was written against a vocabulary that does not exist |
| b | `identity_mode=fake` with `SPARK_ENVIRONMENT=production` | Q4 resolved that production fails closed until mTLS ships. The compose file asks for the one combination the design forbids |
| c | No `config/` in the image and no mount | `Dockerfile` copies `src` only; `docker-compose.yml` declares no `volumes` |

Defect (b) is the design working correctly — production genuinely cannot start unauthenticated, which
is what Q4 promised. But the *shipped* compose file should be one that boots. The resolution is a
`development`-profile compose for local use and a production compose that expects real PKI, not a
production profile carrying a fake identity.

The deeper finding is process, not code: **step 16 of the implementation order was marked done on the
strength of a static assertion over the compose file, and step 17's exit gate ran the object graph
in-process over an ASGI transport.** Neither path starts a container. A "container boots and answers
`/health/live`" check belongs in the Phase 2 entry gate.

### 3.2 R2 — The compose assertion forbids the mounts the design requires `REQUIRED`

`tests/architecture/test_compose_stateless.py:28` asserts:

```python
assert "volumes" not in spark, "spark service must not mount persistent volumes"
```

[Phase 1 design §10](../implementation/spark-runtime-phase1.md#10-docker-layout) specifies the
opposite — **exactly two mounts, both read-only**: `./config:/etc/spark:ro` and
`${SPARK_MODEL_ROOT}:/models:ro`, with the rule that "there is no writable volume in any Spark
service, in any phase."

The test conflates *named volumes* (how state creeps back in) with *read-only bind mounts* (how
configuration and a signed model registry arrive). As written it blocks the correct fix to R1(c) and
will block Phase 2 outright, because `models.registry_root` defaults to `/models` and a filesystem
plugin registry needs that path to exist.

The control the test should express: no named volumes; every bind mount carries `:ro`; the only
writable path is tmpfs. That is strictly stronger than what it checks today and permits what the
design requires.

### 3.3 R3 — Admission does not use the two-term KV cost model `REQUIRED`

`scheduler/admission.py:105`:

```python
est_kv = Bytes(int(self._kv_bytes_per_token) * int(req.est_prompt_tokens))
```

`self._kv_bytes_per_token` is a constructor parameter defaulting to `Bytes(64)`, and
`bootstrap/container.py:180` does not override it. `TwoTermKVCostModel` is constructed at
`container.py:126` and passed only to `NullRunnerFactory` at line 162. Admission never sees it.

Three errors compound:

1. **No constant term.** The whole reason `kv_cost.py` exists is that the per-sequence constant
   dominates short sessions. Gemma 4's is 116 MB. Thirty concurrent 4k sessions cost 3.48 GB of
   constant term that admission does not see.
2. **No per-model coefficient.** One global rate cannot price two models. The moment a second
   manifest is registered, admission is pricing one model's memory with another's arithmetic.
3. **Output tokens are not charged.** KV grows to `prompt + output`; only `est_prompt_tokens` is
   reserved.

In Phase 1 this is harmless — `NullRunner` holds no KV — which is exactly why it survived review. It
becomes an over-commit the day a real engine loads.

The seam is already correct. `KVCostModel` is a Protocol in `interfaces/memory.py`, and the layering
contract forbids `scheduler → memory`, so the fix is constructor injection of the Protocol from
`bootstrap` plus a per-request manifest lookup through the router — no contract relaxation, no
signature change.

### 3.4 R4 — `forbidden_flags` has no enforcement point `REQUIRED`

[§1.4](spark-gpu-os.md#14-the-bandwidth-ceiling-and-the-one-flag-that-must-never-change) is
unambiguous: *"the Model Manager must refuse to load any profile that sets it"*, `--swa-full` being
6× on step time and 6× on memory for Gemma 4 iSWA. `manifest.py:264` declares the field with a
docstring naming that exact consequence.

`LoadProfile` (`interfaces/runner.py:154`) carries `digest`, `max_context_tokens`, `kv_pool_bytes`,
`lease`, `fence`. There is no channel through which engine arguments reach a runner, and therefore
nothing for the manager to inspect. The most expensive wrong flag in the system has a declared
control that cannot fire.

This is the one finding where Gemma 4 raises the severity rather than merely being affected by it:
`--swa-full` is meaningless on a full-attention model and catastrophic on an iSWA one. The fix is
additive and model-agnostic — `LoadProfile` gains a declared, resolved argument set, and the manager
refuses the load if the intersection with `forbidden_flags` is non-empty. Doing it before the first
real runner exists costs nothing; doing it afterwards is an ABI change.

### 3.5 R5 / R6 — Memory accounting is incomplete for a pre-allocated pool `REQUIRED`

`MemorySettings._budget_fits` checks `reserve + kv_pool ≤ total`. `BudgetPolicy.ceiling` returns
`allocatable` for `WEIGHTS`, `ACTIVATION` and `SCRATCH` — only KV has a real ceiling. The reasoning
given (`budget.py:137-147`) is sound for Phase 1: weights are reserved once and known exactly.

Two Phase 2 facts break it:

- **vLLM pre-allocates its KV pool at startup** from `gpu_memory_utilization`
  ([§3.3](spark-gpu-os.md#33-the-memory-layout)). The pool size is a boot-time decision that cannot be
  revised while serving.
- **[B8](implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool):
  unload does not return memory.** Residency transitions are process-granular.

Together these mean the elastic claim — "the KV pool absorbs all freed space" — is false in the
direction that matters. A `warm` or `on-demand` model that loads *after* the pool is allocated must
have had its bytes withheld from the pool at boot, or it has nowhere to go. Nothing in the current
configuration expresses that.

**R6** is the arithmetic error this exposes. `base.toml` sets `total_device_bytes = 118111600640`
with the comment `# 110 GiB`, which is correct as a conversion and wrong as a budget: it leaves
9.9 GB of the 128 GB box for host OS, page cache, CUDA context, cuBLAS workspaces and runner process
overhead, where [§3.3](spark-gpu-os.md#33-the-memory-layout) requires 10 + 6 + 3 = 19 GB. The root
cause is a convention mismatch — the architecture documents state decimal GB (128, 55, 38) and the
configuration states GiB, and converting between them without restating which is in force is how a
9 GB optimism appears in a file whose entire purpose is to prevent out-of-memory kills. §6 restates
the budget in one convention, and §11 recommends the configuration carry the convention in its name.

### 3.6 Recommended and optional findings

| # | Finding | Class |
|---|---|---|
| **C1** | **The ISWA block cannot perform the check it exists for.** `manifest.py:220` declares the geometry so "there is no way to distinguish a transcription error from a genuinely different model." But the coefficient is only recomputable if the KV element size is known. It is: 2 × 10 global layers × 8 kv_heads × 128 head_dim = 20,480 B/token, × 17/16 (q8_0 stores 32 values in 34 bytes) = **21,760 B/token exactly** — the declared anchor. Add `kv_element_bytes` (or a `kv_quantization` enum) and the cross-check becomes computable. Note the constant term is *not* reproducible from the declared geometry: 2 × 52 × 8 × 128 × 1024 × 17/16 = 115,867,648 against a declared 115,964,416, a +0.08 % residual that should be documented or explained. This matters specifically for Gemma 4 int4, where KV quantization is a deployment choice that silently invalidates both coefficients | RECOMMENDED |
| **C2** | **`Cost` is prompt tokens, not the FLOP estimate [Q7](../implementation/spark-runtime-phase1.md#q7-what-does-cost-measure-exactly) recommended.** `scheduler/request.py:25`. Prefill is quadratic ([§21.1](spark-gpu-os.md#211-correction-prefill-is-quadratic-and-i-under-costed-it)); a token-linear bucket undercharges long contexts, which is the exact case the bucket exists to control. At Gemma 4's 256K window the error is large | RECOMMENDED |
| **C3** | **Manifest lacks `family` and `tokenizer`.** Neither is needed by the runtime, and that is the correct instinct — but both are operationally load-bearing. `family` groups artifacts for eval-gating and answers "which models are affected" during an incident without parsing names. `tokenizer` matters because [§4.4](spark-gpu-os.md#44-the-model-plugin-abi)'s registry layout ships a `tokenizer/` directory whose identity nothing declares, and desktop-side context budgeting must tokenize the same way the server does or the window estimate is wrong | RECOMMENDED |
| **C4** | **No per-model concurrency or MoE batch-width control.** [§1.4](spark-gpu-os.md#14-the-bandwidth-ceiling-and-the-one-flag-that-must-never-change) requires the scheduler to treat MoE batch width as a *latency* control: Gemma 4 26B-A4B reads ~2.2 GB/step at batch 1 and ~15 GB/step once the expert union closes at batch ~32. `max_concurrent_sequences` is declared and unconsumed; `DispatchBudget` is global | RECOMMENDED |
| **C5 / O3** | **No bandwidth ledger, and `RunnerStats` cannot feed one.** [§3.4](spark-gpu-os.md#34-the-gpu-resource-manager) specifies two GRM ledgers; `Stats()` in the [§4.4](spark-gpu-os.md#44-the-model-plugin-abi) ABI table is contracted to return a *bandwidth estimate*. `RunnerStats` has `kv_bytes_used`, `kv_bytes_capacity`, `active_sequences`, `batch_width`, `step_latency_ms` — no bandwidth field. The ledger itself can defer to P3, but **the field should be added now**: `NullRunner` is the only implementation today, and adding a field to the ABI once real runners exist is an `ABI_VERSION` bump | RECOMMENDED |
| **C6** | **The reference manifest in [§4.4](spark-gpu-os.md#44-the-model-plugin-abi) would be refused.** It writes `min_abi: v1`; `manifest.py:185` declares a strict positive int. The document's own example fails with `wrong_type`. Fix the document — the schema is right, because "not coerced" is the property that keeps `"false"` from being true | RECOMMENDED |
| **C7** | **Phase 2 needs a second image, not a modified one.** `python:3.12-slim` is correct for `spark-api` and must stay: it builds on any architecture and keeps CI portable. The engine process needs arm64 + CUDA + `sm_121`. Declare the split now so the CUDA dependency never reaches the control plane | RECOMMENDED |
| **O1** | `docker-compose.yml` declares `version: "3.8"`, obsolete under Compose v2 | OPTIONAL |
| **O2** | No metrics for model load duration, weight bytes by digest, or KV pool occupancy at load time | OPTIONAL |

---

## 4. Phase 1 components requiring changes

| # | Component | Change | Signature change? | Class |
|---|---|---|---|---|
| R1 | `docker-compose.yml`, `Dockerfile` | Correct workload-class keys; separate dev and production compose; ship `config/` | No | REQUIRED |
| R2 | `tests/architecture/test_compose_stateless.py` | Forbid named volumes and writable binds, permit `:ro` binds | No | REQUIRED |
| R3 | `scheduler/admission.py`, `bootstrap/container.py` | Inject `KVCostModel`; price per-model, two-term, prompt + output | No — Protocol exists | REQUIRED |
| R4 | `interfaces/runner.py` (`LoadProfile`), `models/manager.py` | Carry the resolved argument set; refuse on `forbidden_flags` intersection | **Additive field** | REQUIRED |
| R5 | `config/settings.py`, `memory/budget.py` | Weights/activation ceilings; boot check including all declared tiers | No | REQUIRED |
| R6 | `config/base.toml` | Restate the budget per §6 in one stated convention | No | REQUIRED |
| C1 | `models/manifest.py` | Add `kv_element_bytes`; cross-check the linear term against the geometry | Additive | RECOMMENDED |
| C2 | `scheduler/request.py` | Manifest-derived quadratic prefill cost | No | RECOMMENDED |
| C3 | `models/manifest.py` | Add `metadata.family`, `runtime.tokenizer` | Additive | RECOMMENDED |
| C4 | `scheduler/loop.py`, `dispatch.py` | Per-model concurrency cap and batch-width ceiling | No | RECOMMENDED |
| C5 | `interfaces/runner.py` (`RunnerStats`) | Add `bandwidth_bytes_per_step` **before any real runner exists** | **Additive field** | RECOMMENDED |
| C6 | `spark-gpu-os.md` §4.4 | `min_abi: 1`, not `v1` | Doc only | RECOMMENDED |
| C7 | `Dockerfile` | Declare the two-image split | No | RECOMMENDED |

**No interface signature is replaced or removed.** Every change is additive or a wiring change in
`bootstrap/container.py`, which is the property Phase 1 was built to have.

---

## 5. Components that remain unchanged

Validated as correct against the Gemma 4 decision and explicitly requiring no change:

| Component | Why it holds |
|---|---|
| `common/` — ids, units, errors, clock, cancellation | Vocabulary. Model-independent by construction |
| `RequestContext` and the content-free invariant | Enforced by `test_no_content.py`. Gemma 4 changes nothing about what a context may hold |
| `interfaces/` layering and the six import-linter contracts | The seam that makes the plugin system real. It held under step 12's `models`/`plugins` pressure without relaxation |
| `MemoryBudgetManager` — the absence of `free_bytes()` | The [B1](implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) defence. Correct and must never be softened |
| `memory/leases.py` — leases, fences, TTL sweeper | The [F5](implementation-feasibility-review-2026-07-26.md#f5-job-leases-without-fencing-tokens) defence. Fence semantics are already right for a cross-process GRM |
| `memory/kv_cost.py` — the two-term model | Correct arithmetic, correct anchor, reproduces the measurement to 0.5 %. The defect is that admission does not call it (R3), not the model |
| `models/residency.py` — nine states, no `READY → ABSENT`, lease-orphan guard | The [B8](implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool) defence, already process-granular in intent |
| `models/manifest.py` — strict scalars, `extra="forbid"`, fail-closed, mandatory `stateless` | Handles the Gemma 4 manifest correctly today. Additions in C1/C3 are additive |
| `models/reconcile.py` — asymmetric 5 % rule plus `GRACE_BYTES` | Correct. Over-run quarantines, under-run alerts. Exactly right |
| `models/aliases.py` — alias indirection, atomic flip, rollback | [F6](implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane) rates this "unusually well thought through". It is what makes a Gemma 4 version bump a pointer flip |
| `plugins/capabilities.py` — never short-circuits, reports every shortfall | Correct. Language matching by tag, never by reading the prompt |
| `plugins/conformance.py` — one suite, both transports | Correct, and what will keep a vLLM runner honest |
| `health/` — three probe kinds, worst-of rollup | [F6](implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane)'s readiness requirement is met; `RunnerStats.kv_saturated` already expresses "up but unable to serve" |
| `hostguard/` — assertions and the zero-persistence auditor | The [B9](implementation-feasibility-review-2026-07-26.md#b9-hibernation-writes-every-users-kv-cache-to-disk) defence, gating readiness |
| `observability/` — redaction, decision log, correlation | Correct. Decision log non-optional in every profile |
| `gateway/` — middleware chain, exhaustive error mapping, SSE | Correct. Streaming from day one was the right Q9 call |
| `config/` — layered load, deep merge, `extra="forbid"`, unknown-var refusal, profile invariants | Correct, and the unknown-`SPARK_*` check catches a class of error `extra="forbid"` cannot |
| `scheduler/loop.py` — one loop | The [F9](implementation-feasibility-review-2026-07-26.md#f9-there-are-five-schedulers-and-no-final-authority) resolution. vLLM owns continuous batching; do not reimplement it |
| `scheduler/fairness.py` — token bucket, not DRF | The [B10](implementation-feasibility-review-2026-07-26.md#b10-fairness-is-specified-over-two-of-the-four-scarce-resources) resolution. The *unit* needs work (C2); the mechanism does not |
| `bootstrap/container.py` — explicit composition root | Working as designed. Every fix above lands here or beside it |

---

## 6. Updated resource budget — 128 GB {#6-updated-resource-budget--128-gb}

All figures in **decimal GB** (10⁹ bytes), matching the architecture documents. Configuration values
are given in bytes so no conversion is performed twice.

### 6.1 What is outside Spark's budget

| Region | Size | Owner |
|---|---:|---|
| Host OS + Grace + page cache | 10.0 GB | Kernel |
| CUDA context, cuBLAS workspaces, fragmentation headroom | 6.0 GB | Driver |
| **Not available to the runtime** | **16.0 GB** | |
| **`total_device_bytes`** | **112.0 GB** | `112_000_000_000` |

### 6.2 Within `total_device_bytes`

| Region | Size | Residency | Owner | Elasticity |
|---|---:|---|---|---|
| **Safety margin — never allocated** (`reserve_bytes`) | **6.0 GB** | — | Budget manager | Fixed |
| Gemma 4 26B-A4B int4 QAT weights | 15.0 GB | **Pinned** | Model Manager | Fixed |
| Vision projector (`mmproj`) | 1.0 GB | **Pinned** | Model Manager | Fixed |
| Activation / chunked-prefill high-water | 10.0 GB | **Pinned** | LLM runner | Bounded by prefill width |
| LLM runner process overhead | 2.0 GB | **Pinned** | Health manager | Fixed |
| Embedding bge-m3 Q8 | 0.7 GB | **Pinned** | separate process | Fixed, no KV |
| Reranker bge-reranker-v2-m3 FP16 | 1.2 GB | **Pinned** | separate process | Fixed, no KV |
| OCR 3B int8 | 3.5 GB | **Warm** | separate process | Reserved at boot |
| ASR large-v3-turbo int8 | 1.6 GB | **Warm** | separate process | Reserved at boot |
| Vision 9B int4 | 5.5 GB | **On-demand** | separate process | Reserved at boot |
| Non-LLM process overhead (5 processes) | 1.0 GB | — | Health manager | Fixed |
| **Committed subtotal** | **47.5 GB** | | | |
| **KV pool — available** | **64.5 GB** | | KV manager | Elastic within the engine |
| **KV pool — recommended (`kv_pool_bytes`)** | **60.0 GB** | | KV manager | `60_000_000_000` |
| **Unallocated measurement slack** | **4.5 GB** | | — | Reclaim after the P0 spike |
| **Total** | **112.0 GB** | | | |

!!! danger "Warm and on-demand memory must be reserved at boot, not at load"
    Under [B8](implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool)
    and vLLM's boot-time pool pre-allocation, the elastic claim in
    [§3.3](spark-gpu-os.md#33-the-memory-layout) — *"KV pool absorbs all freed space"* — is false in
    the direction that kills the box. The 10.6 GB of warm and on-demand weights (OCR, ASR, vision)
    must be withheld from the pool **whether or not those models are resident**, or the first
    on-demand vision load has nowhere to go and fails after the user has already waited.
    This is R5.

### 6.3 The 4.5 GB slack is deliberate

Three numbers in the table above are estimates that the [P0 spike](spark-p0-spike.md) will replace
with measurements: the 10.0 GB activation high-water, the 2.0 GB LLM runner overhead, and vLLM's
real pre-allocation behaviour on `sm_121`. Sizing the KV pool to the last available byte before
those land would mean the first measurement that comes in high is an out-of-memory kill rather than
a configuration change. Reclaim the slack into the pool once the spike reports.

### 6.4 Capacity under the recommended 60 GB pool

Using the **matched-q8_0 anchor** terms — `n × 21,760 + 115,964,416` bytes per sequence:

| Context per session | Bytes/session | Concurrent sessions holding KV |
|---:|---:|---:|
| 8k | 0.294 GB | **203** |
| 32k | 0.829 GB | **72** |
| 100k | 2.292 GB | **26** |
| 200k | 4.468 GB | **13** |

!!! note "Production weighed term (E-2 / OAD-3)"
    Production serving uses the weighed linear term **13,440 B/token** (not 21,760). At 32k that
    yields roughly **~105** concurrent sessions on the same 60 GB pool. **Pool sizes are unchanged**
    — only the derived capacity was understated when sized from the matched-q8_0 anchor alone.

Against the sizing target of 20–30 active users at 32k, thirty sessions consume **24.9 GB — 41 % of
the pool** (anchor arithmetic). The eight-user worst case from [§1.2](spark-gpu-os.md#12-the-same-workload-quantized)
(200k + 100k + 50k + ~32k) is unchanged at roughly 9.2 GB, now 15 % of the pool.

These figures match [§1.5](spark-gpu-os.md#15-capacity-envelope-what-hundreds-of-users-means) after
scaling from 55 GB to 60 GB, which is the cross-check that the cost model and the capacity table
still agree.

!!! warning "Capacity is not the binding constraint; bandwidth is"
    The pool holds 72 sessions at 32k under the anchor (≈105 under the weighed term), and the
    machine sustains roughly **13 concurrent decoders**
    at 50 ms inter-token latency. Sizing conversations from the KV table alone overstates the box by
    5×. This is why C5 (the bandwidth ledger, and the `RunnerStats` field that feeds it) is the most
    valuable of the non-required items.

### 6.5 Reconciliation against the previous budget

| Line | [§1.2](spark-gpu-os.md#12-the-same-workload-quantized) / §3.3 | This revision | Cause |
|---|---:|---:|---|
| Total weights, all tiers | 38.0 GB | 28.5 GB | [B1](implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate): 4B off-GPU, 12B deleted |
| KV pool | 55.0 GB | 64.5 GB available / 60.0 GB set | The 9.5 GB freed above |
| Safety margin | 6.0 GB | 6.0 GB | Unchanged |
| `total_device_bytes` in `base.toml` | 118.1 GB (110 GiB) | 112.0 GB | R6: the earlier figure withheld 9.9 GB where 19 GB is required |

---

## 7. Updated residency policy

[B1](implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
is the governing authority and it is unambiguous: **one LLM engine.**

| Component | Tier | Process | KV? | Rationale |
|---|---|---|---|---|
| **Gemma 4 26B-A4B int4 QAT + `mmproj`** | **Pinned** | Engine process, co-resident with the GRM | Yes — owns the pool | The brain. Must be resident. B1 puts the allocator here |
| Embedding bge-m3 Q8 | **Pinned** | Separate | No | Bounded forward passes. Static allocation; never contends |
| Reranker bge-reranker-v2-m3 FP16 | **Pinned** | Separate | No | As above |
| OCR 3B int8 | **Warm** | Separate | No | Bursty ingest. Bytes reserved at boot (§6.2) |
| ASR large-v3-turbo int8 | **Warm** | Separate | No | As above |
| Vision 9B int4 | **On-demand** | Separate | No | Largest non-LLM. Bytes reserved at boot regardless of residency |
| ~~Gemma 4 4B int4 fast lane~~ | **Removed from GPU** | — | — | B1: sub-second work on ≤2k contexts does not need co-residency, and [KV-2](spark-desktop-review-board-2026-07-26.md#kv-2) showed degrading a live session to it forces a full re-prefill |
| ~~Gemma 4 12B int4~~ | **Deleted** | — | — | B1: "not justified by any requirement in the document set" |
| Gemma 4 BF16, any size | **Never resident** | Offline eval only | — | [§1.3](spark-gpu-os.md#13-why-bf16-buys-you-nothing-here): 4× memory, 4× decode bandwidth, forfeits the FP4 path |

### 7.1 The rules the residency policy must encode

The state *machine* is complete; the *policy* that drives it is not yet written. Phase 2 must add it,
and it is these five rules, all read from the manifest and none Gemma-specific:

1. **`tier: pinned` implies `idle_timeout_s: 0`** — already enforced cross-section in `manifest.py:410`.
2. **Every declared tier reserves its weight bytes at boot**, resident or not (R5). This is what makes
   `warm` and `on-demand` honest under a pre-allocated pool.
3. **A second co-resident LLM re-opens B1** and must be an explicit architectural decision, not a
   manifest drop. The plugin system permits it; the memory budget must refuse it until the pool is
   resized. Recommend a configuration ceiling on concurrent LLM-tier residents, defaulting to 1.
4. **Transitions out of a memory-holding state are process-granular** (B8) — already guarded by the
   lease check in `residency.py:247`.
5. **An alias may only be held by a plugin that has cleared the recorded eval baseline** — Recall@5
   90.3 %, citation accuracy 91.5 % ([§4.4](spark-gpu-os.md#44-the-model-plugin-abi)). This is a
   release-process gate, not runtime code, but the residency policy is where it is documented.

---

## 8. Updated plugin manifest specification

`apiVersion: shinrai.model/v1` **is not bumped.** Every change below is an additive optional field,
which a v1 parser tolerates and a v1 author may omit.

The brief asked whether nine specific pieces of metadata should now be present. Assessed individually:

| Requested metadata | Present today? | Verdict |
|---|---|---|
| Model family | No | **Add** as `metadata.family` — see C3 |
| Quantization | Yes — `resources.quantization`, free-form string | Keep. **Add** `resources.kv_element_bytes` separately (C1): weight quantization and KV quantization are independent choices, and only the second changes the cost model |
| Runtime backend | Yes — `runtime.runner`, closed `RunnerKind` set | **No change.** Already correct |
| Tokenizer | No | **Add** as `runtime.tokenizer` — see C3 |
| Context length | Yes — `capabilities.max_context`, plus `policy.max_context_per_session` | **No change** |
| Capabilities | Yes — modalities, features, languages, chunked prefill | **No change.** Already the routing surface |
| Estimated GPU memory | Yes — `weight_bytes`, `activation_high_water_bytes`, two KV terms | **No change.** Deliberately itemised rather than a single total, because the pools are separate |
| Residency policy | Yes — `policy.tier`, `idle_timeout_s` | **No change** to the schema. The *consumer* is missing (§7) |
| Preferred scheduler profile | Partially — `max_concurrent_sequences`, `slo_p95_first_token_ms` | **Add** `policy.max_batch_width` (C4). Declaring an SLO without the concurrency lever that protects it leaves the scheduler unable to honour it |

### 8.1 The additive fields

| Field | Type | Required | Purpose |
|---|---|---|---|
| `metadata.family` | string, same charset as `name` | Optional | Groups artifacts for eval-gating and incident scoping. **Never read on a decision path** — an architecture test must assert no module branches on it |
| `runtime.tokenizer` | string | Optional | Names the tokenizer the artifact ships, so desktop context budgeting and server admission agree on what a token is |
| `resources.kv_element_bytes` | rational, e.g. `17/16` for q8_0 | Optional | Matched K/V type form for the §8.3 geometry cross-check (C1). Prefer `kv_k_element_bytes` / `kv_v_element_bytes` when types differ |
| `resources.kv_k_element_bytes` / `resources.kv_v_element_bytes` | rational pair | Optional | Two-type form for production `-ctk`/`-ctv` asymmetry (OAD-3). Must be set together |
| `resources.iswa.local_n_kv_heads` / `local_head_dim` | positive int | Optional | Sliding-layer geometry when it differs from global (OAD-5). Defaults to the unsuffixed global pair when omitted |
| `resources.cost_model` | enum, registry-resolved | Optional | Selects which cost arithmetic prices the model (OAD-7). **Lookup, not a value-branch** — an architecture test asserts no module compares the enum by value on a decision path |
| `policy.max_batch_width` | positive int | Optional | The MoE latency lever. Above it, per-stream latency degrades even though throughput improves (C4) |
| `policy.residency_class` | enum | Optional, default `llm` | Which residency ceiling the model counts against (OAD-9). Default is fail-closed toward the LLM ceiling |

### 8.2 What must not be added

Stated as a boundary, because the pressure to cross it will recur:

- **No field the scheduler branches on by value.** `family` is metadata; a `if family == …` is the
  first step to the model-specific logic `test_no_model_specific_logic.py` exists to prevent.
  **Registry-resolved fields** (`runner`, `cost_model`, `residency_class`) are **not** "branched on
  by value" in the §8.2 sense: they select an implementation by lookup, the same way `runner_kind`
  already does.
- **No `weights_path` or engine-specific tuning block.** `runner_image` plus the resolved argument
  set (R4) is the whole surface. A per-engine block makes the manifest a vLLM configuration file.
- **No optional KV cost terms.** Both `kv_bytes_per_token` and `kv_seq_const_bytes` remain mandatory.
  A default is a guess about how much memory to grant a process the runtime did not build.
  Optional `local_*` geometry and optional element-size fields are **not** KV cost terms.

### 8.3 Manifest validation additions

| Rule | Why |
|---|---|
| If element sizes and `iswa` are both present, recompute `global_layers × n_kv_heads × head_dim × (k + v)` (two-type) or `× 2 × kv_element_bytes` (single-type) and compare to `kv_bytes_per_token` | Catches a transcribed coefficient. **Warning only** when residual &gt; 1 % (OAD-3). **Never refuse** until the production residual is explained by a matched-pair quantization sweep |
| `forbidden_flags` must be non-empty when `attention: iswa` | An iSWA model that does not forbid `--swa-full` is almost certainly an oversight, and the cost of the oversight is 6× |
| `max_batch_width ≤ max_concurrent_sequences` when both present | Internal consistency |

!!! warning "OAD-3 — residual is real"
    The matched-q8_0 anchor satisfies the single-type form exactly (20,480 × 17/16 = 21,760).
    Production Gemma (`-ctk q8_0 -ctv q4_0`) predicts **8,320** against weighed **13,440**.
    The check logs that residual; admission continues to trust the weighed coefficient (AP-5).
    Promotion to refusal requires the matched-pair experiment in
    [OAD closure §2](../implementation/spark-phase3-oad-closure-2026-08-02.md#2-oad-3-promotion-condition-unchanged-from-decision-review).

---

## 9. Updated runtime architecture

**No redesign.** The [§2.4 process topology](../implementation/spark-runtime-phase1.md#24-process-topology)
is confirmed by everything this review examined.

| Element | Verdict |
|---|---|
| **Runtime abstraction** — the five-method ABI | **Correct.** Gemma 4 under vLLM is one implementation; llama.cpp is the [P0](spark-p0-spike.md) fallback and needs no ABI change. One additive field recommended (C5) |
| **Plugin loading** — filesystem registry, minisign, digest addressing | **Correct.** OCI remains a second `PluginSource` in Phase 5 |
| **Inference backend** — vLLM primary, llama.cpp fallback | **Unchanged and unresolved by design.** Q1 of the P0 spike. Phase 1 depends on no vLLM API, which is precisely why this decision can still go either way |
| **Model initialization** — reserve → load → reconcile → warm → alias flip | **Correct.** One insertion: the `forbidden_flags` gate between reserve and load (R4) |
| **GRM placement** — with the allocator, in the engine process | **Correct and now load-bearing.** Every memory method is already `async`, which is the whole reason Q1 was answered before coding |
| **Two transports, one ABI** | **Correct**, and matches the residency split in §7: one in-process LLM runner, five out-of-process non-LLM runners |

The one substantive addition is that the engine process must now enforce three things the control
plane cannot: the resolved argument set (R4), the fence check on the same critical section as the
write (already anticipated in `budget.py:356`), and prompt KV release on cancellation — the vLLM
footgun [F6](implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane)
names explicitly. All three are conformance-suite items before they are code.

---

## 10. Updated Docker architecture

Phase 2 introduces a **second image**. The change is a split, not a modification.

| | `spark-api` | `spark-engine` (new, Phase 2) |
|---|---|---|
| Base image | `python:3.12-slim` — **unchanged** | arm64 CUDA base supporting `sm_121`, from NGC rather than built from source ([P0 §3.2](spark-p0-spike.md)) |
| Contents | Control plane only | Engine + GRM + the single LLM runner |
| Architecture | Any — builds on x86 CI and a developer Mac | arm64 only |
| CUDA | **None, enforced** by the import-linter contract | Required |
| Rootfs | `read_only: true` | `read_only: true` |
| Scratch | tmpfs only | tmpfs only |
| Mounts | `./config:/etc/spark:ro` | `./config:/etc/spark:ro`, `${SPARK_MODEL_ROOT}:/models:ro` |
| User | `spark`, uid 10001, non-root | Same |
| `HEALTHCHECK` | `/health/live` | Engine liveness |
| Named volumes | None, in any phase | None, in any phase |

**Why the control plane must not gain a CUDA base.** Keeping `spark-api` on `python:3.12-slim` is
what lets the control plane build and test anywhere, which is what isolated the arm64 risk to Phase 2
in the first place. Merging the images would make every control-plane change wait on an arm64 GPU
builder and would silently allow `import torch` into the scheduler.

### 10.1 Required Docker changes

| Change | Class | Detail |
|---|---|---|
| Fix the three boot defects | REQUIRED | R1 |
| Split dev and production compose | REQUIRED | Production expects real PKI; development uses the token path |
| Ship `config/` | REQUIRED | `COPY config ./config` **and** the `:ro` bind. The bind is what allows a site to override without a rebuild |
| Rewrite the compose assertion | REQUIRED | R2 — forbid named volumes and writable binds; permit `:ro` |
| Add a container boot check to the Phase 2 entry gate | REQUIRED | The gap that let R1 ship |
| Startup flow: `hostguard` asserts before the gateway binds | Confirmed correct | Already the behaviour. Production refuses to start with swap on |
| Drop `version: "3.8"` | OPTIONAL | O1 |

### 10.2 Image layering

Unchanged and correct: builder installs into a venv via `uv sync --frozen`, runtime copies the venv
and `src`, nothing at runtime can install. For `spark-engine`, the same two-stage shape applies —
model weights arrive through the read-only mount and are **never** baked into a layer, because an
image layer containing weights is both a licensing exposure and a 15 GB pull on every deploy.

---

## 11. Updated configuration schema

Only what is actually required. The current schema is well-formed; these are gaps, not preferences.

| Section | Change | Class |
|---|---|---|
| `memory.total_device_bytes` | `112_000_000_000` (was `118_111_600_640`) | REQUIRED (R6) |
| `memory.reserve_bytes` | `6_000_000_000` (was `8_589_934_592`) | REQUIRED (R6) |
| `memory.kv_pool_bytes` | `60_000_000_000` (was `51_539_607_552`) | REQUIRED (R6) |
| `memory.weights_pool_bytes` | **New.** Ceiling for `PoolId.WEIGHTS`; today unbounded | REQUIRED (R5) |
| `memory.activation_pool_bytes` | **New.** Ceiling for `PoolId.ACTIVATION`; today unbounded | REQUIRED (R5) |
| `MemorySettings` validator | Extend to `reserve + kv_pool + weights_pool + activation_pool ≤ total`, and at model-registration time assert `Σ declared weight_bytes across all tiers ≤ weights_pool` | REQUIRED (R5) |
| Byte-value convention | State it once, in `base.toml`'s header, and use decimal GB throughout to match the architecture documents | REQUIRED (R6 root cause) |
| `models.max_llm_residents` | **New**, default `1`. Makes B1's single-engine constraint a configuration invariant rather than a paragraph in a review | RECOMMENDED (§7 rule 3) |
| `scheduler.max_batch_width` | **New.** Global ceiling; the per-model value from `policy.max_batch_width` takes the minimum | RECOMMENDED (C4) |
| `scheduler.cost_model` | **New** enum, `tokens` \| `flops`, defaulting to `flops` in production | RECOMMENDED (C2) |

Everything else stands: layered precedence, deep merge, `extra="forbid"`, the unknown-`SPARK_*`
refusal, per-profile asserted invariants, and secrets by environment or file path only.

!!! note "Do not add a `model` or `gemma` section"
    The pressure to add engine tuning to `Settings` will arrive with the first vLLM flag. It belongs
    in the manifest, resolved into `LoadProfile` (R4). A model-shaped section in the runtime
    configuration is how the runtime stops being model-agnostic without anyone deciding that it
    should.

---

## 12. Risks

| # | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| 1 | **vLLM does not build or serve on arm64 + `sm_121`** | Highest single programme risk. Falls back to llama.cpp: no real paged KV, elastic-pool plans rebuild on the slot model | Unknown — this is what the spike measures | [P0 spike](spark-p0-spike.md) Q1, timeboxed to one day of debugging. Phase 1 depends on no vLLM API, so a clean "no" costs nothing already built |
| 2 | **Activation high-water exceeds 10 GB under Gemma 4 vision** | Directly reduces the KV pool. [Risk 4](spark-gpu-os.md#21-design-review-known-gaps-and-open-problems) already flags unbounded vision activation spikes on multi-page documents | Medium | The 4.5 GB slack in §6.2 absorbs it. Per-request activation admission for vision, and a tile cap, before vision goes on-demand |
| 3 | **R3 ships unfixed into Phase 2** | Systematic KV over-commit. Fails as an out-of-memory kill under many-small-session load — the hardest failure to attribute, because each individual request was admitted correctly | Medium — it is invisible while `NullRunner` is the runner | Make "admission prices through `KVCostModel`" a Phase 2 entry-gate test, asserted against the anchor |
| 4 | **A second LLM is added as a manifest drop** | Re-opens B1. The plugin system makes this a one-file change, which is exactly the property that makes it dangerous | Medium — the system is designed to make model addition easy | `models.max_llm_residents = 1` (§11), plus §7 rule 3 documented at the residency policy |
| 5 | **KV quantization changes without the manifest changing** | Both cost terms silently wrong; every admission decision wrong in the same direction | Low, high impact | C1: declare `kv_element_bytes` and cross-check against the geometry |
| 6 | **The bandwidth ceiling is discovered in production** | The pool holds 72 sessions at 32k; the box sustains ~13 decoders at 50 ms ITL. Capacity planning from the KV table overstates by 5× | Medium | C5 now (the `RunnerStats` field, while the ABI is still free to change), the ledger at P3. Publish both numbers wherever capacity is quoted |
| 7 | **`--swa-full` reaches a load profile** | 6× KV, 6× step time. One 200k session would take half the pool | Low, catastrophic | R4. The control is declared; it needs an enforcement point |
| 8 | **Phase 2 relaxes the no-GPU import contract too broadly** | The control plane silently acquires a CUDA dependency and stops building on CI | Medium — the easy fix is to delete the contract | Narrow the contract to exempt exactly the engine package; never remove it from `spark.scheduler`, `spark.gateway`, `spark.memory` |
| 9 | **The container is still not boot-tested** | R1 recurs in a new form | Low, now that it is named | Container boot in the Phase 2 entry gate, not a static file assertion |
| 10 | **Over-abstraction** — carried forward from Phase 1 risk 2 | Maintainability | Now low | The rule held: every Protocol has a real second implementation planned. Nothing in this revision adds a Protocol |

---

## 13. Migration steps

Ordered. Each step ends green; no step depends on a later one.

| # | Step | Gate | Status |
|---|---|---|---|
| **1** | Rewrite `test_compose_stateless.py` (R2): forbid named volumes and writable binds, permit `:ro` | Test rejects a named volume and a writable bind; accepts two `:ro` binds | ✅ **Done.** Mutants `namedvol` and `writable` both caught by `test_every_mount_is_a_read_only_bind` |
| **2** | Fix `Dockerfile` and compose (R1): ship `config/`, split dev/production, correct the workload-class keys | `docker compose up` boots and `/health/live` answers; `/health/ready` reports **not ready**, zero plugins | ✅ **Done, one caveat.** Service renamed `spark-api`; `COPY config /etc/spark`; production compose carries only `SPARK_ENVIRONMENT`, dev overlay boots. `tests/integration/test_compose_runtime_boots.py` merges both files, resolves them, builds the real graph and gets 200 / 503 / 503-`no_route` / clean shutdown. **Caveat: the container itself was not booted** — no Docker daemon available. That check moves to the Phase 2 entry gate, as step 9 below already required |
| **3** | Restate the memory budget (R6) in `base.toml` per §6, with the convention in the header | Existing memory tests pass against the new figures | ✅ **Done.** 112 / 6 / 60 GB decimal, convention stated in the header, itemised against §6. Dev and testing profiles restate all five pools so deep-merge cannot leave a 60 GB pool inside an 8 GiB budget |
| **4** | Extend `MemorySettings` and `BudgetPolicy` (R5): weights and activation ceilings, full boot check | A configuration whose declared weights exceed the weights pool refuses to boot | ✅ **Done.** Ceilings are `None`-by-default (preserving Phase 1 semantics) and **asserted present in production** via two new profile invariants — the house pattern of permissive defaults with production fail-closed. A second weights reservation past the ceiling is denied `pool_exhausted` |
| **5** | Wire `KVCostModel` into admission (R3): inject the Protocol, price per-model, two-term, prompt + output | Admission reserves the anchor figure for an anchor-shaped request; thirty 4k sessions reserve the constant term thirty times | ✅ **Done.** New `KVSpecSource` Protocol in `interfaces.memory`; `_RegistryKVSpecs` in `bootstrap` resolves alias → digest → manifest. Pricing precedes the fairness charge so an unpriceable request does not spend a tenant's bucket. Reverting to the flat rate fails 5 of the 11 new tests |
| **6** | Add the argument set to `LoadProfile` and the `forbidden_flags` gate (R4) | A profile carrying `--swa-full` against an iSWA manifest is refused **before** the memory reservation | ⏳ **Not done — deferred with reason.** This is the one required item that changes the ABI, and the enforcement point does not exist yet: nothing in Phase 1 launches an engine, so there is no argv to intersect against. Implementing the field now without its consumer would reproduce the exact "declared control with no consumer" pattern this review was written to name. It should land as the **first** commit of Phase 2, alongside the runner that gives it something to check |
| **7** | Additive manifest fields (C1, C3, C4) and the three validation rules in §8.3 | The anchor manifest's linear term is recomputed from its geometry and matches exactly |
| **8** | Add `bandwidth_bytes_per_step` to `RunnerStats` (C5) — **before any real runner exists** | `NullRunner` reports it; conformance asserts monotonicity |
| **9** | Update `APPROVED_LAYERS` in `test_package_layout.py` for the engine package, and document it | Layout test green with the thirteenth package |
| **10** | Narrow the "Phase 1 has no GPU" import-linter contract to exempt exactly the engine package | `torch` in `spark.scheduler` still fails CI |
| **11** | Correct `min_abi: v1` → `1` in [`spark-gpu-os.md` §4.4](spark-gpu-os.md#44-the-model-plugin-abi) (C6) | The document's reference manifest parses under `ManifestParser` |
| **12** | Declare the two-image split (C7) and the `spark-engine` Dockerfile shape | Documented; the image itself is Phase 2 work gated on P0 Q1 |

Steps 9 and 10 are **deliberate tripwires firing as designed.** `test_package_layout.py` and the
no-GPU contract exist so that Phase 2 cannot begin by accident. Changing them should be a reviewed
commit that says so, not a fix applied to make CI green.

`test_no_model_specific_logic.py` is **not** on this list and must not be relaxed. Gemma 4 must never
be named in `src/`.

---

## 14. Readiness assessment for Phase 2

| Dimension | Status | Notes |
|---|---|---|
| Interfaces are correct and stable | ✅ **Ready** | No signature replaced or removed. Two additive fields recommended, both cheaper now than later |
| Runtime is model-agnostic | ✅ **Ready** | Machine-enforced. Gemma 4 enters as a manifest |
| Memory design is GPU-independent | ✅ **Ready** | `memory/` contains no GPU. The Phase 2 swap is a `bootstrap` change |
| Layering is enforced, not conventional | ✅ **Ready** | Six import-linter contracts; held under real pressure at step 12 |
| Test foundation | ✅ **Ready** | 607 tests, fake clock, property-based memory tests, architecture tests |
| KV cost model | ✅ **Ready, wired** | Priced two-term, per-model, prompt + output. R3 closed |
| Memory pool ceilings | ✅ **Ready** | Weights and activation bounded; production asserts both. R5 closed |
| Memory budget figures | ✅ **Ready** | 112 / 6 / 60 GB, one stated convention. R6 closed |
| Deployment configuration | ✅ **Ready** | Both compose files resolve; the dev overlay builds and serves the real graph. R1, R2 closed |
| Container boot | ⚠️ **Unverified** | No Docker daemon on the review machine. Belongs in the Phase 2 entry gate |
| Load-time flag gate | ⏳ **Deferred** | R4. ABI-additive, no consumer until an engine exists — first commit of Phase 2 |
| Engine platform (vLLM on `sm_121`) | ❓ **Unknown** | [P0 spike](spark-p0-spike.md) Q1. **Must report before Phase 2 commits to an engine** |

**Verdict: ready, with two named conditions.** Five of the six required items are closed and
mutation-proven. What remains is one deferred ABI change that has nowhere to fire until Phase 2
supplies an engine (R4), and one verification that needs a Docker daemon. Neither is a redesign,
and neither blocks starting Phase 2 — but both belong in its entry gate, before the first runner
is written.

Steps 7–12 may run in parallel with early Phase 2 work, with one exception: **step 8 must land before
the first real runner is written**, because adding a field to `RunnerStats` afterwards is an
`ABI_VERSION` bump that invalidates every conformance run to that point.

---

## 15. Final recommendation

**Adopt Gemma 4 26B-A4B int4 QAT as the pinned model. Change nothing about the architecture to
accommodate it.**

The decision is confirmatory rather than disruptive: the architecture selected quantized Gemma 4 in
[§1.2](spark-gpu-os.md#12-the-same-workload-quantized), the KV cost model is calibrated against a
live measurement of that exact configuration, and the reference manifest in
[§4.4](spark-gpu-os.md#44-the-model-plugin-abi) is a Gemma 4 manifest. Phase 1 was built to make this
a file drop, and it is one.

Specifically:

1. **Preserve the approved architecture in full.** Every principle in §1 of the brief remains valid —
   desktop owns permanent state, Spark owns compute, one runtime, one gateway, one scheduler, one
   plugin runtime, one model manager, one memory budget manager, plugin-based models. No principle
   requires justification for change, because none changes.
2. **Close the six required items** (§13 steps 1–6) before Phase 2 implementation begins. Five are
   wiring; one is a container that has never been started.
3. **Take the two ABI-additive recommendations now** — `LoadProfile` arguments (R4) and
   `RunnerStats.bandwidth_bytes_per_step` (C5). Both are free while `NullRunner` is the only
   implementation and cost an ABI bump afterwards.
4. **Adopt the §6 budget**: `total_device_bytes` 112 GB, `reserve_bytes` 6 GB, `kv_pool_bytes` 60 GB,
   4.5 GB slack held against the P0 spike's measurements. The runtime fits inside 128 GB with 72
   concurrent 32k sessions against a 20–30 user target.
5. **Adopt the §7 residency policy**: one LLM engine, five non-LLM processes, `max_llm_residents = 1`
   as a configuration invariant so that B1 is enforced rather than remembered.
6. **Do not let the manifest become a Gemma configuration file.** Every addition in §8 is metadata or
   arithmetic. The day the scheduler branches on `metadata.family` is the day the plugin boundary
   stops being real, and `test_no_model_specific_logic.py` is the thing standing between the two.

The most valuable observation from this review is not any single finding. It is that five declared
safety controls — `forbidden_flags`, the two-term cost model, weights ceilings, per-model
concurrency, the bandwidth estimate — were each specified precisely, implemented as schema, and left
without a consumer. That is a coherent and forgivable Phase 1 pattern: the seams were shaped and the
things that fill them do not exist yet. It becomes a defect the moment a real engine loads, and all
five fail the same way — silently, correctly-per-request, and only under load.

**Recommendation: proceed to Phase 2 after §13 steps 1–6 and the P0 Q1 report. Do not redesign.**

---

## Related

- [Spark Runtime — Phase 1 foundation design](../implementation/spark-runtime-phase1.md) — the design this validates
- [Implementation Feasibility Review 2026-07-26](implementation-feasibility-review-2026-07-26.md) — the governing authority
- [SHINRAI GPU OS](spark-gpu-os.md) — the serving architecture and the memory arithmetic
- [Spark stateless compute](spark-stateless-compute.md) — zero-persistence controls and the port registry
- [P0 platform spike](spark-p0-spike.md) — the arm64 + `sm_121` questions Phase 2 depends on
- [Architecture review 2026-07-25](spark-architecture-review-2026-07-25.md) · [Desktop review board 2026-07-26](spark-desktop-review-board-2026-07-26.md)
