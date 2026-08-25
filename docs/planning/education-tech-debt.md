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

Last updated: 2026-08-25 (E6 C3 knowledge-approval + A2 ErrorState; E3.3 rubric authoring + promote; earlier E3.1/E3.2/E3.4, E2.2/E2.4/E2.5).

| ID | Area | Debt | Why it was taken | Interest (cost of leaving it) | Repay | Effort |
|----|------|------|------------------|-------------------------------|-------|-------:|
| **D-001** | Domain | **File-row fallback still exists until dual-write is live-proven; photographed-name OCR not built.** Tables, dual-write, backfill, roster UI, and rubric authoring shipped 2026-08-25 | P8·7 "no new tables" shipped the moat loop; E3 adds tables without dropping the file-row until one release of dual-write is proven live | **Low-medium.** Cockpits can still read files; remaining is live proof + name-block OCR | E4 live + E-004 | ~1w |
| **D-002** | HITL | **Teacher corrections re-mint through the MODEL** rather than Core minting the corrected body | Changing how approvals land is the most sacred path in the system; doing it as a side effect of a UI slice would have been wrong | **Medium.** A model in the loop to apply the teacher's own arithmetic — slower, and one more place for it to deviate. Bounded by `gradeEvidence` re-verification and the teacher seeing the new card | founder decision + E3 | ~3d |
| ~~D-003~~ | Contract | ~~FE re-implements the BE gradesheet parser~~ **REPAID 2026-08-23**: one parser in shared/educationContract.ts, both sides import it. Original:, mirroring aliases and the id fallback | The BE module cannot be imported into the FE package | **High — already realised once.** The two drifted, and a row whose quote was not found rendered clean (E-R05). A test now pins the alias contract, but two implementations still have to be edited together | share a parser, or have the BE send normalised items | ~1d |
| ~~D-004~~ | Contract | ~~isCorrectOption exists twice~~ **REPAID 2026-08-23**: one copy, shared. Original: — `frontend/src/lib/examQuestions.ts` and `BE/src/lib/examPaper.ts::answerMatchesAChoice` | Same package boundary as D-003 | **Medium.** If they drift, the card either warns about a key the UI highlights, or stays silent about one it cannot. A test asserts agreement today | same fix as D-003 | ~0.5d |
| **D-005** | Eval | **No test drives a real end-to-end grading turn.** Coverage is unit + contract + smoke; the one live probe is `ws-capability-verify` and it needs the WS | No GPU or live genius on the dev box | **High.** Everything is proven except the thing the product does. A wiring break between read → grade → mint → verify would pass every local gate | E4.2 corpus on the WS | ~1w |
| ~~D-006~~ | Local-first | ~~no lint or test guard~~ **REPAID 2026-08-23**: FIVE found; a mutation-proven source guard now fails on any new one (ingest.ts/meetings.ts exempted with reasons as E-012) | Found incidentally while building E0/E2 | **Medium-high.** The failure is always silent and always on the desktop plane, which is exactly where nobody is watching | a grep-based test asserting no lib outside routes calls `openNs` for a file row | ~0.5d |
| ~~D-007~~ | Agents | ~~Persona toolsets parsed and never read~~ **REPAID 2026-08-23** (E-002) | Inherited; the real gate is `mk-home.sh` | **Low-medium.** No security cost — the gate is real — but it is actively misleading: an engineer removing a toolset from a persona would believe they had changed the boundary | delete the field, or make `agentRuntime` send it | ~0.5d |
| **D-011** | Routines | **Idempotency is derived from domain state, not from a delivery ledger.** "Have we already pre-graded this?" is answered by looking for a landed grade or an existing draft; there is no job/delivery table | E3 is gated on a founder decision, and adding an infrastructure table to Education while its DOMAIN tables are blocked would have been the tail wagging the dog. The derived check is also stronger where it applies: it survives restarts and stays correct when a human created the draft | **Low where it applies, and it applies to everything that matters.** The gap is anything with no domain state to inspect — today only `deliver_only` deliveries (E-020). It becomes real the moment a route must be exactly-once for something that leaves no trace | a small ns-gated `webhook_deliveries` table, if and when a route needs it | ~0.5d |
| **D-009** | Exams | **The exam answer-key cross-check grades its own homework.** `examConsistency.ts` runs 3 temperature-varied passes of the SAME genius that authored the paper. It is a self-consistency check wearing the clothes of an independent one | A second model is a product decision (NO-TIERS #6 was reversed only for a fast-lane), and the fast-lane 4B is measurably weaker on JA depth — the exact register these papers are written in. Using it would trade a blind spot for a false-alarm generator | **Medium.** Sampling noise it catches; a systematic misconception it CANNOT — if the model believes the wrong thing about 光合成, all three passes believe it, agree with the key, and the check reports clean. It can therefore never be presented as "the key was verified" | a genuinely independent checker, or an answer key derived from the SOURCE (D-008's other half) | ~1w |
| **D-010** | Exams | **Three genius calls fire per exam draft, unbounded and outside admission control.** `Promise.all` over the passes, straight at the genius endpoint via `llmComplete` — which under the Spark/H200 cutover is the `:8910` OpenAI proxy, NOT the Spark gateway `:8900`. `inferenceSeam.ts` (admission control, KV budget, per-tenant accounting) covers four surfaces only — email triage/overview and meeting minutes/notes — so these passes are invisible to it. **Correction 2026-08-23:** this row first said the engine runs `-np 2`; that was the legacy Product-WS figure, inherited from a stale comment in `home-template/config.yaml` that has now been fixed. The H200 engine runs `-c 131072 -np 4` — four slots at 32768 ctx each | Fire-and-forget: no teacher waits on it, and sequential would triple wall-clock for the same GPU. Routing through the seam would have meant extending it to a fifth surface mid-slice | **Low today, rises with volume.** One exam draft = 3 calls against 4 slots, contending with live product turns; a teacher publishing 10 papers in a sitting is 30. Nothing throttles or coalesces them, and nothing accounts for them. Shared with `consistency.ts` (2 passes per grading draft), which has the same shape | a small work queue, or extend `inferenceSeam` to cover the advisory checks | ~1d |
| **D-008** | Exams | **Structural validation only** — the paper is checked against itself, never against the source it was authored from | Answerability needs a model and a corpus; a check that is sometimes wrong is worse than an honest gap | **Low-medium.** Real but bounded: the deterministic checks catch the defects that actually ship (broken keys, duplicates) | E4.2 | ~1w |

## Repayment guidance

**Repaid 2026-08-23:** D-006 and D-007 — the two this section named first. Next
up by the same rule: nothing cheap remains — what is left needs the WS or a decision.
D-006's guard caught a fifth instance that had broken the terminal step of the
moat loop on the desktop plane.

**D-001 further repaid 2026-08-25.** `edu_*` tables, dual-write, backfill, roster CSV+UI, and rubric authoring/promote are in source. Remaining: live dual-write proof, photographed-name OCR.

**Repay because it is unmeasured, not merely unfinished:** D-005. Until a real
grading turn runs end to end against known-good answers, every quality claim in
this register is an argument rather than a measurement.

**Accept for now, with eyes open:** D-002 and D-008. All bounded, all
have a test or a verification standing behind them, none on the critical path.
D-003/D-004 were repaid on 2026-08-23 once the events/protocol.ts precedent showed
the FE can bundle shared runtime TS through a tsconfig path.
