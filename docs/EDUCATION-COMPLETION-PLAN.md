# EDUCATION COMPLETION PLAN — making the Edu SKU actually work
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Written 2026-08-23, from a full read of the doc set + a source audit of the live tree.
> Scope: `projects/shinrai` Education (Grading · Exams · Files · Brain · Approvals). Corporate/Factory untouched.
> Status: **plan of record for Education.** Slots into the existing P9/P10 numbering — it does not replace it.

---

## 0. The one-paragraph verdict

Education's **plumbing is real and its domain is hollow**, and the documentation already says so. The moat loop,
the Edu⟂Corp wall, ingest→GBrain and both cockpits are built and test-covered. But `TOOL-GAPS-P9.md` recorded on
2026-06-11 that *"we ship **ZERO** agent read tools today — personas mint writes but cannot list/search anything
themselves"*, and `architecture/agents.md` still carries the open TODO *"`shinrai_brain` toolset is declared but
`tools=[]` (pending P4-7)"*. Those gaps were closed **for Corporate** at P9·4 (email/calendar read) and never for
Education — so the grading agent still cannot read an answer sheet. Meanwhile every Education feature that would
make the product real is already scoped in `ROADMAP-P9.md` — batch grading via `delegate_task`, exam N-draft
aggregation, vision on photographed handwritten sheets, overnight pre-grade routines, rubric-learning via
`background_review` — and **none of it shipped**. Education is not under-designed. It is under-built.

**And there is a better plan available than the one I would have invented:** Factory already pivoted from
"autonomous output + a yes/no gate" to **HITL — extract a structured representation, let the human review and
correct every element, generate only from the validated version** (`planning/hitl-architecture.md`, founder
directive 2026-07-22), with a benchmark that scores **how much operator work was removed**
(`evaluation/hitl-benchmark.md`). Education is today exactly where Factory was *before* that pivot. The single
highest-value decision in this plan is to apply the pivot Education has not had.

---

## 1. What the documents say about Education

| Doc | What it commits Education to | Built? |
|---|---|---|
| `PRODUCT-DESIGN.md` §1 | Grading: "upload answer sheets → OCR → **AI grades per-question vs rubric/source with rationale** → teacher reviews/approves". Exams: "sources → ingest → exam-maker drafts question papers (**difficulty/coverage controls**) → teacher approves" | ❌ Not per-question. ❌ No rubric binding. ❌ No difficulty/coverage controls. |
| `PRODUCT-DESIGN.md` §3 | Retrieval "**doc-scoped when page-context pins a document**" | ❌ `groundInBrain()` has no doc-scope parameter |
| `TOOL-GAPS-P9.md` | "We ship **ZERO** agent read tools today." Ranked gaps: #3 clarify ("Rubric A or B?"), #4 delegate ("**batch grading, one child per submission**"), #6 doc suggest/edit bubbles ("**exam review UX**"), #9 tool_search ("schema diet is a correctness fix — **P8·5 exams variance**") | #3 shipped. #4 ❌. #6 ❌. #9 ❌. |
| `architecture/agents.md` | Open TODO: "**`shinrai_brain` RAG tools not yet implemented** … `tools=[]` (pending P4-7)". Names the mechanism: the service-key-gated `/internal/read` channel | ❌ Still empty |
| `ROADMAP-P9.md` P9·2.2 | Delegate. "First consumers: **Grading (one child per submission, each minting its own draft)**, Exams (parallel item drafts)." Prereq: `thread_context` contextvar. Gate: "5-submission batch → 5 independent drafts" | ❌ "missing (vendored, unwired)" |
| `ROADMAP-P9.md` P9·3.3 | Grading self-consistency (MoA) **and** "same pattern for **Exams item drafting** (N drafts → aggregator merge — also mitigates the P8·5 variance)" | ✅ grading (`consistency.ts`) / ❌ exams. *Checklist is stale — it still says grading is missing.* |
| `ROADMAP-P9.md` P9·3.1 | Education corpora already chosen: **JMMLU (CC-BY-SA subset) · IgakuQA · JGLUE**. Negative list: **NIER 全国学力 (reproduction prohibited)**, XFUND (NC), Kaggle ASAP, RIKEN-SAA (academic-only — **schema as design reference only**) | ❌ No corpus fetched |
| `ROADMAP-P9.md` P9·5.2/5.3 | "Grading deadline reminders + **overnight batch pre-grade drafts** (founder approves in the morning, mint-only)"; webhook route "**LMS submission → queue grading draft**" | ❌ Both |
| `ROADMAP-P9.md` P9·6.2 | "**Teacher corrects grading tone once → skill patched for next session.**" Gate: "correct rubric weighting in session 1; session 2 starts already knowing" | ❌ `background_review` vendored, disabled |
| `ROADMAP-P9.md` P9·6.4 | **GA blocker:** memory/skills are per-**PRODUCT** `HERMES_HOME`, not per-tenant. Multi-tenant Education would leak one school's learned rubric into another's | ❌ Open |
| `ROADMAP-P9.md` P9·7.1/7.5 | Vision toolset for "**Grading photographed handwritten answer sheets** (huge for JP schools)"; context engine pinning moat/TRUST frames for "**90-turn grading marathons**" | ❌ Both |
| `ROADMAP.md` P10·A2/A4, B3 | Empty states for grading/exams; mobile collapse; `<EvidencePanel>` on the grading dock | ❌ All open |
| `ROADMAP.md` P10·C3 | Knowledge-approval gate — ingested docs land PENDING until a human approves them into retrieval | ❌ Open (directly relevant to exam sources) |
| `ADR-0005` | `SHINRAI_ALLOWED_PRODUCTS` "gates unlicensed SKUs" | ⚠️ **Documented but not implemented** — the string appears nowhere in `BE/src`. Same for `deploy/product/compose.education.yml` in `ARCHITECTURE-PRODUCT-SPLIT.md` |
| `ACTION-LAYER.md` | A shipped, tested evidence contract: **no evidence → no Action**; `quoteOccursIn()` verbatim guard; confidence tiers; *"the model may direct attention, **it may never supply facts**"* | ✅ Built — **and grading does not use it** |
| `planning/hitl-architecture.md` + `evaluation/hitl-benchmark.md` | Factory's adopted pivot: extract → **human reviews/corrects every element** → generate only from the validated representation. "Autonomy becomes a *degree*, not a binary outcome." Scored by **operator work removed** | ✅ For Factory. ❌ Education never got it |

