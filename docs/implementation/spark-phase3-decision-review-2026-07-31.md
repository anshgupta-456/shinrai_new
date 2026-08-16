---
title: Phase 3 — architecture decision review (OAD-3 · OAD-6 · OAD-7 · OAD-9 · Appendix E)
description: The four open architectural decisions blocking the remaining Phase 3 milestones, plus one documentation error discovered during implementation. Each with background, options, consequences and a recommended ruling. No code changes; no ruling taken.
date: 2026-07-31
last_updated: 2026-07-31
---

# Phase 3 — architecture decision review

| Field | Value |
|---|---|
| Baseline | **Frozen at S3-M1 · S3-M2 · S3-M3 · S3-M4 · S3-M5 · S3-M6 · S3-M10** |
| Gates | 897 CPU passed · Phase 2 GPU 7/7 · `mypy` clean (108) · `ruff` 0 · format clean (199) · **10/10** import-linter |
| Decisions open | **0** — all ruled ([OAD closure](spark-phase3-oad-closure-2026-08-02.md)) |
| Documentation errors | ~~per-source signature claim~~ struck; Appendix E applied 2026-08-02 |
| Status | **Superseded.** OAD-6/7/9 ruled 2026-08-01; OAD-1…5, OAD-8 + Appendix E closed 2026-08-02 |

!!! success "Rulings taken 2026-08-02"
    This document originally **recommended**. Formal rulings and doc banners are in
    [spark-phase3-oad-closure-2026-08-02.md](spark-phase3-oad-closure-2026-08-02.md).
    Historical recommendation text below is retained.

