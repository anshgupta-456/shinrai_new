---
title: Education improvement plan — 2026-08-28
tags:
  - education
  - planning
  - improvement
---

# EDUCATION — Improvement Plan (2026-08-28)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Status: **SOURCE COMPLETE 2026-08-29** (was PROPOSED 2026-08-28) — every §3–§5 item's source half
is built and locally gated; what remains is live measurement on a deployed SKU. See **§8** for the
item-by-item status table and the four remaining live runs.
Written from a source audit of the live tree (not from the registers alone — two register claims
were found stale against code and are corrected in §2; a third, §4.4's "standing reds", was found
stale in the opposite direction during the build and is corrected there).
Companions: `EDUCATION-COMPLETION-PLAN.md` (plan of record) · `education-eval-report-2026-08-26.md` ·
`education-known-issues.md` · `education-tech-debt.md` ·
`projects/shinrai/factory/docs/CAD-IMPROVEMENT-PLAN-2026-08-28.md` (shared Spark serving §7).

---

## 0. BLUF

Education is in good shape: the known-issues register is clear (2026-08-28), all five live eval gates
PASS (typed grading 99 % item accuracy / FC 0 · handwritten 90 % / MAE 1.70 / FC 0 · overnight
pre-grade fail-safe · 4-wide batch · exam-key FAR 0.0), and the moat held on every run — the teacher
always seals. "Much better" is therefore not defect-fixing. It is:

1. **Tier 1** — quality gaps teachers feel every day (handwritten `review` on 100 % of sheets;
   handwriting accuracy; a wrong-key checker that silently never runs on Spark).
2. **Tier 2** — deliberately-deferred plumbing whose deferral has expired (live dual-write, Spark
   admission, a batch cap that already drifted once, three red gates everyone is learning to ignore).
3. **Tier 3** — the product elevation that makes Education sell (rubric learning + per-tenant memory,
   exam difficulty/coverage, the minutes-per-sheet HITL benchmark).

Everything below cites the code it was verified against. Sacred invariants (§8) are untouched by all
of it: advisory-never-gate, teacher seals, Edu⟂Corp, on-prem.

---

## 1. Current state — code-verified

| Area | State | Evidence |
|---|---|---|
| Typed grading accuracy + false confidence | PASS (99 % / FC 0) | eval report E-003/E-R15; `verifyGradesheet` award_suspect/blank_credit |
| Handwritten grading | PASS (90 %, MAE 1.70) — but `evidence=review` on **every** sheet | E-004/E-R16; §3.1 below |
| Evidence verification design | Solid: verifies against stored docs only, sidecar-OCR fallback, duplicate-draft detection | `BE/src/lib/gradeEvidence.ts` (header doctrine, `duplicate_of`) |
| Quote matching | NFKC + whitespace + trailing-punct + short-answer line logic — then **exact substring** | `gradesheet.ts:38-80`, `actions/reasoning.ts:81-90` |
| Wrong-key independent check | Shipped but **dead without a fast lane** | `examConsistency.ts:381 if (fastlaneUrl())` |
| Exam/grading consistency admission | Default-off; legacy `llmComplete` outside Spark admission | `examConsistency.ts` imports + seam comment (~:215) |
| Exam controls | type + points shipped; **difficulty/coverage: zero hits in code** | grep `shared/educationContract.ts`, `tools/exam_publish.py` |
| Batch delegate | works 4-wide live; cap is a hand-edited constant, **now 8** | `agents/runtime/home-template/config.yaml:78` |
| SKU packaging (education-only deploy) | shipped in source | E-R31…E-R35 |

---

## 2. Register drift found during this audit (fix the registers too)

* **The batch cap is 8, not 4.** `home-template/config.yaml:78` says `max_concurrent_children: 8`
  and `test_tool_search_diet.py:230` asserts it — while the eval report and E-007/E-R18 still teach
  "cap 4 matching `-np 4`". The registers drifted from code within one week of being written. The
  durable fix is §5.3 (derive the cap), plus a one-line correction in the eval report.
* **"Substring matching" understates the matcher.** E-R16's summary reads as if matching were naive;
  in code it is normalized + short-answer-aware. The genuine gap is narrower — no tolerant tier —
  which is exactly §3.1. Registers should describe the gap precisely so nobody "fixes" what exists.

---

## 3. Tier 1 — quality teachers feel daily

### 3.1 A tolerant evidence tier: stop flagging 100 % of handwritten sheets (~2 days)