### Two structural observations from the doc set

1. **Education has no engineering hygiene layer.** Factory has `planning/known-issues.md` (28 tracked issues with
   severity + evidence), `planning/tech-debt.md` (debt priced by *interest rate*), a benchmark framework, golden
   sets and a release gate. Education has **none of these** — no issue register, no debt register, no eval, no
   golden set, no baseline. That asymmetry, not any single bug, is why Education drifts.
2. **The docs' own checklists have drifted from the code.** `ROADMAP-P9.md` lists grading self-consistency as
   "missing" (it shipped); `ADR-0005` and `ARCHITECTURE-PRODUCT-SPLIT.md` describe SKU gating that was never
   built. Any plan must re-verify against source, not inherit a checklist.

---

## 2. The audit (source-verified)

**[V]** = verified by running the code · **[R]** = verified by reading it. Doc column = where it was already known.

| # | Sev | Finding | Evidence | Already known? |
|---|-----|---------|----------|----------------|
| **F1** | CRITICAL | **The grading/exams agent cannot read a document.** Toolsets are `shinrai_files` (= `vault_put`, a *write*), `shinrai_brain` (**`tools: []`**), the two write mints, `shinrai_mesh`, `shinrai_web_read`. No `file_read`, no `brain_search`. Its only sight of a submission is one unscoped `groundInBrain(tenant, product, query)` call. Selecting a sheet passes only a `file_id` as a text hint. | `agents/shinrai/toolsets.py:44`, `BE/src/lib/brainClient.ts:354` [R] | **Yes** — TOOL-GAPS-P9, agents.md TODO |
| **F2** | CRITICAL | **`exam_publish` dropped the exam.** `_mint` builds the body from declared `properties` only; `title`/`questions_json` were undeclared → every exam landed titled `exam:<id>` with zero questions. **FIXED 2026-08-23.** | `agents/shinrai/tools/_mint.py:140` [V] | No |
| **F3** | HIGH | **No domain model.** No student, roster, class, rubric or exam entity exists. Grades are 0-byte `files` rows with JSON in `meta` (the P8·7 "no new tables" doctrine). No per-question scores, no aggregation, no export. | `BE/src/lib/recordExecutors.ts:43` [R] | Implied by PRODUCT-DESIGN's unmet "per-question" promise |
| **F4** | HIGH | **The teacher seals blind.** `ApprovalCard` renders `title` + `summary` only — approving an exam shows zero questions. | `frontend/src/components/approvals/ApprovalCard.tsx:247` [R] | **Yes** — TOOL-GAPS #6 "doc suggest/edit bubbles → exam review UX" |
| **F5** | HIGH | **Grading has no evidence contract** — while `ACTION-LAYER.md` ships a tested one next door. `rubric_notes` is free text; nothing verifies a quoted span occurs in the submission. A grade is exactly the artifact that must never be fabricated. | `ACTION-LAYER.md` §4 vs `agents/shinrai/tools/grading_commit.py` [R] | Pattern exists, unapplied |
| **F6** | MED | **Desktop mint bridge repeats F2 + a key mismatch.** `payloadFor("exam_publish")` → `{exam_id}` only; `grading_commit` emits `student_id` but the executor requires `submission_id` → throws at landing. | `desktop/stage8/src/mintBridge.js:85` [R] | No |
| **F7** | MED | **No test crosses the Python↔TS seam** — which is how F2 shipped green. Both executor suites hand-build the approval body and assert on a title the live path could not produce. | `BE/tests/record-executors.smoke.mjs:52` [R] | No |
| **F8** | MED | `audience` is required by the tool but named in no prompt, persona or UI. | `agents/shinrai/tools/exam_publish.py:33` [V] | No |
| **F9** | MED | **Record rows pollute Files.** `FILES_INTERNAL_KINDS` hides `submission` but not `grade`/`exam`/`exam_source`/`task`/`vault`. | `frontend/src/components/files/FilesView.tsx:28` [R] | No |
| **F10** | MED | **Consistency check is string-coupled** — regexes score+student out of the mint *title*; change `title_of` and it silently no-ops. It also re-grades from the chat message, inheriting F1's blindness. | `BE/src/lib/consistency.ts:78` [R] | No |
| **F11** | MED | **Exams inherits a known reliability defect.** P8·5 logged 26B exam tool-call variance; the two designed mitigations (tool_search schema diet, N-draft aggregation) are both unbuilt. | `ROADMAP-P9.md` P9·2.5, P9·3.3 | **Yes**, twice |
| **F12** | LOW | Exam↔source linkage is string similarity, not a stored `source_file_id`. | `ExamRecords.tsx:412` [R] | No |
| **F13** | LOW | **No Education eval.** The handwritten corpus logs in as `product: corporate` and measures generic RAG. The corpora were chosen at P9·3 and never fetched. | `evaluation/config.handwritten.yaml:29` [R] | **Yes** — P9·3.1 |

