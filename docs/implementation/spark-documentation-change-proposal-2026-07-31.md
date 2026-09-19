---
title: Documentation change proposal — C2 · C3 · C4 · C5
description: Four places where architecture documents and measured hardware behaviour disagree. Each entry names the document, the measured evidence, the impact, and the smallest recommended edit. No architecture document has been modified; this is for review.
date: 2026-07-31
last_updated: 2026-07-31
---

# Documentation change proposal — 2026-07-31

!!! danger "NOTHING HAS BEEN CHANGED. This is a proposal for review"
    No file under `docs/architecture/` has been modified in producing this. Each item below states
    the conflicting document, the measured evidence, the impact, and the smallest edit that would
    resolve it. **Measurements are authoritative for implementation facts; documents are
    authoritative for design.** Where those disagree, both are stated and neither is silently
    rewritten.

| Field | Value |
|---|---|
| Items | C2 · C3 · C4 (measurement conflicts) · C5 (engine conflict) |
| Measured by | `projects/spark/scripts/measure_kv_coefficients.sh`, H200, 2026-07-31 |
| Verified by | `test_the_priced_ledger_agrees_with_the_card_within_five_percent` — **PASSED on hardware** |
| Documents affected | `spark-architecture-revision-2026-07-27.md` (authority 1) · `spark-gpu-os.md` (authority 3) |
| Code changes proposed | **None.** Phase 2 is frozen |

---

## The measurement, once

Every item below refers to it, so it is stated here rather than four times.

`scripts/measure_kv_coefficients.sh` weighs per-process device memory via
`nvidia-smi --query-compute-apps` under the **production** KV quantization (`-fa on -ctk q8_0
-ctv q4_0`), which is exactly what `plugins/args.py` emits.

**Phase 1 — sweep `-c` at `-np 1`.** Linear from 16384 up, residual **zero** at all three points:

```text
used(c) = 15414067200 + 13440·c
c = 4096 / 8192 sit 25.5 / 9.0 MiB above the line (a decaying allocator floor)
```

**Phase 2 — hold `-c 65536`, sweep `-np 1/2/4/8`:**

```text
C_seq = 125829120   (120.000 MiB/sequence, from np 4→8)
floor = 626052064   identical to the byte at BOTH np=4 and np=8
```

**Three independent routes agree.** The two sweeps reconcile exactly —
`floor(np=1) 670092256 + C_seq 125829120 = 795921376`, byte-identical to the phase-1 intercept from a
separate run. And the GGUF geometry predicts the sliding windows at
`25 layers × 8 kv heads × 256 × 1.625` over a 1536-token window = **121.88 MiB** against **120.00**
measured.

---

## C2 — The KV anchor is presented as a measurement of the served configuration

### Conflicting document

[`spark-architecture-revision-2026-07-27.md`](../architecture/spark-architecture-revision-2026-07-27.md) §1
(Executive summary):

> *"The KV measurement anchor compiled into `memory/kv_cost.py` — 21,760 bytes/token linear,
> 115,964,416 bytes/sequence constant — **is a live measurement of a 26B-A4B iSWA model at q4_0 with
> q8_0 KV**."*

### Measured evidence

| Term | Document | Measured (production KV) | Delta |
|---|---|---|---|
| `kv_bytes_per_token` | 21,760 | **13,440** | document 62 % high |
| `kv_seq_const_bytes` | 115,964,416 | **125,829,120** | document 8 % low |
| per-process floor | *(absent)* | **626,052,064** | missing entirely |

### Analysis — both statements can be true

The anchor says *"q8_0 KV"*, singular. Production runs **`-ctk q8_0 -ctv q4_0`** — different types for
K and V. `2 × 10 × 8 × 128 × 17/16 = 21,760` reproduces the anchor exactly under q8_0 for **both**,
which is almost certainly the configuration it was taken at. **The anchor is not wrong; it is a
measurement of a configuration this system does not serve**, presented in the executive summary as
though it were.

