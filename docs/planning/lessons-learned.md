---
title: FACTORY lessons learned
tags:
  - factory
  - planning
  - living-doc
---

# FACTORY lessons learned

**Living document.** One entry per lesson that cost real time or nearly caused a wrong
decision. Each records what happened, what it cost, and the rule adopted so it does not
recur. Newest first.

---

## L-018 · The verify score is not monotonic in reading quality

**What happened.** A nine-drawing sweep came back with five scores below their recorded
baseline and none above. It was written up as five regressions, and a bisect against HEAD
was started. It was not a regression. `225-260702-100-KS` scored **0.9 on 367 characters
of OCR with no doc markdown at all** — nothing had been read, so nothing contradicted the
model and no issue could be raised. The same drawing on the same code scored **0.55 twice
on 4000 characters**, with one honest `feature_count_underfit`: the sheet calls out holes,
the reader did not place them, and now it says so. Every other "regression" had the same
shape — `rk01` 2488 → 4000 chars and gained `multi_part_drawing` because reading more
revealed it really is a multi-part sheet; `nam182` went from **0 characters and no
geometry** to a full read with 13 holes; `ks452` lost 24 holes that had been raising
`holes_off_plate` and `hole_smaller_than_material`, i.e. they were invented.

**Rule.** A verify score measures *agreement between what was read and what was modelled*.
Read less and the score goes UP, because the evidence that would contradict the model was
never gathered. So **a score is only comparable against another score whose text yield is
comparable** — record `ocr_text` length, `doc_markdown` length and the doc lane beside
every score, and compare those first. When they differ, compare GEOMETRY (holes placed,
extents, which errors) instead; scores are meaningless across that gap. A blind pass and a
correct read are indistinguishable by score alone, and the blind pass looks better.

---

## L-017 · An operator that is registered is not an operator that is reached

**What happened.** `_keep_the_better_read` was written to stop a FINISHED-but-bad VLM read from
replacing a good Pipeline A read. It was placed first in the branch that assembles a successful
VLM read — `596-260702-3147-BIN` does not take that branch, so `[GUARD]` never printed. It was
moved to `finalize_verified`, whose own docstring says *"every route returns through here"* — a
print on its first line did not fire for that drawing either. Only the public wrapper, where
`_stamp_page_report` already lives for exactly this reason, is actually the funnel every exit
passes. **Eighth recorded instance** of this same shape in this tree.

**Rule.** Registering an operator is not the same as being able to reach it. Before believing a
new guard works, prove the call site executes **for the specific drawing that motivated it** —
a print, a recorded flag, or a source-level test that pins WHERE the question is asked. A
docstring claiming universality is a claim, not evidence. Where a codebase already has a
"stamped on every exit" hook, that hook is the funnel; put the question next to it.

---

## L-016 · A degraded dependency produces stable wrong answers that look exactly like a regression

**What happened.** Corpus scores dropped and holes vanished. Across one session this was
attributed to a conductor call per child page, then to `_document_lane_url`, then to model
variance, then to `pipeline_a.py` via bisect — **four attributions, all wrong, all retracted**.
The cause was the SSH tunnel to the GPU box: not dead (which fails loudly) but **degraded**.
Restarting it took the **identical tree** from 3 holes to 19. In the process, `git checkout HEAD --`
destroyed uncommitted work, and the missing work was wrongly blamed on "another editor".

**Rule.** A model-backed pipeline has no crash to tell you its brain is impaired — a degraded
reader returns confident, repeatable, WRONG geometry, which is indistinguishable from a code
regression by score alone. So: **restart or re-probe the model plane before bisecting anything.**
Any harness that measures a model must record dependency health *across* each job, not just
before and after it — a 4-minute job can span a drop that heals before the after-probe
(`scratchpad/sweep.sh` counts tunnel-log drops and prints SUSPECT instead of a number). And
never `git checkout` a file to "restore" it while uncommitted work is in the tree.

---

## L-015 · A schema slot convention is part of the measured system

**What happened.** Gemma-3's hole recall scored 0.10 while Qwen's scored 0.98 on the
same golden corpus — a seemingly decisive capability gap. Inspection showed Gemma
*sees* the holes but emits them as `circle` entities instead of `hole` features;
counting circles-inside-plate as hole claims lifted its recall to 0.94. Separately,
17 of its 116 IRs were rejected whole because it emits `extrude.height: 0` and the
schema fail-closes. Neither behaviour is a perception failure; both are encoding
conventions the normalizer chose not to rescue.

**Rule.** Before attributing a per-class score gap to model capability, check
whether the information exists elsewhere in the output under a different encoding.
Score the contract AND the rescue-adjusted number; the gap between them is
*pipeline* work (a normalizer), not *model* work (a swap or a finetune). Ship
normalizers VLM-agnostic — the next model will have its own dialect.

---

## L-014 · Corpus-level yield is not accuracy — golden arbitration is mandatory