### Root causes

1. **The read channel was built for Corporate and stopped there.** `TOOL-GAPS-P9` ranked email read #1 *by user
   value*; document read was never ranked at all, so P9·4 closed Corporate's gap and Education inherited nothing.
   `internalRead.ts` exposes `inbox/*` and `calendar/*` only. → **F1**
2. **The "no new tables" record doctrine was a P8·7 shortcut that became the architecture.** → **F3, F5, F12**
3. **Nothing tests across the agent/BE boundary, and Education has no issue/debt register to catch drift.** → **F2, F6, F7**
4. **Education was never given the HITL pivot.** It still models grading as "AI is right → human says yes",
   which is the frame Factory abandoned by founder directive. → **F4, F5**, and the whole shape of §4.

---

## 3. The reframe: Education needs Factory's HITL pivot

`planning/hitl-architecture.md` (adopted, founder pivot 2026-07-22):

> The system extracts a structured representation, an **interactive assistant presents it for human review**, the
> operator edits, adds, deletes or confirms every element, and output is generated **only from the validated
> representation**. Autonomy becomes a *degree* — the fraction the human accepts untouched — not a binary outcome.

And its benchmark: *"an assisted product is scored by **how much operator work it removes** — a drawing that
arrives 90 % extracted and needs two corrections is a success, not a failure."* Plus the rule that turns failures
into work: *"clarify codes are **the operator work queue** — each must map to a concrete UI affordance (a question
with an input), not a status."*

Translated to Education, one-for-one:

