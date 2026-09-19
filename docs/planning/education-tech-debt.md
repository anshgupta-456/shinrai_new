---
title: EDUCATION technical debt register
tags:
  - education
  - planning
  - living-doc
---

# EDUCATION technical debt register

**Living document**, on the Factory template (`tech-debt.md`). Debt is recorded
with its **interest rate** — what it costs per month if left — because that, not
size, is what should drive repayment order. Debt taken deliberately is fine;
debt taken silently is not. Add a row whenever a shortcut ships.

Last updated: 2026-08-29 (improvement-plan Tier 1–3 source pass: D-008 repaid — inference-answerability
shipped; D-009 half-repaid — seeded wrong-key fixture + TPR scorer; D-012 and D-013 opened for the two
things that shipped default-off and unmeasured. D-001 unchanged: still the one live gate).

| ID | Area | Debt | Why it was taken | Interest (cost of leaving it) | Repay | Effort |
|----|------|------|------------------|-------------------------------|-------|-------:|
| **D-001** | Domain | **File-row fallback kept; dual-write locally proven 2026-08-27; made OBSERVABLE + split in two 2026-08-29.** Executor writes `edu_grades`/`edu_exams` with `file_record_id`; student unbound until teacher bind. **(a) Grades — now provable:** the gradebook preferred `edu_grades` and fell back to file rows returning *identical JSON either way*, so the live proof had nothing to read — that, not scheduling, is why it never ran. `record_source` now reports the lane (`gradebookRecordSource`, one shared rule, unit-pinned incl. `empty` ≠ `file_rows`), and `run_dualwrite_proof.py` reads it after a **human seals** the draft. **(b) Exams — the premise was wrong:** `edu_exams` has NO reader. The Exams tab counts `kind:"exam"` FILE rows and `listExams()` has no HTTP route; only routines/backfill/tests consume it. There is no fallback to drop — removing the file row empties the tab. | P8·7 "no new tables" shipped the moat loop; E3 added tables without dropping the file-row until one release of dual-write is proven live | **Low, and now correctly attributed.** (a) is one sealed grade on a deployed SKU. (b) was never a deployment problem — it is an unbuilt reader, and should stop being counted as live-blocked | (a) `run_dualwrite_proof.py` on the SKU; (b) build an `edu_exams` read path, or record that exams are single-lane by design | (a) ~1d live · (b) ~1d source |
| ~~D-002~~ | HITL | ~~Teacher corrections re-mint through the MODEL~~ **REPAID 2026-08-27 (E-005)**: Core mints a new pending `grading_commit` from the teacher's numbers; quotes copied verbatim; teacher still seals. Original: rather than Core minting the corrected body | Changing how approvals land is the most sacred path in the system; doing it as a side effect of a UI slice would have been wrong | **Medium.** A model in the loop to apply the teacher's own arithmetic — slower, and one more place for it to deviate. Bounded by `gradeEvidence` re-verification and the teacher seeing the new card | E-005 | ~3d |
| ~~D-003~~ | Contract | ~~FE re-implements the BE gradesheet parser~~ **REPAID 2026-08-23**: one parser in shared/educationContract.ts, both sides import it. Original:, mirroring aliases and the id fallback | The BE module cannot be imported into the FE package | **High — already realised once.** The two drifted, and a row whose quote was not found rendered clean (E-R05). A test now pins the alias contract, but two implementations still have to be edited together | share a parser, or have the BE send normalised items | ~1d |
| ~~D-004~~ | Contract | ~~isCorrectOption exists twice~~ **REPAID 2026-08-23**: one copy, shared. Original: — `frontend/src/lib/examQuestions.ts` and `BE/src/lib/examPaper.ts::answerMatchesAChoice` | Same package boundary as D-003 | **Medium.** If they drift, the card either warns about a key the UI highlights, or stays silent about one it cannot. A test asserts agreement today | same fix as D-003 | ~0.5d |
| ~~D-005~~ | Eval | ~~No test drives a real end-to-end grading turn~~ **REPAID 2026-08-27**: `grading-turn.smoke.mjs` drives `/internal/read/files/:id/text` → the real Python `grading_commit` mint → `checkGradeEvidence` against that same file. Fake GBrain, no GPU. Own-ns 200 required (missing route fails). Fabricated quote → `review`; missing submission → `unreadable`. Live genius quality remains E4.2 / `ws-capability-verify`. Original: unit + contract + isolated evidence; the one live probe needed the WS | No GPU or live genius on the dev box | **Was high.** A wiring break between read → mint → verify would have passed every local gate | `npm run test:grading-turn` | ~1w |
| ~~D-006~~ | Local-first | ~~no lint or test guard~~ **REPAID 2026-08-23**: FIVE found; a mutation-proven source guard now fails on any new one (ingest.ts/meetings.ts exempted with reasons as E-012) | Found incidentally while building E0/E2 | **Medium-high.** The failure is always silent and always on the desktop plane, which is exactly where nobody is watching | a grep-based test asserting no lib outside routes calls `openNs` for a file row | ~0.5d |
| ~~D-007~~ | Agents | ~~Persona toolsets parsed and never read~~ **REPAID 2026-08-23** (E-002) | Inherited; the real gate is `mk-home.sh` | **Low-medium.** No security cost — the gate is real — but it is actively misleading: an engineer removing a toolset from a persona would believe they had changed the boundary | delete the field, or make `agentRuntime` send it | ~0.5d |
| ~~D-011~~ | Routines | ~~Idempotency is derived from domain state, not from a delivery ledger~~ **REPAID 2026-08-27 (E-020)**: ns-gated `edu_webhook_deliveries` + `claimWebhookDelivery`. `grading_draft` still uses the stronger derived check (already graded / already drafted, including human-created drafts) in addition to the ledger. Original: "Have we already pre-graded this?" is answered by looking for a landed grade or an existing draft; there is no job/delivery table | E3 is gated on a founder decision, and adding an infrastructure table to Education while its DOMAIN tables are blocked would have been the tail wagging the dog. The derived check is also stronger where it applies: it survives restarts and stays correct when a human created the draft | **Was low where it applied.** The gap was `deliver_only` (E-020) — no domain row to inspect | a small ns-gated `webhook_deliveries` table | ~0.5d |
| **D-009** | Exams | **Genius self-consistency remains; independent fast-lane overlay shipped 2026-08-27; the missing HALF-METRIC closed in source 2026-08-29.** E-015 had measured false alarms only (FAR 0.0), so wrong-key *detection* was unmeasured and, same-model, invisible by construction. Now: seeded fixture `e015-wrongkey-exam.json` (7 stems, all 7 keys deliberately wrong; `correct_answer` is audit-only and stripped before minting), harness `run_exam_wrongkey.py`, and `score_exam_consistency.py` extended with TPR (`TPR_GATE = 5/7`) and `mixed_false_alarms` kept separate from gold FAR. If `SHINRAI_FASTLANE_URL` is unset the overlay is skipped and the harness **reports that** rather than passing silently. | A second model is a product decision; the 4B is weaker on JA depth | **Lower, and now measurable.** What remains is not code: a small independent-model alias on the Spark + `SHINRAI_FASTLANE_URL`, then one run | live fast-lane alias on the Spark box | ~1d live |
| ~~D-008~~ | Exams | ~~Answerability-by-inference needs a model and a corpus~~ **REPAID 2026-08-29.** The extractive half shipped as E-006 (key occurrence) and stem-in-source 2026-08-27. The inference half is now `examAnswerability.ts`: ONE source-grounded genius pass per draft — paper (stems + choices, **no keys**) plus clipped source text, both fenced untrusted — that must answer from the source alone or say `derivable:false`. Two distinct flags: `not_inferable` (the source cannot derive it — the gap word-occurrence cannot see) and `source_answer_disagrees`. Complementary to E-015 by construction: consistency answers WITHOUT the source, this WITH ONLY it. A pass that yields nothing writes nothing; a derivable-without-letter row is treated as not-derivable, never invented agreement. | — | **Was low; now zero on source.** | live run + the broader P9·3.1 corpus (JMMLU/JGLUE) | done (live pending) |
| **D-012** | Vision | **The §3.2 independent handwriting reader shipped DEFAULT-OFF and UNMEASURED.** `educationVision.ts` transcribes photographed sheets with the shared Spark VLM alias (`factory-vlm`) as a pre-pass; the genius still grades. Refuses any gemma/genius model id on request and on response. Nothing is on until `SHINRAI_EDUCATION_VISION_URL` is set, and §3.2 forbids setting it before the cohort gate passes. | The alias is CAD-plan §7 P4 and is not on the box yet; shipping the lane wired-but-off is what lets the gate be a measurement rather than a rewrite | **Low, and bounded by being off.** The cost of leaving it is only that E-004 stays at 90% / MAE 1.70 — no behaviour is at risk while unset | run the E-004 cohort twice and score with `score_handwritten_vision.py` (ADOPT needs ≥95% accuracy, MAE ≤1.0, **and** no new false confidence) | ~1d live |
| **D-013** | Multi-tenant | **Per-tenant hermes homes are wired end-to-end but have never run with two real tenants.** `runtimeFor(product, {tenant})` reads `…_URL/KEY_<PRODUCT>__T_<SLUG>`; `ws-runtime-resync.sh` mints one home per tenant×product, starts it, and renders an explicit compose override. Two tenant ids that collapse to one env slug are refused. All of it is proven by unit + ops tests, none of it by a deployment. | The P9·6.4 GA blocker had to be closed in source before a multi-school SKU could be sold at all; a two-tenant box is a deploy exercise | **Medium if it ships unproven** — the failure mode is silent memory sharing, which no user reports and no gate outside a live two-tenant run can see | live gate: session-1 correction visible in session-2 for tenant A, tenant B provably unaffected (mutation-proven both directions) | ~1d live |
| ~~D-010~~ | Exams | ~~Three genius calls fire per exam draft, unbounded and outside admission control~~ **REPAID 2026-08-27**: `exam.consistency` + `grading.consistency` on `inferenceSeam.ts`, family flag `SHINRAI_INFERENCE_SEAM_EDUCATION` (fail-closed with the global flag + gateway). Workload class is Spark `bulk` so fire-and-forget passes cannot starve interactive triage/minutes. Unconfigured still falls back to `llmComplete` (temperature + seed intact). Spark generate has no temperature/seed — enabling the flag is admission/accounting, not a sampling-diversity upgrade. Original: `Promise.all` over the passes, straight at the genius endpoint via `llmComplete` — which under the Spark/H200 cutover is the `:8910` OpenAI proxy, NOT the Spark gateway `:8900`. `inferenceSeam.ts` covered four surfaces only. **Correction 2026-08-23:** this row first said the engine runs `-np 2`; that was the legacy Product-WS figure. The H200 engine runs `-c 131072 -np 4` — four slots at 32768 ctx each | Fire-and-forget: no teacher waits on it, and sequential would triple wall-clock for the same GPU. Routing through the seam would have meant extending it to a fifth surface mid-slice | **Was low, rising with volume.** One exam draft = 3 calls against 4 slots, contending with live product turns | extend `inferenceSeam` to cover the advisory checks | ~1d |