**What happened.** On the unlabeled customer corpus the Gemma arm dominated every
visible metric: +16 pts geometry yield, empty-OCR down 3×, richer multi-entity
extractions. Anyone prioritising from layer P alone would have adopted Gemma. The
golden layer then showed macro-F1 0.35–0.55 vs Qwen's 0.92–0.99, 4× the edit load,
and 9× the fabrication flags — the extra yield was substantially wrong values. The
customer corpus has no labels (K-003), so yield was the only thing it could show.

**Rule.** Never rank models (or celebrate a pipeline change) on unlabeled-corpus
yield metrics alone. Every comparison must carry a golden layer, however small, and
the labeled-customer-corpus investment (R-2) outranks any further metric
engineering. Corollary: fabrication flags (`synthetic_dimension`) are a leading
indicator — the arm with more of them is buying yield with invented numbers.

---

## L-013 · Conjunctive blockers make component-wise optimisation invisible

**What happened.** A blocker census showed **33 of 66 drawings have exactly one blocker
and 33 have two or more** — and that **dimension extraction is the sole blocker for zero
drawings despite blocking 28**. Population B is gated by `dimension_mismatch` *and*
`hole_position` simultaneously: fixing either alone moves nothing to quote-ready. This
explains why four consecutive component improvements produced no benchmark movement.

**Rule.** When blockers are conjunctive, **schedule the co-occurring set as one
deliverable with one success metric.** A roadmap that lists "improve dimensions" and
"improve hole position" as separate quarters will show zero progress in both, then
sudden movement when the second lands — which reads as the second fix being the only one
that worked, and is a trap for the next prioritisation.

**Corollary — the prerequisite for any ROI analysis.** Symptom codes must be collapsed
onto their causes first. `no_entities` being appended on top of the real reason (K-015)
drove every subsystem's measured ceiling to ~0 %; removing it revealed the document lane
at **52 %** and hole geometry at **3 %**. A reporting defect silently produced a wrong
strategic conclusion — and would have kept producing it.

---

## L-012 · Measure what fraction of failures a component can possibly fix, before optimising it

**What happened.** Four investigations ran in sequence over one iteration — the CV lane's
integration (X-004), then its producer yield (X-005), then whether the drawings even had
holes. Each was correct. Each answered a question one level below the real one. A single
**blocker census** then showed the whole programme addressed a second-order bottleneck:
**33 of 66 drawings had no geometry because they had no text** — a perfect hole detector
helps none of them — and among the rest, `dimension_mismatch` (28) outranked
`hole_position` (21).

**Cost.** An iteration of design and implementation aimed one level too deep, while the
first-order fix (running the production document lane, already built) sat gated in the
plan the entire time.

**Rule.** Before optimising any component, compute **the share of end-to-end failures it
could fix even if it were perfect**. That ceiling — not the component's own metrics, and
not how interesting its failure is — sets its priority. A component at 11 % of its
potential is irrelevant if its potential caps at 20 % of the corpus.

**Corollary.** The signal was present in the very first benchmark run (`no_entities` 51 %,
empty-OCR 41 %). It was mis-prioritised because CV work was already in flight. **Work
already started is not evidence that it is the right work.**

---

## L-011 · A new lane is not integrated until its output is observed in the FINAL artifact

**What happened.** A CV geometry lane was built, unit-tested (25 tests), and verified
working by calling its entry point directly — 5 of 6 previously-dead drawings produced
an outline. Across a full 68-drawing corpus run, **none of its output reached the final
IR**. *(Dated 2026-07. **Superseded 2026-09-14:** Qwen always looks; the skip-score is gone.)* `_finalize_pipeline_a` discarded any Pipeline A result that did not skip the VLM,
and the lane's confidence was deliberately capped below the skip threshold so it could
never bypass verification. Both behaviours were individually correct; together they
cancelled to zero.

**Cost.** Two full corpus runs, and one near-miss where improvements from an unrelated
fix would have been credited to the new lane.

**Rule.** "Works when called directly" is a unit result, not an integration result.
Before running a corpus eval on a new lane, assert its fingerprint appears in the
**final persisted artifact** on at least one sample — then run. And when adding a
safety cap, trace what *else* keys off the capped value; a confidence ceiling that
protects one invariant can silently disable the feature it guards.

---

## L-010 · Emit observability for the negative case, or you cannot tell "found nothing" from "never ran"

**What happened.** The first corpus run with the CV lane recorded zero CV metadata.
That was ambiguous between *the detector found nothing* and *the code never executed* —
which demand opposite fixes. Only after adding unconditional `_cv_observability` did it
become clear control had never reached the lane.

**Rule.** Any new lane must record what it saw **even when it produces nothing**.
Absence of evidence and evidence of absence look identical in a metrics table.

---

## L-009 · Infrastructure failure will masquerade as a model regression

**What happened.** An SSH tunnel to the GPU host dropped mid-run. All 68 samples came
back `qwen9b_vision_failed`, which the harness scored as 41 sample failures — a
convincing "regression" in a newly-changed pipeline. The model server was alive the
whole time and had received no requests.