| Factory | Education equivalent |
|---|---|
| Drawing → OCR/VLM → engineering representation | Answer sheet → OCR/vision → **structured gradesheet** (per question: answer span, awarded, max, evidence quote, confidence) |
| Operator edits/adds/deletes/confirms every element | Teacher edits any per-question score, rewrites feedback, rejects an item |
| CAD generated only from validated IR | `grading_commit` mints only from the **validated** gradesheet |
| Scored by operator work removed | **Edits-per-sheet**, score MAE vs teacher's final, % of items accepted untouched |
| Clarify code → an input in the review UI | "Illegible Q4" / "no rubric criterion matches" → a question, not a silent zero |

This is a better product *and* an easier build: it removes the burden of being right and replaces it with the
burden of being **legible and correctable** — which is what a teacher actually needs, and what the moat already
implies. It also makes F4 and F5 fall out for free.

---

## 4. The plan

Phase IDs are new; the **P-ref** column shows the existing roadmap item each task discharges, so this plan is a
sequencing of the backlog, not a competing one.

### E0 — Give the agent eyes (the unblock)

Nothing else in Education is trustworthy until this lands. Discharges the oldest open Education gap in the repo.

| Task | What | Where | P-ref |
|---|---|---|---|
| **E0.1** | Extend the runtime→Core read channel: `GET /internal/read/files`, `/files/:id/text` (chunk-paginated), `/brain/search` (query + **`document_id` filter**). Reuse the existing service-key + run-bound tenant/product + 4000-char truncation contract verbatim. | `BE/src/routes/internalRead.ts` | agents.md TODO |
| **E0.2** | `agents/shinrai_read/tools/doc_tools.py`: `files_list`, `file_read(file_id, page?)`, `brain_search(query, document_id?)`. Every byte through `core_read` + `fence()` + `scan_threats()` — **a student's essay is untrusted input**; injection inside submitted work is a real attack. | `agents/shinrai_read/` | TOOL-GAPS, P9·4.4 |
| **E0.3** | Register as `shinrai_files_read` (distinct name, per the read-toolset naming law) and **populate `shinrai_brain`**; add to all three products in `mk-home.sh`. Closes the agents.md TODO. | `toolsets.py`, `mk-home.sh:216` | P4·7 debt |
| **E0.4** | `groundInBrain(..., opts?: {documentId})`; `chats.ts` passes the dock's selected `file_id`. This is PRODUCT-DESIGN §3's promised "**doc-scoped when page-context pins a document**", still unbuilt. | `brainClient.ts:354`, `chats.ts:365` | PRODUCT-DESIGN §3 |
| **E0.5** | Grading persona: *read the rubric → read the sheet → cite → mint*. Forbid grading an unread submission. | `personas/grading.yaml` | — |

**Gate:** upload a JA handwritten sheet, select it, "grade this" → the trace shows `file_read` against **that**
`file_id` and the draft quotes text actually on the sheet. Not a typed-EN demo.

### E1 — The gradesheet (the HITL pivot)

| Task | What | P-ref |
|---|---|---|
| **E1.1** | Define the **gradesheet IR**: `{question_id, prompt, student_answer_span, awarded, max, rubric_criterion_id, evidence_quote, confidence, clarify_code?}[]`. Model it on SketchIR's role in Factory: the reviewable artifact, not a side effect. | hitl-architecture §2 |
| **E1.2** | **Adopt the ACTION-LAYER evidence contract, do not reinvent it.** `quoteOccursIn(evidence_quote, submission_text)` must pass or the item is dropped to `clarify`. Confidence tiers mirror `0.99/0.90/0.75/0.55`. *The model may direct attention; it may never supply facts.* | ACTION-LAYER §4 |
| **E1.3** | Extend `grading_commit` with `per_question_json` + `rubric_file_id` — **declaring every field the cockpit reads** (the F2 lesson). Union stays frozen at 10 kinds. | frozen-union law |
| **E1.4** | **Grading review UI**: the gradesheet as an editable table — per-question score input, evidence quote with its bbox citation, teacher override, `clarify_code` rendered as a question with an input (never a silent zero). Mint fires from the **validated** table. | hitl-architecture §3 |
| **E1.5** | Surface the draft body through `listApprovals` and give `ApprovalCard` per-kind detail (exam → the questions; grade → the table). Fixes F4 for both kinds. | TOOL-GAPS #6 |
| **E1.6** | `source_file_ids` on `exam_publish` (F12); prompt for `audience` or drop it from `required` (F8); hide record kinds from Files (F9); de-string the consistency check and re-grade from the *retrieved* submission (F10); fix the desktop bridge (F6). | — |