> ✅ **SHIPPED in source 2026-08-29.** `nearQuoteIn` (bigram ≥0.80 CJK · token-Jaccard ≥0.85 EN ·
> edit ≤⌈len/8⌉ · **digits never fuzzy**) in `gradesheet.ts`; `near` verdict + `near_span`;
> `ok_near` meta state in `gradeEvidence.ts`; seal-card banner + per-row span display + CSS in
> `ApprovalDetail.tsx`/`globals.css`. Gates: gradesheet 32/32 (7 new: CJK divergence, digit guard
> 25日≠26日, EN Jaccard, edit fallback, no-loophole, award_suspect precedence, typed-path
> unchanged) · gradeEvidence 8/8 (ok_near, near+not_found→review) · grading-turn smoke 5/5
> (fabricated quote still `review`) · BE+FE typecheck clean. The E-004 live cohort re-run
> (review 8/8 → real-mismatch-only) remains the deployed-gate half.

**Verified mechanism of the noise:** `quoteOccursIn` (`actions/reasoning.ts:89`) is
`norm(source).includes(norm(quote))` — normalized **exact** containment. On handwritten sheets the
submission text comes from Paddle OCR while the grading quotes come from the vision model; one
divergently-read kanji breaks containment, so every sheet lands `evidence=review`. The eval report
calls this "a teacher signal", but a signal that fires on 100 % of a cohort is alert fatigue, not a
signal.

**Change:** add a third verdict tier between `found` and `not_found`:

```
found  — exact normalized containment (unchanged, still the only tier that says "verbatim")
near   — char-bigram overlap ≥ 0.80 (CJK) / token-Jaccard ≥ 0.85 (EN) within a sliding window,
         OR edit distance ≤ ⌈len/8⌉ — reported WITH the best-matching source span
absent — neither (today's not_found)
```

* `near` renders in the seal card as "matched with OCR divergence — inspect span", with both strings
  shown. It is **advisory like everything else** — no tier change ever auto-approves.
* `state=ok` still requires all-`found` OR all-`found|near` with a distinct label (`ok_near`), so a
  teacher can filter to genuinely-unevidenced items.
* Gate: on the E-004 handwritten cohort, `review` rate drops from 8/8 sheets to only sheets with a
  real mismatch; typed cohort behavior byte-identical (all-`found` paths unchanged).

### 3.2 Handwriting accuracy: share the CAD plan's VLM (~0 extra serving work)