!!! danger "Historical note — this document originally recommended only"
    Two of the four decisions (OAD-7, OAD-9) propose amendments to
    [Architecture Revision §8.1](../architecture/spark-architecture-revision-2026-07-27.md#81-the-additive-fields),
    which is the **highest-authority document in the corpus**. A lower document cannot amend it,
    and this is a lower document. Each recommendation names the edit that would be required and
    stops there. **Those amendments are now applied** (2026-08-02).

---

## 1. Executive summary

Six milestones are complete and one more (S3-M10) landed after the baseline was declared. What
remains is blocked less by engineering than by **four questions about what a manifest is allowed
to say**, and one correction to a claim this design made that the code cannot support.

Three findings shape every recommendation below.

**First: leaving a decision open is not free, and OAD-3 is the proof.** `resources.kv_element_bytes`
now exists in the schema with no consumer, because its only consumer — the §8.3 cross-check — is
blocked. That is precisely the *"declared control with no consumer"* defect the Architecture
Revision §15 calls the most valuable observation in the whole review, and Phase 3 exists largely
to close instances of it. Blocking OAD-3 indefinitely creates a new one.

**Second: two of the four decisions are the same decision.** OAD-7 (`resources.cost_model`) and
OAD-9 (residency classification) both ask whether a property of a model may be *declared* or must
be *inferred*. Ruling them separately risks approving one field and inferring the other, which
would leave the manifest describing half of what the runtime needs. They should be ruled together
as one §8.1 amendment.

**Third: the pattern behind both documentation errors is the same, and it is mine.** The
S3-M11 metric and the per-source signature claim were both taken from a higher-authority document
and written into the design without checking them against the code that would implement them.
Authority order tells you which document wins a conflict; it does not tell you that a statement is
implementable. Both errors were caught by implementation, which is the expensive place to catch
them.

**Net effect of adopting all recommendations:** S3-M7 unblocks immediately (subject to weights),
S3-M8 and S3-M12 unblock behind it, and the manifest gains two fields rather than the runtime
gaining two branches.

---

## 2. OAD review

### OAD-3 — The §8.3 geometry cross-check

| | |
|---|---|
| **Decision ID** | OAD-3 |
| **Question** | Should the manifest geometry cross-check remain blocked, ship as a warning, or be removed? |

#### Background

Architecture Revision §3.6 finding **C1** observed that the `iswa` geometry block *"cannot perform
the check it exists for"*: the block declares layer geometry so that *"there is no way to
distinguish a transcription error from a genuinely different model"*, but the KV coefficient is
only recomputable if the element size is known. C1 proposed adding `kv_element_bytes` and §8.3
specified the rule that would consume it.

#### Architecture reference

[Arch Rev §8.3](../architecture/spark-architecture-revision-2026-07-27.md#83-manifest-validation-additions),
verbatim:

> *"If `kv_element_bytes` and `iswa` are both present,
> `2 × global_layers × n_kv_heads × head_dim × kv_element_bytes` must equal `kv_bytes_per_token`.
> Catches a transcribed coefficient. Verified exact for the anchor: 20,480 × 17/16 = 21,760."*

Supporting: §3.6 C1 · [Phase 2 completion §4.1](spark-runtime-phase2-completion.md) (the measurement).

#### Why it cannot currently be implemented

Two independent defects, and the second is the one that matters.

**(a) The rule cannot express this deployment.** The leading `2` folds K and V into a single
`kv_element_bytes`. Production runs `-ctk q8_0 -ctv q4_0` — *different types* — which no single
value represents. The anchor satisfies the rule only because it was measured at q8_0 for **both**,
which is not the served configuration. This defect alone is repairable: the honest form is
`global_layers × n_kv_heads × head_dim × (k_element_bytes + v_element_bytes)`.

**(b) Repaired, the rule still fails against the artefact.** Using the geometry read from the GGUF
on 2026-07-31:

```text
5 global × 2 kv heads × 512 × (17/16 + 9/16)  =   8,320 B/token   ← corrected formula
measured on the H200                           =  13,440 B/token
pre-M5b manifest geometry predicted            =  16,640 B/token
```

The measurement sits between two wrong answers and matches neither, and
`13,440 / 1,664 = 8.077` "global-layer-equivalents" is not an integer under any value in the GGUF.
There is an allocation in the unified KV cache that this arithmetic does not model.

**Therefore: implemented as specified — or even as corrected — the rule refuses the shipped,
hardware-verified manifest.** It is the only action in Phase 3 that causes a regression by
following the document faithfully.

#### Implementation impact

Low in code, high in consequence. The check is perhaps twenty lines in `manifest.py`. Whether it
*refuses* or *records* is the entire decision.

#### Current implementation

`resources.kv_element_bytes: PositiveFloat | None = None` exists in `manifest.py`, parses,
round-trips and is covered by tests. **The cross-check is not implemented**, with a comment naming
OAD-3 and the 8,320-versus-13,440 residual. The field currently has **no consumer**.

#### Conflicting documentation

| Document | Says | Reality |
|---|---|---|
| Arch Rev §8.3 (authority 1) | The rule "must equal" — a refusal | Would refuse a verified manifest |
| Arch Rev §3.6 C1 (authority 1) | Cites the anchor as exact proof | True at q8_0/q8_0; not the served config |
| Phase 2 completion §4.1 (authority 5) | Records the residual as OPEN | Contradicts §8.3's premise |

#### Options considered

| # | Option | Advantages | Disadvantages |
|---|---|---|---|
| **A** | **Remain blocked** | No risk of a wrong refusal; no schema churn | `kv_element_bytes` stays a **declared field with no consumer** — the exact defect Phase 3 exists to close. Indefinite, with no condition for ending |
| **B** | **Warning only**, with a stated promotion condition | The field gains a consumer; a transcription error becomes visible; the residual becomes observable on every load rather than only when someone re-measures; reversible | A warning nobody reads is close to no check; requires discipline to promote later |
| **C** | **Remove** the rule and the field | Smallest surface; no misleading half-check | Discards C1's rationale entirely — the geometry block returns to being unable to perform the check it exists for; loses the only mechanism that would catch a mistyped coefficient |

#### Recommended resolution — **Option B, warning only**

With three conditions, so it does not become a permanent half-measure:

1. Implement the **two-type** formula (`k_element_bytes + v_element_bytes`), which requires
   `kv_element_bytes` to become a pair or gain a sibling. The single-value form is unimplementable
   and should be struck from §8.3 rather than carried.
2. **Log the residual on every load**, not merely a pass/fail. The residual is currently a number
   in a document; making it a per-load observation is what turns "we should investigate this" into
   something an operator sees.
3. **State the promotion condition explicitly**: the rule becomes a refusal when the residual is
   explained. The experiment that would explain it — sweep `-c` at fixed `-np` across *matched*
   quantization pairs (q8_0/q8_0, q4_0/q4_0, f16/f16), which makes `kv_element_bytes` unambiguous
   and reveals whether the unmodelled term is per-element, per-layer or per-context-token.

**Rejecting A** because an open decision has now produced its own instance of the defect the phase
is closing. **Rejecting C** because the residual is a real unknown about the serving stack, and
removing the check removes the only thing that would ever surface it.

| | |
|---|---|
| **Migration impact** | None for existing manifests — the field is optional and the check does not refuse |
| **Risk** | **LOW** as recommended. **HIGH** if A is chosen and later forgotten, or if the rule is ever promoted to a refusal before the residual is explained |
| **Affected milestones** | None blocked. S3-M2 is complete without it; this is an amendment to a finished milestone |
| **Tests affected** | New: two-type arithmetic; residual recorded; shipped manifest still loads. **Regression: the M5b hardware gate must stay at 0 % drift** |
| **Documentation updates** | Arch Rev §8.3 — replace the formula, downgrade to a warning, add the promotion condition and the matched-pair experiment |

---

### OAD-6 — Which non-LLM `ExecuteKind` goes first

| | |
|---|---|
| **Decision ID** | OAD-6 |
| **Question** | Which `ExecuteKind` member gets the first producer in S3-M7? |

#### Background

`ExecuteKind` was frozen in Phase 1 with five members. One has a producer. This is a sequencing
decision, not a conflict — no document disagrees with any other. It blocks S3-M7 only because
S3-M7 cannot begin without it.

#### Architecture reference

`spark/interfaces/runner.py` (frozen ABI) · [GPU OS §13.1](../architecture/spark-gpu-os.md#131-where-the-ownership-line-falls)
(ownership) · [Stateless §6.1–6.5](../architecture/spark-stateless-compute.md#6-new-stateless-services-to-build)
(the service catalogue) · Phase 1 §"Phase 4+" (non-LLM runners as a named seam).

#### Every `ExecuteKind` currently defined

| Member | Producers | Matching `Modality` | Ownership per GPU OS §13.1 | Cost shape |
|---|---|---|---|---|
| `GENERATE` | 2 (`routes/generate.py`, conformance) | `TEXT`, `VISION` | Spark | Two-term KV |
| `EMBED` | **none** | **`EMBEDDING`** ✅ | **Spark** — *"Embedding generation → Spark"* | Batch working set |
| `RERANK` | **none** | **`RERANK`** ✅ | **Spark** — *"Reranking → Spark, GPU cross-encoder"* | Batch working set |
| `TRANSCRIBE` | **none** | `AUDIO` (shared with the genius) | Not addressed by §13.1 | Per-item, longer-lived |
| `OCR` | **none** | `VISION` (shared with the genius) | Not addressed by §13.1 | Per-item, longer-lived |

#### Recommendation — **`EMBED` first, `RERANK` second**

Justified strictly from the architecture, in descending strength:

1. **`EMBED` and `RERANK` are the only two kinds with a dedicated `Modality` member.**
   `Modality.EMBEDDING` and `Modality.RERANK` exist and are unreachable. `TRANSCRIBE` and `OCR`
   would have to route on `AUDIO`/`VISION`, which the genius **also declares** — so the first
   non-LLM kind would arrive needing a routing distinction the frozen vocabulary does not make.
   That is a second problem wearing the first one's clothes.

2. **GPU OS §13.1 assigns embedding and reranking to Spark by name.** Transcription and OCR are
   not in that ownership table at all. Building a kind whose server-side ownership is unstated
   means deciding it in a milestone, which is how architecture gets made by implementation.

3. **The cost model built in S3-M6 is exactly theirs.** `BatchWorkingSetCostModel` charges its
   constant once per request because the working set lives for one request. Embedding and
   reranking are that shape; transcription and OCR hold per-item state materially longer, and
   pricing them would be an unmeasured extrapolation — against AP-5.

4. **They do not compound OAD-9.** The residency classifier is exact for embed and rerank and
   explicitly questionable for transcription and OCR. Choosing either of the latter first would
   make S3-M7 depend on two open decisions instead of one.

5. **The artefacts exist and their behaviour is known.** Stateless §6.1 lists both as *(exists)*;
   bge-m3 and bge-reranker-v2-m3 run in production today. S3-M7 should be the milestone that
   proves the plane is general, not the milestone that also discovers how a new model behaves.

**Reserve `TRANSCRIBE` or `OCR` for the S3-M12 exit gate**, which requires a kind neither S3-M7
nor S3-M8 used — and note that by then OAD-9 will have been ruled, which is what makes the harder
kind tractable.

#### Why S3-M8 must remain independent

Not a preference. It is the milestone's only content.

S3-M7 proves a generalisation is **possible**. S3-M8 proves it is **real**, and it does so by one
mechanism: being built after S3-M7 was declared general, and requiring **zero diff outside
`/models` and its own transport**. That assertion is measurable only against a boundary drawn
*before* the second kind exists.

Merged, three things are lost at once:

- **The boundary.** A single milestone that adds two kinds cannot distinguish "the plane was
  general" from "the plane was made general for these two".
- **The independent observer.** Whoever writes the second kind already knows where the first one
  leaked, and will route around the leak instead of reporting it.
- **The falsifiability.** Phase 2 objective **O-5** is phrased as a second instance for the same
  reason: *"a second model family is a manifest drop"*. A claim asserted once is a claim; asserted
  twice by separate work it is a property.

If S3-M8 requires any change outside `/models` and its transport, **S3-M7 leaked model-specific
knowledge and both are wrong** — which is a finding that only exists if they are separate.

| | |
|---|---|
| **Implementation impact** | None architecturally; identical design for any choice |
| **Current implementation** | `ExecuteKind.EMBED/RERANK/TRANSCRIBE/OCR` constructed nowhere; `Modality.EMBEDDING/RERANK` unreachable |
| **Conflicting documentation** | None. This is an unmade decision, not a conflict |
| **Migration impact** | None |
| **Risk** | **LOW.** The main risk is deferring it further — S3-M7, S3-M8 and S3-M12 all wait on one line |
| **Affected milestones** | **S3-M7 (blocking)**, S3-M8, S3-M12 |
| **Tests affected** | New conformance profile per kind, **additive to the existing 19, never substituted** |
| **Documentation updates** | Record the ruling in the Phase 3 design §S3-M7 and Appendix D OAD-6 |

---

### OAD-7 — `resources.cost_model`

| | |
|---|---|
| **Decision ID** | OAD-7 |
| **Question** | Should `resources.cost_model` become an approved manifest field, or should the implementation change instead? |

#### Background

S3-M6 required the budget authority to price work that holds no KV cache. The two-term model
charges its constant **once per sequence** — correct for attention, where the constant is a
sliding window held for a conversation. A batch of 512 passages holds one working set for one
request; charging a per-sequence constant reserves it 512 times, which against the measured
120 MiB constant is ~60 GB reserved for a model that will use a fraction, and admission would
refuse traffic the device could serve.

Something must tell the runtime which arithmetic applies.

#### Architecture reference

[§8.1](../architecture/spark-architecture-revision-2026-07-27.md#81-the-additive-fields) approves
four additive fields; this is not among them. [§8.2](../architecture/spark-architecture-revision-2026-07-27.md#82-what-must-not-be-added):

> *"**No field the scheduler branches on by value.** … **No optional KV terms.** Both remain
> mandatory."*

#### Implementation impact

Already implemented, which is why this needs ruling rather than deferring. `resources.cost_model:
CostModelKind | None` is in the schema, resolved by `resolve_cost_model` through a registry.

#### Current implementation

`spark/memory/cost.py` — closed `CostModelKind` enum, registry, `BatchWorkingSetCostModel`.
`kv_cost.py` **unchanged**; the M5b hardware gate holds at 0 % drift. `None` resolves to the
two-term model, so every pre-existing manifest keeps its exact pricing, and the default is the
**conservative** direction: a model that should have been priced as a batch is over-reserved
rather than under-reserved.

#### Conflicting documentation

§8.2 forbids a field the scheduler branches on **by value**. The field is resolved by **registry
lookup**, which is the mechanism `runtime.runner` (`RunnerKind`) already uses and which §8.1
blesses by precedent. Whether lookup counts as "branching on by value" is exactly the ambiguity
requiring a ruling.

#### Options considered

| # | Option | Advantages | Disadvantages |
|---|---|---|---|
| **A** | **Approve the field in §8.1** | Honest — the manifest states what the model is; resolved by lookup, same as `runner_kind`; already implemented and tested; fails closed on an unknown value | Amends the highest-authority document; a fifth additive field |
| **B** | **Infer from `runner_kind`** | No new field | A runner kind does not determine cost shape — `llamacpp` serves both a generative model and an embedding model. And inference **is** a branch on a manifest value, which §8.2 forbids outright. Trades an approved field for a forbidden branch |
| **C** | **Infer from declared modalities** | No new field | Same objection, plus it is wrong: an embedding model declares `TEXT` (it consumes text) as well as `EMBEDDING`. This is the identical mistake the residency classifier made and S3-M1 had to fix |
| **D** | **One cost model; differ only by coefficients** | Smallest schema | **Does not work.** The difference is *where the constant lands*, not its magnitude. A per-request constant cannot be expressed as a per-sequence constant of any value, because the discrepancy scales with batch size. Folding it into the linear term fails for the same reason |
| **E** | **Move the choice to the runner** | Keeps the manifest unchanged | Admission prices **before** dispatch, and for capacity reporting before a runner may exist. The information is needed earlier than the runner can supply it |

#### Recommended resolution — **Option A, approve the field**

The decisive argument is that **B and C are worse than the thing they avoid**. §8.2's prohibition
exists to prevent the runtime branching on model identity. Options B and C do exactly that, in
source, where it is invisible to review — while A puts a declaration in the document whose purpose
is to carry declarations, resolved by the same lookup mechanism §8.1 already accepts.

D and E fail on facts rather than on judgement: D because the shapes genuinely differ, E because
the information is needed before the runner exists.

**Recommended §8.1 wording additions:** the field is optional; `None` means the attention default;
it is resolved by **registry lookup, never by a branch on its value**; and an architecture test
asserts no module compares it. That last clause is what makes approval consistent with §8.2
rather than an exception to it.

| | |
|---|---|
| **Migration impact** | **None.** Optional, conservative default, existing manifests unchanged and their pricing byte-identical |
| **Risk** | **MEDIUM if rejected** — the implementation would revert to B or C, reintroducing a forbidden branch, and S3-M6 would need rework. **LOW if approved** |
| **Affected milestones** | S3-M6 (complete, would need rework if rejected) · **S3-M7 depends on it** — an embedding runner cannot be priced without it |
| **Tests affected** | Existing: 10 in `test_memory_cost.py`. New if approved: an architecture test asserting no value-branch on `cost_model` |
| **Documentation updates** | Arch Rev §8.1 — add as a fifth approved field with the lookup clause; §8.2 — note that registry-resolved fields are not "branched on by value" |

---

### OAD-9 — Residency classification

| | |
|---|---|
| **Decision ID** | OAD-9 |
| **Question** | Should residency class remain inferred, or become explicit manifest data? |

#### Background

`max_llm_residents = 1` implements feasibility review **B1**: the single-engine topology that lets
the budget authority own the memory it accounts for. Enforcing it requires deciding, per model,
whether it counts against that cap.

The first implementation used `manifest.supports(Modality.TEXT)`. The genius declares
`[text, vision]`, so it classified correctly and every test passed — **and an embedding model
consumes text and would declare it too**, so S3-M7 would have failed with
`max_llm_residents_exceeded` on a model holding no KV at all. The failure would have surfaced
three milestones from its cause. S3-M1 replaced it with `Feature.CHAT`.

#### Architecture reference

[Feasibility B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) ·
[Arch Rev §7 / §15.5](../architecture/spark-architecture-revision-2026-07-27.md#7-updated-residency-policy)
(`max_llm_residents = 1` as a configuration invariant) · §8.1 (approves no residency-class field).

#### Implementation impact

`is_llm_resident` is consulted on every enable. A misclassification is either a refused model
that should have loaded, or an admitted second LLM that breaks B1 — a **memory-safety** control.

#### Current implementation

`spark/models/residency_policy.py`: `Feature.CHAT in manifest.capabilities.features`. Exact for
every kind Phase 3 builds. Documented as questionable for a future transcription or OCR model,
which generates but holds no conversational KV.

#### Conflicting documentation

None directly. The gap is that §8.1 approves no field for it, so the implementation had to infer,
and the inference reads a **routing** declaration to enforce a **memory** cap.

#### Options considered

| # | Option | Advantages | Disadvantages |
|---|---|---|---|
| **A** | **Remain inferred from `Feature.CHAT`** | No schema change; correct today; already tested | Couples a memory-safety cap to a routing declaration — a model that stops advertising chat **silently changes residency class**. Fails on `TRANSCRIBE`/`OCR`, which S3-M12's gate requires. Ambiguous for a completion-only model that does not advertise chat |
| **B** | **Explicit `policy.residency_class`**, optional, default `llm` | Honest; a policy concern in the policy section; fails closed (unclassified counts against the strict cap, so it is refused rather than over-admitted); preserves every existing manifest; unambiguous for every future kind | A sixth additive field; a second §8.1 amendment |
| **C** | **Derive from `resources.cost_model`** | One field serving two purposes; principled — a per-request constant *means* no conversational state | Couples a memory-safety cap to a **pricing** field: one typo produces two failures, mispricing *and* misclassification. Puts a `resources` field in charge of a `policy` decision |

#### Recommended resolution — **Option B, explicit `policy.residency_class`**

Optional, values `llm | auxiliary`, defaulting to **`llm`**.

The default direction is the load-bearing part. An unclassified model counts against the cap of
one, so a forgotten declaration produces a **refusal** (`max_llm_residents_exceeded`, discoverable
and loud) rather than a second LLM admitted onto a device sized for one. That is fail-closed in
the sense AP-3 means it, and it preserves the genius's current behaviour exactly.

**Rejecting A** because it is correct only by coincidence of the kinds built so far, and because
inferring a memory-safety control from a routing feature is the exact coupling that broke the
first implementation — the same class of error, one layer along.

**Rejecting C** despite its elegance. The coupling is real and principled, but it raises the
stakes of `cost_model` from "prices wrongly" to "prices wrongly *and* breaks B1", and it puts a
`resources` field in charge of a `policy` decision. Worth revisiting only if §8.1 amendments prove
expensive enough to be worth economising on.

!!! note "Rule OAD-7 and OAD-9 together"
    Both ask whether a property may be declared or must be inferred, and both require an §8.1
    amendment. Ruling them separately risks approving `cost_model` while leaving residency
    inferred, which would leave the manifest describing half of what the runtime needs — and the
    inferred half is the one enforcing a memory-safety invariant.

| | |
|---|---|
| **Migration impact** | **None.** Optional, conservative default, existing manifests unchanged |
| **Risk** | **MEDIUM if A is kept** — S3-M12's gate requires a third kind, and `TRANSCRIBE`/`OCR` are exactly where the inference is documented as unreliable. **LOW if B is approved** |
| **Affected milestones** | S3-M1 (complete; classifier would be replaced) · S3-M7, S3-M8 (correct either way) · **S3-M12 (the gate needs a kind where inference is unreliable)** |
| **Tests affected** | Existing: 5 classification tests in `test_residency_policy.py`, which would assert the declared field instead of the inferred feature. The regression test named for the `supports(TEXT)` defect **must be kept** |
| **Documentation updates** | Arch Rev §8.1 — add as a sixth approved field; §7.1 — state that residency class is declared, not inferred |

---

### Appendix E — the per-source signature-verification claim

| | |
|---|---|
| **Item** | Documentation error, discovered during S3-M10 |
| **Question** | Is the statement incorrect, why did it become incorrect, and what should replace it? |

#### The statement

[Phase 3 design §S3-M10, Design row](spark-runtime-phase3-design.md#s3-m10--oci-plugin-source):

> *"Signature verification differs by source — cosign for OCI, minisign for filesystem — with
> **identical refusal semantics** (AP-3)."*

Also reflected in that milestone's `Tests required` row: *"unit: signature refusal **per source**"*.

#### Is it incorrect? **Yes — the load-bearing half of it is.**

| Clause | Verdict |
|---|---|
| *"Signature verification differs by source"* | **Incorrect, and architecturally impossible** |
| *"cosign for OCI, minisign for filesystem"* | **Incorrect as stated** — but a cosign verifier is a legitimate future addition, selected differently than this implies |
| *"with identical refusal semantics"* | **Correct, and stronger than claimed** — not merely identical, but the same code |

`PluginSource` is specified in `interfaces/plugin.py` as *"Enumerates candidates and hands back raw
bytes. **Interprets nothing.**"* `PluginRegistry` takes its `SignatureVerifier` as a **separate
collaborator**, constructed independently of the source. A source therefore cannot verify anything
even if it wanted to, and both sources are verified by the same validator over the same bytes.

The design's claim implied work that had to be done to make refusal semantics match. **No such work
existed.** They match by construction, and S3-M10 wrote a cross-source contract suite to
demonstrate it rather than to achieve it.

#### Why it became incorrect

Three causes, worth separating because only one is a documentation problem.

1. **A true statement from a higher-authority document was carried into a context that changed its
   meaning.** Phase 2 design §21 says *"OCI plugin pull **with cosign** (Phase 5)"*. That is
   correct — cosign is the OCI-native signing convention. The design turned it into "verification
   differs *by source*", which does not follow.

2. **The design was written against documents, not against the collaborator structure.** Reading
   `PluginRegistry.__init__` would have shown the verifier as an independent parameter. This is the
   same error as the S3-M11 metric, where a gate was taken from GPU OS §20 P11 without noticing
   that `hostguard/auditor.py` had rejected that metric by name with a stated reason. **Authority
   order tells you which document wins a conflict; it does not tell you a statement is
   implementable.**

3. **The seam was real but unconsumed, which made the error harder to see.** `PluginRegistry`
   was annotated `source: FilesystemPluginSource` — so at the time the design was written, the
   codebase did not visibly support *any* second source, and a claim about per-source behaviour
   looked no less plausible than the alternative.

#### Exact replacement wording

**Replace** the Design row of §S3-M10:

> An `OciPluginSource` behind the existing protocol. The manifest schema and the five-method ABI
> are **identical under both sources**, per Phase 1 §Q3. Signature verification differs by source —
> cosign for OCI, minisign for filesystem — with **identical refusal semantics** (AP-3).

**With:**

> An `OciPluginSource` behind the existing protocol. The manifest schema and the five-method ABI
> are **identical under both sources**, per Phase 1 §Q3.
>
> **Signature verification does not differ by source, and cannot.** `PluginSource` *"interprets
> nothing"* and `PluginRegistry` takes its `SignatureVerifier` as a separate collaborator, so both
> sources are verified by the same validator over the same bytes. Refusal semantics are not merely
> identical across sources — they are the same code, and nothing has to be written to make that
> true (AP-3 holds by construction).
>
> A cosign verifier remains a legitimate future addition as a third `SignatureVerifier`
> implementation alongside `RefuseUnsigned` and `AcceptUnsigned`. It would be selected **per
> deployment, not per source**: a site configuring cosign would verify filesystem-delivered and
> OCI-delivered artifacts with it alike. Phase 2 design §21's *"OCI plugin pull with cosign"*
> refers to the signing convention an OCI artifact typically carries, not to a source-specific
> verification path.

**Replace** that milestone's `Tests required` row:

> unit: source resolution · unit: signature refusal **per source** · integration: identical enable
> path from both · architecture: import contracts unchanged

**With:**

> unit: source resolution and layout parsing · **contract: both sources against one parameterised
> suite** · integration: identical enable path, identical digest and identical signature refusal
> from both · architecture: the registry depends on the protocol, and only the composition root
> names a concrete source

| | |
|---|---|
| **Implementation impact** | **None.** The implementation is correct; the documentation described something else |
| **Migration impact** | None |
| **Risk** | **MEDIUM if uncorrected.** A future engineer implementing a cosign verifier would read this and build it into the OCI source, putting verification inside a component specified to interpret nothing — and that would be a real architectural regression justified by a design document |
| **Affected milestones** | S3-M10 (complete) |
| **Tests affected** | None. The contract suite added in S3-M10 already demonstrates the corrected statement |
| **Documentation updates** | Phase 3 design §S3-M10 Design and Tests rows; Appendix E gains a row for this correction |

---

## 3. Recommended rulings

| # | Decision | Recommendation | Confidence | Blocks |
|---|---|---|---|---|
| **OAD-3** | §8.3 cross-check | **Warning only**, two-type formula, residual logged, promotion condition stated | High | Nothing |
| **OAD-6** | First non-LLM kind | **`EMBED` first, `RERANK` second**; reserve `TRANSCRIBE`/`OCR` for S3-M12 | High | **S3-M7** |
| **OAD-7** | `resources.cost_model` | **Approve** in §8.1, with an explicit lookup-not-branch clause | High | **S3-M7** |
| **OAD-9** | Residency class | **Explicit `policy.residency_class`**, optional, default `llm` | Medium-high | **S3-M12** |
| **App. E** | Signature claim | **Correct the wording**; no code change | Certain | Nothing |

**Rule OAD-7 and OAD-9 together** as one §8.1 amendment. **OAD-6 is the cheapest ruling with the
largest unblocking effect** — one line, and S3-M7, S3-M8 and S3-M12 all depend on it.

---

## 4. Documentation corrections

| # | Document | Section | Correction | Severity |
|---|---|---|---|---|
| D-1 | Arch Rev | §8.3 | Two-type formula; refusal → recorded warning; promotion condition; matched-pair experiment | **HIGH** |
| D-2 | Arch Rev | §8.1 | Add `resources.cost_model` (5th) with lookup-not-branch clause | **HIGH** |
| D-3 | Arch Rev | §8.1 | Add `policy.residency_class` (6th), optional, default `llm` | **HIGH** |
| D-4 | Arch Rev | §8.2 | Clarify that registry-resolved fields are not "branched on by value" | MEDIUM |
| D-5 | Arch Rev | §7.1 | Residency class is declared, not inferred | MEDIUM |
| D-6 | Arch Rev | §1 | State the KV anchor's actual quantization (q8_0 for **both**) — carried from the earlier proposal | **HIGH** |
| D-7 | Arch Rev | §1, §6.4 | ~72 → **~105** concurrent 32k sessions | MEDIUM |
| D-8 | Phase 3 design | §S3-M10 | Replace the per-source signature claim — wording above | **MEDIUM** |
| D-9 | Phase 3 design | §S3-M11 | Rescope: the auditor exists; its gate cites a metric the codebase refused by name | MEDIUM |
| D-10 | Phase 3 design | Appendix A | Correct T-29/T-30/T-31 (*"runtime not"* — it is) and T-08 | MEDIUM |
| D-11 | GPU OS | §3.2, §5, §20 P2 | Superseded-for-engine banner (OAD-2) | **HIGH** |
| D-12 | Phase 3 design | Appendix D | Record every ruling from §3 above | MEDIUM |

D-6, D-7 and D-11 are carried from
[the earlier documentation-change proposal](spark-documentation-change-proposal-2026-07-31.md) and
remain unactioned.

---

## 5. Milestones unblocked by each ruling

| Ruling | Unblocks | Still blocked by |
|---|---|---|
| **OAD-6** | S3-M7 → S3-M8 → S3-M12 | Real embedding weights on the H200 |
| **OAD-7** | S3-M7 (pricing) | OAD-6 |
| **OAD-9** | S3-M12 (a third kind where inference is unreliable) | S3-M7, S3-M8 |
| **OAD-3** | Nothing — amends completed S3-M2 | — |
| **App. E** | Nothing — amends completed S3-M10 | — |

**OAD-6 + OAD-7 together fully unblock S3-M7 architecturally.** What remains is an artefact on a
box, not a decision.

---

## 6. Updated Phase 3 critical path

```mermaid
graph LR
    O6(["OAD-6 ruling"]) --> M7["S3-M7<br/>EMBED"]
    O7(["OAD-7 ruling"]) --> M7
    W(["embedding weights<br/>on the H200"]) --> M7
    M7 --> M8["S3-M8<br/>RERANK"]
    M8 --> M12["S3-M12<br/>metrics + exit gate"]
    O9(["OAD-9 ruling"]) --> M12
    M9["S3-M9<br/>hot-swap"] --> M12
    M7 --> M9
    M11["S3-M11<br/>rescope"] -.-> M12

    style O6 fill:#da3633,color:#fff
    style O7 fill:#da3633,color:#fff
    style O9 fill:#da3633,color:#fff
    style W fill:#bb8009,color:#fff
    style M12 fill:#8957e5,color:#fff
```

**Critical path:** `OAD-6 + OAD-7 → S3-M7 → S3-M8 → S3-M12`, with S3-M9 joining before the gate
and OAD-9 required before S3-M12 can choose its third kind.

**Off the path entirely:** OAD-3 and Appendix E amend completed milestones. S3-M11 is a rescope.

---

## 7. Updated implementation roadmap

!!! success "Revised 2026-08-01 — the original bottleneck has cleared"
    OAD-6, OAD-7 and OAD-9 were ruled and implemented. **S3-M7 is hardware-validated on the H200
    with `bge-m3` (11/11 GPU gates, including the five Phase 2 generation gates)**, and S3-M10 is
    complete. Eight of twelve milestones are done.

### 7.1 Done

| Item | Evidence |
|---|---|
| OAD-6, OAD-7, OAD-9 ruled | Implemented as `resources.cost_model`, `policy.residency_class` |
| **S3-M7** — `EMBED` | 11/11 GPU on H200; 45 tests. **Except the conformance profile** |
| **S3-M10** — OCI `PluginSource` | 45 tests; the §Q3 estimate held once the registry seam was fixed |
| ABI v1 → v2 | Additive; `Chunk` and GENERATE semantics unchanged |
| Dispatch registry | Scheduler resolves by lookup; no kind branch |

### 7.2 Next — in order

| # | Item | Type | Blocked by | Ready? |
|---|---|---|---|---|
| **1** | **S3-M7 conformance profile** | Code | — | **Yes — start here** |
| 2 | Rule **S3-M8's two questions** ([§7.3](#73-s3-m8-needs-two-rulings-before-code)) | Architecture | — | Awaiting review |
| 3 | Ratify §8.1: `cost_model`, `residency_class`, `RunnerKind.EMBEDDINGS` | Documentation | — | Awaiting review |
| 4 | Rule **OAD-3** and apply D-1 … D-12 | Documentation | — | Awaiting review |
| 5 | **S3-M11** — rescoped sidecar + CI | Code | D-9 | Yes, independent |
| 6 | **S3-M8** — `RERANK` | Code + hardware | 2, then `bge-reranker-v2-m3` | No |
| 7 | **S3-M9** — hot-swap | Hardware proof | — | Yes |
| 8 | **S3-M12** — metrics + exit gate | Code + hardware | all | No |

**Item 1 is the only thing needing neither a ruling nor hardware**, and it is the last piece of a
milestone otherwise finished. Items 2–4 are review, not work. Items 5 and 7 can run in parallel.

### 7.3 S3-M8 needs two rulings before code

**Do not stage `bge-reranker-v2-m3` yet — the weights are not the blocker.** A reranker is a
cross-encoder, and two things follow that S3-M7's pattern does not cover:

| Question | Why it is a ruling |
|---|---|
| **What does `RERANK` return?** | A cross-encoder produces *scores*, not vectors. `EmbeddingResult` cannot carry them, so this needs a third result type and a third additive ABI method — the evolution ABI v2 established, but a decision |
| **How does a query reach the runner with its passages?** | `ExecuteRequest.prompt` is one string. S3-M7 made one request = one text and let the scheduler batch; rerank cannot, because the query and its passages must arrive **together** to be scored against each other |

Both are the shape of blocker S3-M7 hit three times — `Chunk`, warm-up, and dispatch. Naming them
now is cheaper than discovering them mid-milestone for a fourth time.

### 7.4 Measurement debt, carried

The embedding manifest's `kv_bytes_per_token: 512` and `kv_seq_const_bytes: 33554432` are
**placeholders**. The hardware gate proves they are not dangerously *low* — the safety direction —
but not that they are right. Measuring them needs a sweep of the kind
`scripts/measure_kv_coefficients.sh` performed for the genius. Recorded so it is a known debt
rather than an assumption nobody re-examines.

---

## 8. Remaining hardware-only work

| Item | Needs | Why it cannot be done otherwise |
|---|---|---|
| S3-M7 acceptance | H200 + real embedding weights | Ledger-vs-device reconciliation within 5 % is a device measurement; the M5b bar |
| S3-M8 acceptance | H200 + real reranker weights | Same |
| S3-M9 | H200, live traffic | *"100 requests in flight across a swap, zero dropped, zero served by the wrong digest"* |
| S3-M12 exit gate | H200 + a third kind's weights | The gate's whole content is a real load on a real device |
| S3-M4 batch-width knee | H200 | The knee is a measurement; only the ledger's arithmetic is testable off-device |
| **Phase 2 carry-over: M0-b** | **DGX Spark** | arm64 `sm_121`, prefill TFLOPS, allocatable-vs-nominal, unified-memory coherence, swap |
| **Phase 2 carry-over: arm64 M7 image** | **DGX Spark** | Cross-compiling a CUDA target under emulation is not worth attempting |
| S3-M10 container path | An admin | `/etc/cdi/nvidia.yaml` — podman 4.9.3, not in sudoers. Unrelated to S3-M10's correctness |

**Everything else in Phase 3 is buildable without a device.**

---

## Related

- [Phase 3 design](spark-runtime-phase3-design.md) — Appendix D holds the OAD register
- [Phase 3 progress](spark-phase3-progress.md) — what is built and gated
- [Documentation change proposal](spark-documentation-change-proposal-2026-07-31.md) — D-6, D-7, D-11 in full
- [Architecture Revision](../architecture/spark-architecture-revision-2026-07-27.md) · [Feasibility Review](../architecture/implementation-feasibility-review-2026-07-26.md) · [GPU OS](../architecture/spark-gpu-os.md)