**Gate:** a teacher who never saw the chat can review and correct a full sheet from the cockpit alone, and the
committed record equals what they validated — byte for byte.

### E2 — Scale the loop (batch, exams reliability, vision)

| Task | What | P-ref |
|---|---|---|
| **E2.1** | **Batch grading via `delegate_task`** — one child per submission, each minting its own draft. Prereq: activate `thread_context` contextvar propagation (the GHSA-qg5c-hvr5-hjgr class bug) and verify children inherit interrupt. | **P9·2.2** (designed, unbuilt) |
| **E2.2** | **Batch review screen** — 30 sheets, one page, sorted by confidence and consistency-disagreement, seal-all-with-exceptions. 30 individual ApprovalCards is not a UI. | P9·2.2 gate |
| **E2.3** | **Exams N-draft aggregation** + `tool_search` schema diet — the two designed mitigations for the P8·5 exam variance. | **P9·2.5 + P9·3.3** |
| **E2.4** | **Vision on photographed sheets** — wire the `vision` toolset to genius+mmproj. Note Factory's K-012 lesson: *"no genuine handwriting in any ground-truth corpus"* — validate on real photos, never synthetic renders. | **P9·7.1** |
| **E2.5** | Context engine pinning `approval_draft` + TRUST frames as never-compress, for long grading sessions. | **P9·7.5** |

### E3 — The domain model (gated — see §5)

| Task | What |
|---|---|
| **E3.1** | Ns-gated `students`, `rubrics`, `rubric_criteria`, `exams`, `exam_questions`, `grades`, `grade_items` — same `(tenant_id, product)` PK discipline; additive idempotent migration. **Extend `separation.smoke.mjs` in both directions with each table, before use.** |
| **E3.2** | Roster import (CSV, JA 名簿 headers) + submission→student binding: OCR the name block, propose, **teacher confirms**. Never auto-bind a student to a grade. |
| **E3.3** | Rubric authoring / promote-an-uploaded-rubric; grades reference `rubric_id`. Enables PRODUCT-DESIGN's "difficulty/coverage controls" for exams. |
| **E3.4** | Repoint executors to real tables, keep the file-row write one release as fallback, backfill existing rows. |
| **E3.5** | Gradebook: class × question matrix, distribution, outliers, CSV/xlsx export. |

### E4 — Measurement (Education's missing hygiene layer)

| Task | What | P-ref |
|---|---|---|
| **E4.1** | **The cross-boundary contract test** — the gap that let F2 ship. Drive the real Python handler, assert minted-body keys == declared `properties`, land through the executor, assert the cockpit reader finds every field it renders. One per mint tool; catches F2, F6, F8 by construction. | — |
| **E4.2** | **Education eval corpus using the already-licensed choices: JMMLU (CC-BY-SA) · IgakuQA · JGLUE.** Honour the negative list: **NIER 全国学力 reproduction is prohibited**, XFUND is NC, RIKEN-SAA is academic-only (**schema as design reference only**). Log in as `product: education`. | **P9·3.1** |
| **E4.3** | **HITL metrics, not accuracy metrics** — per the Factory benchmark: edits-per-sheet, % items accepted untouched, score MAE vs the teacher's final, and **false-confidence rate** (a confident grade on an unread sheet — the failure that matters). Consistency-disagreement as a proxy signal. | **hitl-benchmark** |
| **E4.4** | Upgrade `ws-capability-verify.py` probe #10 — it currently grades an answer **typed into the chat**, exactly the path that already works. Make it grade an uploaded file. | — |
| **E4.5** | **Create `docs/planning/education-known-issues.md` + `education-tech-debt.md`**, on the Factory template (severity + evidence; debt priced by interest). This is the layer whose absence let Education drift. | — |

### E5 — Proactive + self-improving (after E4's floor exists)