> ✅ **Source SHIPPED 2026-08-29 — wired, refusing, and DEFAULT OFF, which is what the gate
> requires.** `educationVision.ts`: the VLM **transcribes**, the genius still **grades**
> (augment-never-replace — swapping the grading brain for a 30B-A3B would repeat the measured
> Qwopus genius-switch JA-depth regression). The transcript rides the same turn as the page
> images as a fenced UNTRUSTED reading aid; it is **not evidence, not a citation source, and
> carries no coordinates** — `gradeEvidence` still verifies against STORED document text, so
> invariant 2 and the TRUST law are untouched. Two refusals make it honest: a `gemma`/`genius`
> model id is rejected **on request and on response** (a "second reading" that is the first
> reading again is worse than none — Factory's `assert_approved_model` discipline), and a
> reader that cannot run contributes NOTHING rather than a "page unreadable" line the genius
> could mistake for a finding.
> **The gate is now executable:** `evaluation/scripts/score_handwritten_vision.py` scores
> lane-off vs lane-on runs of the E-004 cohort and returns ADOPT/HOLD. It gates on more than
> §3.2's two numbers, deliberately — accuracy bought with **false confidence** is a regression,
> so FC, blank credit, ungraded sheets, and a shrunken cohort all HOLD even at 99 % accuracy.
> **Gates:** educationVision 19/19 (default-off makes no network call · kill switch · request-
> and response-side genius refusal · page cap · wall-clock budget keeps partial results ·
> fail-soft writes nothing · untrusted fence · the engine's reported model rides the transcript
> and is never back-filled from the alias) · gate scorer 9/9 (incl. "accuracy bought with false
> confidence HOLDs") · CLI smoke both directions and both exit codes · BE typecheck clean. Env
> documented in `deploy/product/.env.example`.
> ⚠ **Found and fixed 2026-08-29, second pass — two names, and I had swapped them.**
> `inference-topology.json` `vision.factory_worker` carries BOTH
> `alias: "factory-vlm"` (the Spark **gateway** name, `:8900` residency) and
> `engine_served_name: "qwen35-9b-vision"` (what the OpenAI **chat** surface answers to). This
> lane calls the chat surface — Spark `/v1/generate` is text-only — so it must send the engine
> name. The first cut sent the alias: it would have 404'd, the fail-soft would have swallowed
> it, and the §3.2 cohort would have silently measured the baseline twice and returned HOLD
> **blaming the model for a wiring error**. Now defaults to `qwen35-9b-vision`, chained through
> `SHINRAI_QWEN9B_DOC_MODEL` so the physical reader is named ONCE across all three Core vision
> lanes (`qwen9bDoc`, `pixelragDoc`, this). The URL is deliberately NOT chained — inheriting the
> doc lane's URL would switch this lane ON wherever doc vision is configured, defeating
> "default off until the gate says ADOPT". Pinned by tests, including one asserting the default
> is never the alias.
>
> **Remaining — and read which model you are actually measuring.** Education names an engine,
> and the engine behind `qwen35-9b-vision` is **Qwen3.5-9B-vision** today; the
> **Qwen3-VL-30B-A3B** named in CAD §7.1 is a P4 proposal not yet on the box. So a cohort run
> today measures the **9B**, and the result must be read as such:
> * 9B returns **ADOPT** → Education needs no 30B at all; flip the URL and record it.
> * 9B returns **HOLD** → that is not evidence against the 30B. Re-run when §7.1 P4 lands.
>
> Either way `SHINRAI_EDUCATION_VISION_URL` stays unset until a run returns ADOPT, and the
> alias stays Factory-only, exactly as §3.2 specifies. Record the model id the engine reported
> alongside the verdict — an A/B whose reader is unidentified is not a measurement. Tracked as
> D-012.
>
> One interaction worth knowing before the run: a *better* reader diverges *more* from the
> Paddle OCR text, so `near`/`review` rates (§3.1) may rise even as accuracy improves. That is
> the tolerant tier doing its job, not a regression — read the two together.

Handwritten item accuracy is 90 % with the current vision path. The CAD plan (§7) already puts
**Qwen3-VL-30B-A3B** on the Spark as a warm auxiliary; handwriting reading is precisely where it
outclasses the current stack. Education reuses the same alias — no second model, no new budget.
Gate: re-run the E-004 unused-page cohort; require item accuracy ≥ 95 % and MAE ≤ 1.0 before making
it Education's default vision lane. (If it fails the gate, nothing changes — the alias stays
Factory-only.)

### 3.3 Wrong-key detection that actually runs (+ a number for it) (~1–2 days)

> ✅ **Source half SHIPPED 2026-08-29.** Seeded fixture
> `evaluation/datasets/education_routines/e015-wrongkey-exam.json` (7 known-correct stems, all 7
> keys deliberately wrong; `correct_answer` is audit-only and stripped before minting;
> `wrong_key_indices` are 1-based to match `selectCheckable`'s `index: i + 1` — caught during
> build). Harness `run_exam_wrongkey.py` (mirrors E-015: mint → wait for `paper_consistency` →
> score → reject; reports when the fast-lane was not live instead of silently passing). Scorer
> extended with TPR (majority ∪ fast-lane detection, `TPR_GATE = 5/7`), `mixed_false_alarms`
> tracked separately from gold FAR; offline-verified on 6 synthetic runs incl. backward compat
> with the existing gold `run.json`. **Remaining live half:** the Spark fast-lane alias +
> `SHINRAI_FASTLANE_URL`, then run both harnesses on the deployed box (gate: TPR ≥ 5/7, gold FAR
> still 0).

**Verified:** the independent checker is skipped whenever `SHINRAI_FASTLANE_URL` is unset
(`examConsistency.ts:381`) — on a Spark deployment that is always, so D-009's overlay is dead code in
production. E-015 measured **false alarms only** (FAR 0.0 on gold-correct keys); true-positive
detection of a wrong key is unmeasured and, same-model, invisible by construction.

* Stand up a small independent-model alias on Spark (a 4B fits trivially in the §7 headroom; batch
  QoS class) and set `SHINRAI_FASTLANE_URL` so the overlay lights.
* Add the missing half of the eval: a **seeded wrong-key fixture set** (7-item papers where k keys
  are deliberately wrong) and measure TPR of `key_disputed`/`independent_disputed`. FAR without TPR
  is half a metric.
* Gate: TPR ≥ 5/7 on seeded wrong keys at FAR still 0 on the gold paper. Advisory only — the
  teacher's card gains a row, the moat gains nothing to enforce.

---

## 4. Tier 2 — deferred plumbing whose deferral has expired

### 4.1 D-001: live dual-write proof on a deployed Education SKU (~1 week, already scoped)

> ✅ **Made PROVABLE 2026-08-29 — and the item splits in two, because only half of it was
> ever true.**
>
> **Why the proof never ran.** It was not scheduling. `GET /agent/gradebook` prefers
> `edu_grades` and silently falls back to file rows — and returned **identical JSON either
> way**. There was nothing to read, so "dual-write is proven live" was not a measurement anyone
> could take. Fixed: the view now reports `record_source` (`edu_grades` | `file_rows` |
> `empty`; the CSV carries it as a header), derived by one shared rule `gradebookRecordSource`
> in `gradebook.ts` so it is testable. Additive — no row changes, and the fallback still works.
> `empty` is deliberately distinct from `file_rows`: a never-used namespace must not read as
> evidence that the domain table is being bypassed.
>
> **Harness:** `evaluation/scripts/run_dualwrite_proof.py` — ingest → mint a `grading_commit`
> → **wait for a human to seal it in the cockpit** (`--seal` is the operator explicitly
> choosing to send the same `POST /agent/approve` the button sends; never the default, and the
> agent never seals for itself) → assert `record_source == "edu_grades"`, the submission is in
> the class view, and the `kind:"grade"` file row also exists. A dual-write nobody reads from
> is a second copy, not a dual-write.
>
> ⚠ **Correction to this item's premise: `edu_exams` has NO reader.** The Exams tab counts
> `kind === "exam"` **file** rows, and `listExams()` has no HTTP route at all — its only
> consumers are `educationRoutines.ts`, backfill, and tests. So for exams there is no second
> reader to prove and **no fallback that could be dropped**: removing the file row would empty
> the tab. "Run the proof, then drop the fallback" is true of **grades only**. The exam half is
> not blocked on a deployment at all — it is blocked on a reader nobody has built, which is a
> different and smaller piece of work. The harness reports that state rather than scoring it,
> because a green "exams dual-write proven" would be false.
>
> **Gates:** gradebook 12/12 (3 new, incl. `empty` ≠ `file_rows`) · BE typecheck clean ·
> harness AST + CLI smoke. **Remaining:** one sealed grade on a deployed SKU.

`edu_grades` / `edu_exams` dual-write is locally proven; the file-row fallback stays until one
release of live dual-write is proven on a deployed SKU. This is the last structural debt row — run
the proof, then drop the fallback per the register's own plan.

### 4.2 Spark admission for consistency passes (~1 day)

`exam.consistency` / `grading.consistency` exist on `inferenceSeam` but default off; unconfigured
falls back to `llmComplete` straight at the endpoint — outside admission, contending with interactive
turns. On a single 128 GB box this is the same contention story the CAD plan's §7.3/§7.4 exists for.
Set `SHINRAI_INFERENCE_SEAM_EDUCATION=1` on the Spark deployment, live-prove one exam draft and one
grading consistency pass through the seam (bulk class), and record it in the eval report.

### 4.3 Derive the batch width — it already drifted once (~half day)

> ✅ **SHIPPED 2026-08-29 — with a corrected premise.** The audit's own premise was refined
> against code: the cap is NOT meant to equal engine slots anymore (`test_tool_search_diet.py`
> documents the current design — genius is `-np 1`, children overlap **tool I/O**, GPU turns
> serialize through admission; the cap must match **Core's `SHINRAI_AGENT_PARALLEL`**,
> `agentParallelism.ts`, default 8, clamp [1,32]). The drift risk is therefore the coupling of
> TWO hand-edited constants across subsystems. Fix: the template line is now
> `__DELEGATION_MAX_CHILDREN__` and `mk-home.sh` stamps it from the SAME env Core reads
> (`SHINRAI_AGENT_PARALLEL`, default 8, clamp [1,32] mirrored exactly;
> `SHINRAI_DELEGATION_MAX_CHILDREN` as explicit override). Proven with three real mk-home runs
> (default→8, env 12→12, override 99→clamped 32); diet suite updated to pin the placeholder AND
> forbid any hardcoded number reappearing — 29/29 green. Also: the gateway `/v1/status` does not
> expose `max_concurrent_sequences` today; adding it is a Spark-runtime change deferred until a
> concurrency consumer actually needs engine slots.

`max_concurrent_children` was a hand-edited constant that had to agree with Core's batch width;
hermes **refuses** a longer `tasks[]` outright (no overflow queue — live-verified in E-007). It was 4,
then 8, and nothing kept the two sides aligned. Now one env var governs both by construction.

### 4.4 Retire the three "gates everyone learns to ignore" (~1 day)

> ✅ **CLOSED 2026-08-29 — all three, and one of them was never Education's to fix.**
> `shinraiDb.test.mts`'s 0600 assertion is platform-guarded (mirrors the deliberate win32 skip
> in source; the deployed POSIX control unchanged and still asserted on Linux) — 171/171 green
> on Windows.
> **The other two were already green.** Core closed them on 2026-08-28 (`known-issues.md`
> K-029/K-030): `core_product_scope` was re-based on **module imports** through 5 named seams —
> widening the 6-file allowlist was rejected as vacuous — and `factory_proxy_route` was
> **inverted** into a regression guard, because restoring the rewrite would now shadow the live
> `/factory/*` Core pages. K-030 additionally found a Windows `path.sep` bug that had made one
> assertion permanently vacuous (green while all three banned modules were present). Verified
> here rather than taken on trust: both files **7/7**, full FE suite **519 tests, 0 fail**.
> The Education register had simply gone stale — which is the same lesson one level up: a
> **stale red entry** trains a session to skip a gate that already works. Register corrected.