### Impact

§3.3 (R3) sizes **admission** on the anchor. The error is not a uniform bias — it **flips sign with
session mix**, which is the worst shape for a number nobody re-derives:

| Session shape | Anchor prices | Measured + floor | Anchor is |
|---|---|---|---|
| 4 × 32768 (the manifest's own) | 3.316 GB | 2.891 GB | +0.43 GB over |
| 1 × 131072 | 2.968 GB | 2.513 GB | +0.46 GB over |
| 20 × 2048 | 3.211 GB | 3.693 GB | **−0.48 GB under** |

A single-shape spot-check reveals one and conceals the other.

### Recommended edit — smallest that resolves it

In §1, change *"is a live measurement of a 26B-A4B iSWA model at q4_0 with q8_0 KV"* to state the
**KV quantization it was taken at** (q8_0 for both K and V) and add one sentence pointing at the
production-configuration measurement in
[`spark-runtime-phase2-completion.md`](spark-runtime-phase2-completion.md) §4.1.

**Do not delete the anchor and do not change `kv_cost.py`.** It remains a valid fixture for the cost
model's own arithmetic, and the design explicitly places per-model coefficients in the manifest, not
in code. `kv_cost.py` already carries a superseded-as-a-description-of-the-served-model note.

---

## C3 — The capacity figure derived from the anchor

### Conflicting document

Same document, §1 and §6.4:

> *"the KV pool grows from 55 GB to **64.5 GB available, 60 GB recommended** — roughly **72
> concurrent 32k sessions** against a 20–30 user target."*

### Measured evidence

A 32k session costs `32768 × 13440 + 125829120 = 566,231,040 B ≈ 0.566 GB`.

| Pool | Document | Measured |
|---|---|---|
| 60 GB | ~72 sessions | **~105 sessions** |
| 90 GB | — | **~158 sessions** |

### Impact

The document **understates** capacity by ~46 %. This is the safe direction — nobody was
over-committed — but the figure appears in the executive summary of the highest-authority document
and is quoted against the 20–30 user target, so it is load-bearing for sizing decisions.

Already corrected in `config/base.toml` during Phase 2 completion, which now reads
*"~105 concurrent 32k sessions (measured; was stated as ~72 from solved anchors)"*.

### Recommended edit

Update the session count in §1 and §6.4, citing the measured coefficients. **Leave the pool sizes
unchanged** — 112 / 6 / 60 GB are reviewed decisions; only the capacity they buy was mis-derived.

---

## C4 — The §8.3 geometry validation rule cannot express this deployment

### Conflicting document

Same document, [§8.3 Manifest validation additions](../architecture/spark-architecture-revision-2026-07-27.md#83-manifest-validation-additions):

> *"If `kv_element_bytes` and `iswa` are both present,
> `2 × global_layers × n_kv_heads × head_dim × kv_element_bytes` must equal `kv_bytes_per_token`.
> Catches a transcribed coefficient. Verified exact for the anchor: 20,480 × 17/16 = 21,760."*

### Measured evidence — two separate defects

**First: the rule is structurally incapable of expressing mixed K/V quantization.** The leading `2`
folds K and V into a single `kv_element_bytes`. Production runs q8_0 for K (`17/16` B/element) and
q4_0 for V (`9/16`). No single value represents both. The rule can only ever be satisfied by a
matched-pair configuration — which is why it verifies against the anchor and not against production.

**Second: the corrected form still fails.** Written honestly as
`global_layers × n_kv_heads × head_dim × (k_element_bytes + v_element_bytes)`, against the geometry
read from the GGUF on 2026-07-31:

```text
5 global × 2 kv heads × 512 × (17/16 + 9/16)  =   8,320 B/token
measured                                       =  13,440 B/token
pre-M5b manifest geometry predicted            =  16,640 B/token
```

The measurement sits **between two wrong answers and matches neither**, and
`13,440 / 1,664 = 8.077` "global-layer-equivalents" is not an integer under any value in the GGUF.

### Impact

Implemented as specified, **§8.3 would refuse the shipped, hardware-verified manifest.** It has never
fired because `kv_element_bytes` — its own input — does not exist in `manifest.py` ([C7](#c7-note),
below), so the defect has been latent since the rule was written.

More seriously: until the residual is explained, **no KV coefficient for any future model may be
computed on paper.** It must be weighed. That is the M5b lesson, and this is the concrete reason it
generalises.

### Recommended edit

1. Replace the formula with the **two-type** form so it can express `-ctk` ≠ `-ctv`.
2. Restate the verification example, keeping the anchor's `20,480 × 17/16 = 21,760` and labelling it
   *matched-pair q8_0*.
3. **Downgrade the rule from a refusal to a recorded warning**, with a stated condition for
   promoting it back: the residual between predicted and declared must be explained first.
4. Add an open question for the residual, with the experiment that would close it — sweep `-c` at
   fixed `-np` across **matched** quantization pairs (q8_0/q8_0, q4_0/q4_0, f16/f16). Matched pairs
   make `kv_element_bytes` unambiguous, and the residual's behaviour across them says whether the
   unmodelled term is per-element, per-layer, or per-context-token.

!!! warning "A rule that would reject a hardware-verified manifest must not ship as a refusal"
    This is the one item in this proposal where implementing the document as written would cause a
    regression. It is recorded here rather than worked around in code.

---

## C5 — GPU OS specifies an inference engine the runtime does not use {#c5}

!!! note "Reported as a documentation inconsistency. No code change is proposed"
    Per the standing instruction: the completed Phase 2 runtime is frozen, and implementation follows
    it unless the architecture revision explicitly supersedes it. **The architecture revision does
    not mention llama.cpp or vLLM by name in a superseding clause**, so this is left as a
    documentation issue for a reviewer.

### Conflicting documents

| Document | What it specifies |
|---|---|
| [`spark-gpu-os.md`](../architecture/spark-gpu-os.md) §3.2 | PagedAttention, block tables, a paged allocator |
| `spark-gpu-os.md` §5 | Continuous batching over paged blocks |
| `spark-gpu-os.md` §20 P2 | *"GRM + KV Manager with **paged allocation**; elastic pool"* |
| [`implementation-feasibility-review`](../architecture/implementation-feasibility-review-2026-07-26.md) B7 | vLLM `sleep_mode` does not work on unified memory |
| feasibility review, final verdict | *"If vLLM does not build on GB10, the serving layer changes to llama.cpp — which … lacks PagedAttention and would materially change the KV and batching design"* |

### What was implemented

[`spark-m0-engine-selection.md`](spark-m0-engine-selection.md) §8 selected **llama.cpp**.
[`spark-phase2-baseline-2026-07-29.md`](../architecture/spark-phase2-baseline-2026-07-29.md) §1 records
the consequence explicitly:

> *"The consequence is honestly stated: **no paged KV**, the elastic-pool plans are rebuilt on a slot
> model."*

### Analysis

The feasibility review **anticipated this exact branch** and said it *"would materially change the KV
and batching design"*. The branch was taken. The material change was made in the runtime. **GPU OS §3
and §5 were never annotated.**

This is not a latent risk — it is an active one. GPU OS is authority 3, above the phase designs, so a
reader following the authority order will read §3.2 as current and conclude that paged KV is
required.

### Impact

| Consequence | Detail |
|---|---|
| GPU OS §20 P2 is unbuildable as written | Which makes the sequence after it unorderable — see the [sequence conflict report](spark-phase3-sequence-conflict-2026-07-31.md#4-why-the-mechanical-answer-is-not-safe-to-adopt-unreviewed) |
| B7 is moot | vLLM `sleep_mode` cannot apply to an engine that is not vLLM |
| B8 is satisfied differently | *"Unload does not return memory"* is handled by process-granularity residency, not by paged reclamation |
| **No page-level preemption exists** | A long generation cannot be evicted mid-flight. Fairness must therefore be enforced at **admission** — which is what makes B10's prefill token bucket load-bearing rather than optional |

### Recommended edit

Add a **superseded-for-engine banner** at the head of GPU OS §3.2, §5 and §20 P2, pointing at the
Phase 2 baseline §1 and naming the slot model. Annotate B7 in the feasibility review as *moot under
the selected engine*.

**Do not rewrite §3, §5 or §20.** The rest of GPU OS — ownership tables §14, the two-level scheduler
§6, multi-tenancy §8, MCP §9, retrieval §13 — is engine-independent and remains authoritative. A
banner preserves the record of what was designed and why it changed; a rewrite destroys it.

---

## C7 note — the input to C4's rule does not exist {#c7-note}

Not a documentation conflict but the reason C4 stayed latent, recorded so the two are not fixed
independently.

[§8.1](../architecture/spark-architecture-revision-2026-07-27.md#81-the-additive-fields) approves four
additive manifest fields. **None exists in `src/spark/models/manifest.py`:**

| Field | §8.1 purpose | Present? |
|---|---|---|
| `metadata.family` | Eval-gating and incident scoping | ❌ |
| `runtime.tokenizer` | Desktop and server agree on what a token is | ❌ |
| `resources.kv_element_bytes` | **The input to the §8.3 rule** | ❌ |
| `policy.max_batch_width` | The MoE latency lever (C4 in that document) | ❌ |

`RunnerStats.bandwidth_bytes_per_step` — the fifth recommendation, from that document's §15 point 3 —
**was** taken and is present.

**No edit proposed.** These are implementation gaps against an approved specification, not conflicts.
They belong to whichever sequence a reviewer adopts.

---

## D6 note — an unratified schema addition, disclosed

During M5b I added optional `local_n_kv_heads` and `local_head_dim` to the `ISWA` manifest section so
it could describe a model whose sliding and global layers differ in **both** kv-head count (8 vs 2)
and head dimension (256 vs 512). The prior block described a uniform 62-layer, 8-head, 128-dim model
against a 30-layer artefact — a model that does not exist.

**These fields are not in §8.1.** My reading is that §8.2's *"no optional KV terms"* scopes
`kv_bytes_per_token` and `kv_seq_const_bytes`, which remain mandatory, and that geometry fields are a
different class. That reading has not been reviewed.

**Requires a ruling.** Ratify them into §8.1, or they revert — and if they revert, the shipped
manifest returns to describing a model that does not exist, so the revert needs its own answer.

---

## Summary of proposed edits

| # | Document | Section | Edit | Severity |
|---|---|---|---|---|
| C2 | architecture revision | §1 | State the anchor's KV quantization; cross-reference the production measurement | **HIGH** — drives admission sizing |
| C3 | architecture revision | §1, §6.4 | Correct ~72 → ~105 sessions; leave pool sizes | MEDIUM — understates, safe direction |
| C4 | architecture revision | §8.3 | Two-type formula; downgrade to warning; add the residual open question | **HIGH** — as written, would reject a verified manifest |
| C5 | GPU OS | §3.2, §5, §20 P2 | Superseded-for-engine banner; annotate B7 as moot | **HIGH** — authority 3 reads as current |
| C7 | — | — | None. Implementation gap, recorded | MEDIUM |
| D6 | architecture revision | §8.1 | Ratify or reject `local_n_kv_heads` / `local_head_dim` | MEDIUM — disclosure |

**No code change is proposed by any item.** C4 is the only one whose *implementation* would cause a
regression, and it is proposed as a documentation edit precisely so that it is not implemented as
written.

---

## Related

- [Phase 3 sequence conflict report](spark-phase3-sequence-conflict-2026-07-31.md) — the numbering question, unresolved
- [Phase 2 completion design §4.1](spark-runtime-phase2-completion.md) — the measurement, in full
- [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) — the accepted result