| Task | What | P-ref |
|---|---|---|
| **E5.1** | Overnight batch pre-grade drafts + deadline reminders. Gate: *N pending approvals, **zero** committed writes.* | **P9·5.2** |
| **E5.2** | Webhook route: **LMS submission → queue grading draft** (per-route HMAC, idempotency, constrained toolset). | **P9·5.3** |
| **E5.3** | `background_review` rubric learning — teacher corrects weighting once, session 2 starts knowing. **Blocked by P9·6.4**: memory/skills are per-**product** home, not per-tenant, so one school's learned rubric would leak into another's. Single-tenant homes only, or fix the tenancy seam first. | **P9·6.2 + 6.4** |

### E6 — UI polish (carry the P10 backlog; do it last)

P10·A2 empty/error states · A4 mobile collapse for the grading/exams panes · B3 `<EvidencePanel>` on the grading
dock · C3 knowledge-approval gate for exam sources. These polish surfaces whose *content* is currently wrong —
they belong after E1, not before.

---

## 5. Scope decision (founder call)

| | **V1 — HITL cockpit** = E0+E1+E4.1/4.4 | **V2 — full product** = +E2+E3+E4+E5 |
|---|---|---|
| Teacher can | Batch-upload, have each sheet actually read, review and correct a per-question gradesheet with evidence, seal the validated version | + 30-sheet batch review, roster, rubric authoring, gradebook, export, overnight pre-grade, LMS intake |
| Data model | Unchanged | Education's first schema |
| Risk | Low, additive | Medium; P9·6.4 tenancy is a GA blocker for E5.3 |
| Rough size | ~2 weeks | ~5–6 weeks on top |

**Recommendation: V1 now.** It discharges the oldest documented gap (F1), applies the adopted HITL doctrine, and
makes the existing promise true. **Do not start E3 before E0** — a gradebook over an agent that cannot read the
sheet is a faster route to confidently wrong grades, and a wrong grade is the one output in this product that
damages a real person.

---

## 6. Invariants (from AGENTS.md §2, ADR-0004, ADR-0005, DESIGN-V2 §6)

1. **Mint-only.** No Education tool performs its own side effect; landing stays `POST /agent/approve`.
2. **The frozen 10-kind union never widens.** E1/E3 add *fields*, never `action_kind`s.
3. **Edu⟂Corp.** Every new table `(tenant_id, product)`-keyed; every new read endpoint derives product from the
   run binding. `separation.smoke.mjs` extended **with** each addition, both directions.
4. **On-prem.** Student work is the most sensitive data in the product.
5. **Fail-closed.** Missing rubric / unreadable sheet / unbound student → clarify, never guess.
6. **UNTRUSTED fencing.** Submissions are adversarial input — same fence + `scan_threats()` the email tools use.
7. **TRUST law.** Deterministic extractors own bboxes; the VLM never draws one. Grading evidence cites
   ingest-owned rectangles.
8. **No evidence → no grade** (ACTION-LAYER §4, adopted here).

---

## 7. Verification

```bash
cd projects/shinrai/BE && npm run typecheck && node tests/record-executors.smoke.mjs && node tests/separation.smoke.mjs && node tests/moat-loop.smoke.mjs
```

```bash
bash ops/ws-product-deploy.sh && python ops/ws-capability-verify.py --live
```

Then browser-verify on `https://shinrai.shristyverse.com/education/grading` and `/education/exams`. Per the
standing rule, Education UI work is not done until committed, pushed, WS-deployed and seen on the live
product-scoped URL — the Mac/Windows box is a thin dev terminal only.

---

## 8. Open questions for the founder

1. **V1 or V2?** (§5) — decides whether Education gets its first schema.
2. **Confirm the HITL pivot for Education** (§3). It is already adopted doctrine for Factory; extending it is a
   product decision, not an engineering one.
3. **Who is the pilot?** A JA high school grading handwritten 国語 essays and a cram school grading typed maths
   worksheets need different accuracy work. E4.2's corpus should come from the real pilot — JMMLU/IgakuQA are a
   floor, not a substitute.
4. **Multi-tenant Education?** If yes, P9·6.4 (per-product memory/skills) is a **GA blocker** and E5.3 must wait.
5. **Close the doc drift?** `ADR-0005`'s `SHINRAI_ALLOWED_PRODUCTS` and `ARCHITECTURE-PRODUCT-SPLIT.md`'s
   `compose.education.yml` are documented as built but do not exist. Either build them or mark them planned —
   right now the docs overstate the SKU boundary.