The known-issues register itself names the E-R10 shape and then carries three standing reds outside
Education's ownership: `core_product_scope.test.mts` (allowlist vs ~30 legitimate "factory" mentions),
`factory_proxy_route.test.mts` (no `/factory/:path*` rewrite in `next.config.ts`), and
`shinraiDb.test.mts:1429` (asserts the `0600` check `shinraiDb.ts:153` deliberately skips on win32).
Fix the first two or move them behind an explicit quarantine tag with an owner; make the third
platform-conditional so it is green on every dev box. A red gate that stays red trains people to
ignore red — the register says so; act on it.

---

## 5. Tier 3 — product elevation

### 5.1 Rubric learning + per-tenant memory — one workstream, two payoffs (~2 weeks)

> ✅ **Source SHIPPED 2026-08-29 — built in Core, NOT in vendored hermes (the E-017 lesson),**
> which dissolves rather than mitigates the P9·6.4 leak for everything learned here.
> **Signal:** every teacher correction at the seal (E-005) derives adjustment records
> (`rubricLearning.ts deriveRubricAdjustments` — a no-op correction teaches nothing; unknown ids
> never fabricate), recorded fail-soft from the correction route into the new ns-gated
> `edu_rubric_adjustments` table ((tenant, product) in the PK; bound on Core handle + local-first
> catalog). **Recall:** each grading-persona turn assembles a fenced
> `SHINRAI_TEACHER_GRADING_GUIDANCE` calibration block (newest 12, data-never-instructions,
> evidence rules unchanged) into `extraInstructions` — Education product + grading persona only.
> **Per-tenant runtimes (the hermes-side half):** `runtimeFor(product, {tenant})` now honours
> `SHINRAI_AGENT_RUNTIME_URL_<PRODUCT>__T_<SLUG>` / key pairs so a multi-tenant deployment binds
> one HERMES_HOME per tenant×product (mk-home already mints arbitrary homes); a tenant home wins
> for EVERY turn of that tenant — memory isolation outranks the fast lane; unconfigured tenants
> are byte-identical to today. **Gates:** rubricLearning 3/3 (incl. tenant wall both directions
> + product wall, positive controls both sides) · agentRuntime +2 (tenant override, fast-lane
> precedence) · touched suites 140/140 · full BE unit 2135/0 · separation smoke (mutation-proof)
> · grading-turn smoke 5/5 · typecheck clean.
>
> ✅ **Ops half SHIPPED 2026-08-29 — the deploy loop now mints what the resolver reads.**
> `SHINRAI_RUNTIME_TENANTS` (unset ⇒ nothing minted, byte-identical to today) makes
> `ws-runtime-resync.sh` mint one home per tenant×product, **start its gateway** (minting one
> without starting it looks like "the agent is down for one school"), write BOTH halves of the
> resolver pair — the resolver honours a tenant home only when URL *and* KEY are present, so
> writing one half would silently leave that tenant on the shared home — and render an explicit
> compose override for `core-be`. **Why an override and not `env_file`:** compose passes
> `core-be` an *enumerated* environment on purpose (the 2026-07-13 auth-boundary work); handing
> the container the whole of `product.env` to carry dynamic keys would trade a memory wall for a
> secrets wall. Every variable is named.
> Two refusals, both fail-closed: a tenant port that would land on a shared product port
> (:8801–:8805) is rejected rather than taking the shared runtime down, and **two tenant ids
> that collapse to one env slug** (`school.a` and `school-a` both slug to `SCHOOL_A`) are
> refused rather than silently sharing one `HERMES_HOME` — that collision is precisely the leak
> this workstream exists to close. Ports are allocated deterministically from a base so a re-run
> reuses the same homes.
> **Gates:** `ops/tests/tenant-runtime-homes.test.mjs` 13/13 — including the one that matters,
> which imports the **real `tenantEnvSlug` from `agentRuntime.ts`** and compares it to the
> **real shell function** across 7 id shapes, so the cross-language slug contract cannot drift
> into "home minted, started, and never used"; existing ops suite 22/22 still green; both
> scripts `bash -n` clean. Env documented in `.env.example`.
> **Remaining:** the live gate on a two-tenant box — session-1 correction visible in session-2
> for tenant A, tenant B provably unaffected, mutation-proven both directions. Tracked as D-013,
> and it should gate any multi-school sale: an absent memory wall is silent.

