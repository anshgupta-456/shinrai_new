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

Last updated: 2026-08-23 (E0–E4.1; D-003/D-004/D-006/D-007 repaid).

| ID | Area | Debt | Why it was taken | Interest (cost of leaving it) | Repay | Effort |
|----|------|------|------------------|-------------------------------|-------|-------:|
| **D-001** | Domain | **Grades and exams are 0-byte rows in the `files` table with JSON in `meta`.** No student, roster, rubric or exam entity exists anywhere | P8·7 "no new tables" — the right call to ship the moat loop without schema churn | **High, and compounding.** This is why there is no gradebook, no per-question analytics, no export, no re-grade history, and why a submission cannot be bound to a student. Every Education feature past review now bends around it | plan E3 | ~2w |
| **D-002** | HITL | **Teacher corrections re-mint through the MODEL** rather than Core minting the corrected body | Changing how approvals land is the most sacred path in the system; doing it as a side effect of a UI slice would have been wrong | **Medium.** A model in the loop to apply the teacher's own arithmetic — slower, and one more place for it to deviate. Bounded by `gradeEvidence` re-verification and the teacher seeing the new card | founder decision + E3 | ~3d |
| ~~D-003~~ | Contract | ~~FE re-implements the BE gradesheet parser~~ **REPAID 2026-08-23**: one parser in shared/educationContract.ts, both sides import it. Original:, mirroring aliases and the id fallback | The BE module cannot be imported into the FE package | **High — already realised once.** The two drifted, and a row whose quote was not found rendered clean (E-R05). A test now pins the alias contract, but two implementations still have to be edited together | share a parser, or have the BE send normalised items | ~1d |
| ~~D-004~~ | Contract | ~~isCorrectOption exists twice~~ **REPAID 2026-08-23**: one copy, shared. Original: — `frontend/src/lib/examQuestions.ts` and `BE/src/lib/examPaper.ts::answerMatchesAChoice` | Same package boundary as D-003 | **Medium.** If they drift, the card either warns about a key the UI highlights, or stays silent about one it cannot. A test asserts agreement today | same fix as D-003 | ~0.5d |
| **D-005** | Eval | **No test drives a real end-to-end grading turn.** Coverage is unit + contract + smoke; the one live probe is `ws-capability-verify` and it needs the WS | No GPU or live genius on the dev box | **High.** Everything is proven except the thing the product does. A wiring break between read → grade → mint → verify would pass every local gate | E4.2 corpus on the WS | ~1w |
| **D-006** | Local-first | **`openNs`-vs-`openMirrorStore` has no lint or test guard.** FIVE found; a mutation-proven source guard now fails on any new one (ingest.ts/meetings.ts exempted with reasons as E-012) | Found incidentally while building E0/E2 | **Medium-high.** The failure is always silent and always on the desktop plane, which is exactly where nobody is watching | a grep-based test asserting no lib outside routes calls `openNs` for a file row | ~0.5d |
| ~~D-007~~ | Agents | ~~Persona toolsets parsed and never read~~ **REPAID 2026-08-23** (E-002) | Inherited; the real gate is `mk-home.sh` | **Low-medium.** No security cost — the gate is real — but it is actively misleading: an engineer removing a toolset from a persona would believe they had changed the boundary | delete the field, or make `agentRuntime` send it | ~0.5d |
| **D-008** | Exams | **Structural validation only** — the paper is checked against itself, never against the source it was authored from | Answerability needs a model and a corpus; a check that is sometimes wrong is worse than an honest gap | **Low-medium.** Real but bounded: the deterministic checks catch the defects that actually ship (broken keys, duplicates) | plan E3.3 | ~1w |

## Repayment guidance

**Repaid 2026-08-23:** D-006 and D-007 — the two this section named first. Next
up by the same rule: nothing cheap remains — what is left needs the WS or a decision.
D-006's guard caught a fifth instance that had broken the terminal step of the
moat loop on the desktop plane.

**D-001 partially defused 2026-08-23.** The VALUE it withheld — gradebook, per-question analytics, CSV export — is delivered by `lib/gradebook.ts`, which aggregates the landed records rather than waiting on tables. The debt itself stands (no student entity, no roster, no re-grade history, no rubric binding), but it no longer blocks a teacher from seeing their class.

**Repay because it blocks the REST:** D-001. Every remaining Education
feature — gradebook, export, analytics, roster binding, re-grade history —
is waiting behind it. It is also the one that needs a founder decision (V1 vs
V2 in `docs/EDUCATION-COMPLETION-PLAN.md` §5) rather than engineering time.

**Repay because it is unmeasured, not merely unfinished:** D-005. Until a real
grading turn runs end to end against known-good answers, every quality claim in
this register is an argument rather than a measurement.

**Accept for now, with eyes open:** D-002 and D-008. All bounded, all
have a test or a verification standing behind them, none on the critical path.
D-003/D-004 were repaid on 2026-08-23 once the events/protocol.ts precedent showed
the FE can bundle shared runtime TS through a tsconfig path.
