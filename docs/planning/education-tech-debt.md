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

Last updated: 2026-08-27 (D-001 name-block propose from stored/OCR text; D-005 repaid: grading-turn.smoke; D-010 inferenceSeam education surfaces; E-020/E-006/E-005).

| ID | Area | Debt | Why it was taken | Interest (cost of leaving it) | Repay | Effort |
|----|------|------|------------------|-------------------------------|-------|-------:|
| **D-001** | Domain | **File-row fallback kept; dual-write locally proven 2026-08-27.** Executor writes `edu_grades`/`edu_exams` with `file_record_id` pointing at the file row; student still unbound until teacher bind. Live WS/browser release proof still pending. | P8·7 "no new tables" shipped the moat loop; E3 adds tables without dropping the file-row until one release of dual-write is proven live | **Low.** Cockpits can still read files; remaining is live dual-write on a deployed SKU | E4 live | ~1w |
| ~~D-002~~ | HITL | ~~Teacher corrections re-mint through the MODEL~~ **REPAID 2026-08-27 (E-005)**: Core mints a new pending `grading_commit` from the teacher's numbers; quotes copied verbatim; teacher still seals. Original: rather than Core minting the corrected body | Changing how approvals land is the most sacred path in the system; doing it as a side effect of a UI slice would have been wrong | **Medium.** A model in the loop to apply the teacher's own arithmetic — slower, and one more place for it to deviate. Bounded by `gradeEvidence` re-verification and the teacher seeing the new card | E-005 | ~3d |
| ~~D-003~~ | Contract | ~~FE re-implements the BE gradesheet parser~~ **REPAID 2026-08-23**: one parser in shared/educationContract.ts, both sides import it. Original:, mirroring aliases and the id fallback | The BE module cannot be imported into the FE package | **High — already realised once.** The two drifted, and a row whose quote was not found rendered clean (E-R05). A test now pins the alias contract, but two implementations still have to be edited together | share a parser, or have the BE send normalised items | ~1d |
| ~~D-004~~ | Contract | ~~isCorrectOption exists twice~~ **REPAID 2026-08-23**: one copy, shared. Original: — `frontend/src/lib/examQuestions.ts` and `BE/src/lib/examPaper.ts::answerMatchesAChoice` | Same package boundary as D-003 | **Medium.** If they drift, the card either warns about a key the UI highlights, or stays silent about one it cannot. A test asserts agreement today | same fix as D-003 | ~0.5d |
| ~~D-005~~ | Eval | ~~No test drives a real end-to-end grading turn~~ **REPAID 2026-08-27**: `grading-turn.smoke.mjs` drives `/internal/read/files/:id/text` → the real Python `grading_commit` mint → `checkGradeEvidence` against that same file. Fake GBrain, no GPU. Own-ns 200 required (missing route fails). Fabricated quote → `review`; missing submission → `unreadable`. Live genius quality remains E4.2 / `ws-capability-verify`. Original: unit + contract + isolated evidence; the one live probe needed the WS | No GPU or live genius on the dev box | **Was high.** A wiring break between read → mint → verify would have passed every local gate | `npm run test:grading-turn` | ~1w |
| ~~D-006~~ | Local-first | ~~no lint or test guard~~ **REPAID 2026-08-23**: FIVE found; a mutation-proven source guard now fails on any new one (ingest.ts/meetings.ts exempted with reasons as E-012) | Found incidentally while building E0/E2 | **Medium-high.** The failure is always silent and always on the desktop plane, which is exactly where nobody is watching | a grep-based test asserting no lib outside routes calls `openNs` for a file row | ~0.5d |
| ~~D-007~~ | Agents | ~~Persona toolsets parsed and never read~~ **REPAID 2026-08-23** (E-002) | Inherited; the real gate is `mk-home.sh` | **Low-medium.** No security cost — the gate is real — but it is actively misleading: an engineer removing a toolset from a persona would believe they had changed the boundary | delete the field, or make `agentRuntime` send it | ~0.5d |
| ~~D-011~~ | Routines | ~~Idempotency is derived from domain state, not from a delivery ledger~~ **REPAID 2026-08-27 (E-020)**: ns-gated `edu_webhook_deliveries` + `claimWebhookDelivery`. `grading_draft` still uses the stronger derived check (already graded / already drafted, including human-created drafts) in addition to the ledger. Original: "Have we already pre-graded this?" is answered by looking for a landed grade or an existing draft; there is no job/delivery table | E3 is gated on a founder decision, and adding an infrastructure table to Education while its DOMAIN tables are blocked would have been the tail wagging the dog. The derived check is also stronger where it applies: it survives restarts and stays correct when a human created the draft | **Was low where it applied.** The gap was `deliver_only` (E-020) — no domain row to inspect | a small ns-gated `webhook_deliveries` table | ~0.5d |
| **D-009** | Exams | **Genius self-consistency remains; an independent fast-lane overlay shipped 2026-08-27.** Fast-lane disagreement is a separate advisory (`independent_disputed`) and is never mixed into the genius majority. If `SHINRAI_FASTLANE_URL` is unset the overlay is skipped (honest gap — never falls back to genius). | A second model is a product decision; the 4B is weaker on JA depth | **Lower.** Sampling noise still caught by 3 genius passes; systematic same-model misconception can now be contradicted when the fast-lane is up | live fast-lane on WS | ~1w |
| **D-008** | Exams | **Stem-in-source grounding shipped 2026-08-27 (advisory).** Kanji runs / EN content tokens on the stem must occur in `source_file_ids` text (`stem_not_in_source`). Combined with E-006 key occurrence. Not a claim that a student can infer the answer; a full model-from-source pass still needs a corpus. | Answerability-by-inference needs a model and a corpus | **Low.** Unrelated papers are now flagged; inference questions with a grounded stem still look clean | grounded model pass | ~1w |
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

**Accept for now, with eyes open:** D-008's remaining half (inference-answerability).
The extractive half shipped as E-006. D-002 was repaid 2026-08-27 (E-005).
D-010 was repaid 2026-08-27 (inferenceSeam education surfaces; default off).
D-011 was repaid 2026-08-27 (E-020 delivery ledger; derived already-graded check stays
for `grading_draft`). D-003/D-004 were repaid on 2026-08-23 once the events/protocol.ts
precedent showed the FE can bundle shared runtime TS through a tsconfig path.