## Repayment guidance

**D-005 repaid 2026-08-27.** `grading-turn.smoke` stitches the agent read
channel, the Python mint, and Core evidence against the same `file_id` (5/5).
It does not replace a live genius turn — that remains `ws-capability-verify`.

**D-010 repaid 2026-08-27.** Exam and grading consistency now fail-soft through
`inferenceSeam` (`exam.consistency` / `grading.consistency`, bulk class). Default
off; no live GPU proof claimed. Remaining cheap-on-source: none. Bind-all,
restart fallback, and genius-verify now share the licensed hermes list with
resync. D-008 stem-in-source and D-009 fast-lane overlay shipped in source
2026-08-27. Workstation FE shows Corporate, Education, and Factory unless
`NEXT_PUBLIC_SHINRAI_SKU_LOCKED=1`. Remaining live gaps: D-001 on a deployed
SKU, D-008 model-from-source pass, D-009 with a live fast-lane.

**D-001 further repaid 2026-08-27.** Name-block extract (`extractNameBlock`) reads
labeled 氏名/名前/なまえ/Name from the same stored/OCR text grading evidence
uses, proposes roster matches, never binds. `GET /agent/roster/propose-from-file`.
Unit 8/8 + HTTP 4/4. Remaining: live dual-write proof.

**The local wiring is now measured:** D-005. Live quality on a genius still
belongs to E4.2 / `ws-capability-verify` (typed cohort already PASS).

**2026-08-29 — the shape of what is left changed.** After the improvement-plan source pass,
**every remaining Education debt row is a DEPLOYMENT, not a design**: D-001 (dual-write),
D-009 (fast-lane alias), D-012 (vision cohort), D-013 (two-tenant memory wall). None of
them needs another decision or another module; each needs one run on a box that exists.
That is worth stating plainly, because it changes the failure mode: the risk is no longer
"we built the wrong thing" but "we shipped four things nobody has watched work". D-012 and
D-013 are the two that fail *silently* if wrong — an unmeasured reader that reads worse, and
a memory wall that is not there — so they should be gated before a multi-school sale, not
after.

**Accept for now, with eyes open:** ~~D-008's remaining half (inference-answerability)~~
repaid 2026-08-29. D-002 was repaid 2026-08-27 (E-005).
D-010 was repaid 2026-08-27 (inferenceSeam education surfaces; default off).
D-011 was repaid 2026-08-27 (E-020 delivery ledger; derived already-graded check stays
for `grading_draft`). D-003/D-004 were repaid on 2026-08-23 once the events/protocol.ts
precedent showed the FE can bundle shared runtime TS through a tsconfig path.