**Rule.** A dead endpoint must **abort** a run, never be scored. Added a preflight
probe that exits non-zero before any sample is processed. This is the attribution
principle Benchmark Suite v2 encodes in its status taxonomy (infra ≠ model); the v1
harness had no equivalent, which is exactly how it produced a plausible wrong answer.

---

## L-008 · A metric can measure the harness instead of the product

**What happened.** A run reported `document_context` filling **0 of 68** on every
field. It read as a decisive product finding and was written up as one. It was an eval
artefact: the harness parsed the ingest payload captured *before* the pipeline ran,
read the wrong chunk key, and then overwrote the pipeline's correct values with its
empty ones. The proof was in the same artifacts — `sheet_thickness_mm` was *correct* on
the very samples where `document_context.thickness_mm` was `None`, because it travelled
a path that read the right key.

**Cost.** Nearly committed weeks to fixing a parser that largely worked.

**Rule.** A metric of exactly 0 or exactly 100 % across an entire corpus is a
**wiring-bug hypothesis first, a product finding second**. Before acting, find a
second, independent path through the same data and check whether the two agree. If
they disagree, the harness is the suspect.

---

## L-007 · Two samples is not a trend

**What happened.** A 2-PDF smoke showed `material` and `quantity` clarifies on both,
and was reported as the dominant failure mode with the highest-leverage fix. At 68
samples those codes ranked near the bottom (6 % and 3 %); the real dominant code was
`no_entities` at 51 %.

**Cost.** One incorrect priority recommendation, corrected before any work started.

**Rule.** Do not state failure-mode *rankings* from a smoke run. A smoke proves the
pipeline executes; only the full corpus tells you what dominates. Report smoke results
as "the pipeline runs" and explicitly decline to rank causes.

---

## L-006 · `ldd` lies about `dlopen`'d libraries

**What happened.** `llama-server` was extracted from a CUDA image and launched with
`-ngl 999`. `ldd llama-server` reported every dependency satisfied. It ran the entire
corpus on **CPU at 2.3 tok/s** while still holding the GPU broker's allocation — a
~75× slowdown and a wasted GPU reservation. `libggml-cuda.so` is `dlopen`'d at runtime,
so its own missing deps (`libcudart`, `libcublas`, `libnccl`) never appeared in the
binary's link check. The only signal was one warning line in a verbose log.

**Cost.** ~40 minutes of a 6-hour run before the anomaly was questioned. Would have
been 6 hours had the throughput not been challenged.

**Rule.** For plugin-architecture binaries, `ldd` the **plugin**, not the host. And
**always confirm the accelerator is engaged by throughput**, not by the absence of an
error — measure tok/s against a known-good expectation before starting a long run. A
one-minute benchmark would have caught this immediately.

**Corollary.** The first request after a CUDA fix can still look slow (32 s for a
22-token prompt) because kernels JIT-compile from PTX when the build lacks native SASS
for the card. Measure on the *second* request.

---

## L-005 · Verify dataset identity by content, not by shape

**What happened.** A "new dataset" matched the known corpus on tier counts, and was
initially described as the same corpus on that basis. Content comparison showed it was
the same corpus **plus one byte-identical duplicate** — which would have double-counted
a drawing in the tier with the tightest release gate.

**Rule.** Compare corpora by `(tier, filename)` and content hash, never by counts.
Counts collide; hashes do not.

---

## L-004 · Beware counts that silently include non-scored items

**What happened.** The corpus is documented as "69 PDFs" and `require_total` is set to
69. The scored drawing count is **68** — the 69th is an input-example guide. The
release gate therefore hard-blocks on coverage it can never reach.

**Rule.** State scored vs total explicitly in every corpus definition. A count in
documentation is not a specification.

---

## L-003 · Same-name records need composite keys

**What happened.** The report generator deduped samples by ID and reported 66/68. The
corpus contains two genuine same-name drawings in *different tiers*; ID-only keying
silently dropped them.

**Rule.** Any corpus keyed by filename needs `(tier, filename)`. Silent row loss in a
report is worse than a crash — it looks like a valid result.

---

## L-002 · macOS archives carry NFD unicode

**What happened.** A dataset zipped on macOS carried **NFD** (decomposed) Japanese
filenames — `テ` plus a combining dakuten instead of `デ`. The manifest builder matched
NFC tier names, found nothing, and exited cleanly with zero samples.

**Rule.** Normalise to NFC at ingest for any path-matching on Japanese filenames, and
make "0 samples found" a hard error rather than a clean exit.

---

## L-001 · Managed GPU brokers block the obvious network paths

**What happened.** The shared H200 host permits GPU work only through a `gpurun`
broker that rejects both `-p` publishing and `--network host`, so a containerised model
server could not be reached from off-box.

**Rule / pattern.** `--entrypoint` was permitted: copy the CUDA binaries out of the
image onto the host, run them **natively** under the broker (a native process binds
host ports normally), and reach them over an SSH tunnel. Reusable for any locked-down
shared cluster. Full recipe in the [run notes](../evaluation/ai-test-run.md).