"Teacher corrects rubric weighting once → the next session already knows" (P9·6.2,
`background_review` vendored but disabled) is the retention feature — and it is blocked by the P9·6.4
GA blocker: memory/skills are per-**product** `HERMES_HOME`, so multi-tenant Education would leak one
school's learned rubric into another's. Do them together: scope hermes memory/skills to
(tenant × product), then enable `background_review` for grading tone/weighting only. Gate: session-1
correction visible in session-2 behavior for tenant A; tenant B provably unaffected
(mutation-proven, both directions — the Edu⟂Corp test discipline applied to Edu⟂Edu).

### 5.2 Exam authoring depth: difficulty, coverage, and answerability (~1–2 weeks)

> ✅ **Coverage + difficulty SHIPPED in source 2026-08-29** (answerability remains the open
> D-008 half, as planned).
> **Coverage matrix:** new GBrain `POST /document/sections` (section tree + per-section text via
> the already-tested `sections_for_document` + `chunks_in_range`, ns-gated like `/document/text`)
> → `gbrainClient.documentSections` (fail-soft `[]`) → `examCoverage.ts computeExamCoverage`
> (D-008 token law per section; syllabus depth = level ≤ 2 with fallback; `no_sections` for
> unstructured docs — never a coverage claim; off-syllabus questions surfaced as
> `unattributed_questions`) → `coverage` advisory meta on every exam draft → seal-card banner
> "untested sections (N/M): paths…".
> **Difficulty control:** `difficulty` carried per item in `questions_json` (persona instructed:
> match the teacher's 基礎/標準/応用 request, never invent a mix), normalized by ONE shared rule
> (`difficultyOf`, E-024 discipline) and checked by a deterministic proxy
> (`examDifficulty.ts`: answer-span lookup — with a CJK 2–3-char carve-out found during testing —
> + distractor bigram similarity); only extreme target↔proxy contradictions flag, per item and as
> a banner. Rides `checkExamSource`'s loaded text (one merge); `no_targets` when undeclared.
> **Gates:** examDifficulty 8/8 + examCoverage 5/5 (subsection granularity pinned deliberately)
> · exam suites 36/36 · full BE unit 2148/0 · BE+FE typecheck · mint-contract smoke · brain
> server parses. **Remaining:** live browser proof on a deployed SKU; a GBrain endpoint test
> when the brain grows an HTTP-harness precedent (none exists for `/document/text` either);
> D-008 inference-answerability (corpus + model pass).

Code-verified absent: no `difficulty` or `coverage` anywhere in `shared/educationContract.ts` or
`tools/exam_publish.py` (type + points shipped 2026-08-28). Build, in order of value:

1. **Coverage matrix** — which source sections the paper touches vs ignores, derived from the
   existing `section_path` data in GBrain (deterministic, no model): "3 of 7 sections untested" on
   the authoring surface and the seal card.
2. **Difficulty control** — a per-item target the persona must honor plus a deterministic proxy
   check (answer-span depth in source, distractor similarity for MCQs).
3. **Inference-answerability (D-008's open half)** — a model pass answering "can a student derive
   this from the sources alone?" (not just "do the words occur" — that half shipped as E-006).
   Corpus per P9·3.1 (JMMLU CC-BY-SA subset · JGLUE; NIER stays on the negative list). Advisory
   `not_inferable` on the item.

   > ✅ **Source SHIPPED 2026-08-29.** `examAnswerability.ts`: ONE source-grounded genius pass per
   > exam draft — the paper (stems + choices, NO keys) plus the clipped source text, both fenced
   > untrusted (E-R04); the model must answer from the source alone or say `derivable:false`.
   > Two flags with distinct meanings: `not_inferable` (source can't derive it — the gap E-006
   > word-occurrence cannot see) and `source_answer_disagrees` (derivable but not the key).
   > Complementary to E-015 by construction: consistency answers WITHOUT the source, this WITH
   > ONLY it. Seam surface `exam.answerability` registered (bulk class, education flag);
   > kill-switch `SHINRAI_EXAM_ANSWERABILITY=0`; the E-015 rule holds — a pass that yields
   > nothing writes NOTHING; a derivable-without-letter row is treated as not-derivable, never
   > invented agreement. Seal card: banner + per-item flags (EN/JA). Live-gate kit ready:
   > `e021-answerability-exam.json` (4 derivable + 3 answerable-only-from-general-knowledge —
   > verified absent from the passage; audit fields stripped before minting) +
   > `run_exam_answerability.py` (ingest passage → mint → poll meta → TPR ≥ 2/3, FAR = 0 →
   > reject; absence of the verdict is FAIL). **Gates:** answerability unit 4/4 · full BE unit
   > 2156/0 · BE+FE typecheck · harness dry-run. **Remaining:** the live run on the deployed box,
   > and the broader P9·3.1 corpus measurement (JMMLU/JGLUE) once the SKU is up.

### 5.3 The HITL benchmark Education never got (~3 days)

> ✅ **Instrumentation + report SHIPPED 2026-08-29; spec canonical.** The missing timestamp is
> now stamped: `approvals.resolved_at` (additive migration on Core + local-first catalog, each
> with its own guard; `resolveDraft` stamps it in both stores; SELECTs + row types threaded).
> `educationHitlReport.ts` computes Layer M (median/p90 review seconds with the 30-min
> parked-overnight cap, zero-edit rate, item auto-accept, **teacher-minutes-per-sheet** headline)
> and Layer C (Factory's edit-cost doctrine applied to grading, constants embedded per report,
> `time_saved_ratio`), served ns-scoped at `GET /agent/gradebook/hitl` — reporting only, gates
> nothing. Spec: `docs/evaluation/education-hitl-benchmark.md` (canonical, mirrors Factory's,
> incl. the honest limits: T_manual is modeled, layers never mixed). **Gates:** report unit 4/4
> (missing resolved_at excluded — never zero; cap out of mean, kept in p90; null-never-zero on
> empty ns; live stamp round-trip) · moat-loop + record-executors smokes green (resolveDraft was
> touched — the moat path) · full BE unit 2152/0 · typecheck clean. **Remaining live half:** the
> §2 protocol cohort on a deployed SKU (≥20 sheets, one morning session, report recorded with
> its SHA).

Factory scores "operator work removed" (`evaluation/hitl-benchmark.md`); Education's equivalent is
**teacher-minutes per sheet, with vs without pre-grade** — corrections made at the seal, seconds to
seal, re-grades requested. Instrument the cockpit (timestamps already exist on drafts/seals), run one
measured cohort, and publish the number. This is the sales figure for a Japanese school, and it is
also the regression alarm for every Tier-1 change above.

### 5.4 Doc-scoped grounding (~1 day)

> ✅ **CLOSED 2026-08-29 — the premise was stale, the audit found the real gap.** This item was
> copied from the completion plan (2026-08-23), but E0.4 has since shipped the WHOLE chain:
> dock `documentId` → `postTurn` body `document_id` → `chats.ts` ns-validation (an unowned id is
> DROPPED, never honoured; validated against the branched handle so local-first works) →
> `groundInBrain({documentId})` → GBrain `/search` `document_id` SQL filter — with the contract
> already pinned by `brain-grounding.smoke.mjs` ("pinned document → document_id reaches GBrain")
> and brain-side `test_search.py`. Grading and Exams cockpits already pass the pin.
> **The real gap, found by auditing every dock instance:** the Files selected-file view — the
> page that IS one document — never passed it. Now wired (`files/page.tsx`,
> `documentId={selected.file_id}`, Education + Factory branch; FE typecheck clean).
> **Deliberately NOT pinned:** the Corporate KB dock — its live selection is internal to
> `CorporateFilesKB`, and pinning the stale deep-link param would silently NARROW retrieval;
> a wrong pin is worse than none. Wiring the KB's internal selection out is recorded as the
> remaining (Corporate-side, optional) half.

`PRODUCT-DESIGN.md` §3 commits to retrieval "doc-scoped when page-context pins a document". When a
teacher is inside one submission or one source, retrieval is scoped to it; it sharpens every
evidence check that reads retrieval.

---

## 6. Spark integration (shared with the CAD plan — do not duplicate)

Education adds **no new serving machinery**: the VLM lane (§3.2) and the small-model alias (§3.3)
are the CAD plan §7 aliases; consistency passes ride the bulk QoS class (§4.2); the batch cap reads
the same gateway status (§4.3). One box, one budget authority, both SKUs. The CAD plan's latency
gates (chat p95 TTFT ≤ 2 s under mixed load) apply unchanged with Education's overnight pre-grade
running in the batch window.

---

## 7. Sequencing & effort

```
Week 1   §3.1 tolerant evidence tier · §3.3 fast-lane alias + wrong-key TPR fixtures
         §4.2 seam flag + live proof · §4.3 derived batch width · §4.4 red-gate cleanup
Week 2   §4.1 D-001 live dual-write proof · §3.2 VLM cohort re-run (gate decides adoption)
Week 3-4 §5.1 per-tenant memory + rubric learning
Week 4-5 §5.2 exam depth (coverage → difficulty → answerability) · §5.3 HITL benchmark · §5.4 doc-scope
```

Total: ~4–5 weeks elapsed with Tier 1+2 done in the first two. Every item lands with its gate from
its own section; the eval report gains rows E-021+ as each is live-proven.

> **Superseded 2026-08-29 by §8.** The schedule above assumed the source work would pace the
> plan. It did not — all of it landed in one pass, so what is left no longer sequences by week
> but by **box availability**. Read §8's table instead; the eval-report rows E-021+ still apply,
> one per live run.

---

## 8. Status — 2026-08-29 (source work complete)

Every item in §3–§5 has had its source half built and gated locally. What is left is almost
entirely **measurement on a deployed SKU** — not another design and not another module. That
distinction is the point of this section: the risk profile changed from "we might build the
wrong thing" to "we shipped things nobody has watched work". Each remaining row below names a
harness that already exists, so none of it is open-ended.

The one exception, and it is not a deployment at all: **§4.1's exam half** turned out to need a
*reader*, not a run — see there.

| § | Item | Source | What actually remains |
|---|---|---|---|
| 3.1 | Tolerant evidence tier (`near`) | ✅ | E-004 cohort re-run: `review` 8/8 → real-mismatch-only |
| 3.2 | Independent handwriting reader | ✅ default-OFF | The alias (CAD §7 P4) + cohort A/B → ADOPT or HOLD · **D-012** |
| 3.3 | Wrong-key TPR | ✅ fixture+harness+scorer | Fast-lane alias + `SHINRAI_FASTLANE_URL`, then one run · **D-009** |
| 4.1 | D-001 live dual-write | ✅ observable + harness | **Grades:** one sealed grade on a deployed SKU. **Exams:** not live-blocked at all — `edu_exams` has no reader · **D-001** |
| 4.2 | Spark admission for consistency | ✅ (seam + `.env.example`) | `SHINRAI_INFERENCE_SEAM_EDUCATION=1` + one proven pass |
| 4.3 | Derived batch width | ✅ | — |
| 4.4 | Red gates | ✅ all three | — |
| 5.1 | Rubric learning + per-tenant memory | ✅ Core + ops | Two-tenant live gate, mutation-proven both directions · **D-013** |
| 5.2 | Coverage · difficulty · answerability | ✅ | Live browser proof · JMMLU/JGLUE corpus |
| 5.3 | HITL benchmark | ✅ instrumentation + report | One measured cohort (≥20 sheets), published with its SHA |
| 5.4 | Doc-scoped grounding | ✅ closed | Optional Corporate-KB half (not Education's) |

**Local gate state on this tree (re-measured after the K-032 auth-boundary work):** full BE
`npm test` green — **2178 pass / 0 fail / 3 todo**, plus every smoke (turn · moat-loop ·
record-executors · mint-contract · grading-turn · separation · brain-grounding ·
citation-ladder · hooks · actions) · FE **519 tests, 0 fail** · BE + FE typecheck clean ·
Education unit suites **87/87** (vision · coverage · difficulty · answerability · rubric ·
HITL · gradebook · gradesheet · gradeEvidence) · tenant-home ops **13/13** · Python eval
scorers **25/25** · agents diet 29/29. Whole ops suite 86 pass / 1 fail / 22 POSIX-skipped —
the single failure is the pre-existing `SHINRAI_SPARK_TOKEN` environment case, identical on a
clean tree.

> ⚠ **PREREQUISITE ADDED 2026-08-29 by the K-032 restore — check this before ANY live run.**
> `ws-runtime-resync.sh` (the script §5.1's per-tenant homes are minted by, and the one every
> deploy path funnels through) now loads `product.env` via
> `shinrai_load_core_compose_contract`, which **fails closed** unless the file is exactly
> `0600` with trusted parents AND `SHINRAI_OPERATOR_BOOTSTRAP_EMAIL`,
> `SHINRAI_OPERATOR_BOOTSTRAP_PASSWORD_FILE`, and **all four** `RUNTIME_PORT_*` values are
> present. This was the pre-2026-07-22 contract, so it is a restoration rather than a new
> demand — but an env file written during the five weeks the check was missing may lack
> `RUNTIME_PORT_CORPORATE_FAST` / `RUNTIME_PORT_EDUCATION_FAST` (both now in `.env.example`).
> Verify the WS `~/.shinrai/product.env` carries them, or resync refuses before it mints
> anything — which would look like Education's live gates failing for an unrelated reason.
**Two things to carry into the live pass, because they are the ones that fail silently:**

1. **§3.2 must be measured before it is trusted.** An unmeasured reader that reads *worse* looks
   exactly like one that reads better — the gate script exists so this is a number, not a
   preference, and it HOLDs on false confidence even at 99 % accuracy.
2. **§5.1's memory wall must be seen to exist.** A wall that is not there produces no error, no
   log line, and no user report — only, eventually, one school reading another's rubric. Gate it
   before a multi-school sale, not after.

**One process finding from this pass, worth more than any single item:** §4.4's two "standing
reds" had been **fixed by Core the day before** and this plan inherited the claim from a stale
register. §2 already warned that registers drift from code within a week; it drifted again, in
the opposite direction — a register that says RED when the gate is green teaches sessions to
skip a working gate. Both registers are now corrected against a verified run, and the eval
report's own §4.3 correction — which repeated a premise the shipped fix had already refuted —
was rewritten too. Verify registers against code before planning from them.

---

## 9. Invariants (unchanged, restated)

1. **The teacher seals. Nothing auto-approves.** Every check above is advisory meta on a pending
   draft; no tier, score, or overlay ever lands a grade or publishes a paper.
2. **A writer is never its own auditor** — evidence verification stays deterministic, ours, and runs
   on stored documents; quotes are never sent back to the model that wrote them.
3. **Edu⟂Corp (and Edu-tenant⟂Edu-tenant, §5.1) separation is mutation-proven**, both directions.
4. **The frozen `ApprovalActionKind` union never widens** — nothing here adds a mint kind.
5. **On-prem only** — the fast-lane alias, VLM, and every eval run on the Spark box.
6. **Fail closed, honestly** — a checker that cannot run writes nothing (never "no problems found");
   a missing datum becomes a flag for the teacher, never a filled-in value.
