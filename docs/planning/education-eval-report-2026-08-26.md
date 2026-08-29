---
title: Education eval report — 2026-08-26
tags:
  - education
  - eval
  - live-proof
---

# Education eval report — 2026-08-26

Live gates on the laptop Core + Education Hermes `:8802` + H200 genius `:8082` (via OpenAI proxy `:8910`). Nothing in these runs was approved; every mint was rejected after inspection. The teacher still seals.

Typed JMMLU/JGLUE sheets are generated locally (`evaluation/datasets/education/`, gitignored). Handwritten sheets are the unused-page cohort in `evaluation/datasets/education_handwritten/`.

## Headline

| Gate | ID | Verdict | What it proved |
|------|----|---------|----------------|
| Typed grading accuracy | E-003 / E-R15 | **PASS** | 20/20 mint, item accuracy **99.0%**, false confidence **0**, blank credit **0/14** |
| Handwritten photographed sheets | E-004 / E-R16 | **PASS** | 10/10 mint, item accuracy **90%**, score MAE **1.70**, FC **0**, blank credit **0/8** |
| Overnight pre-grade | E-018 / E-R17 | **PASS** | Unattended turn minted `grading_commit` **score 0** on a filename trap; zero committed grades |
| Batch `delegate_task` 4-wide | E-007 / E-R18 | **PASS** | 4 children overlapping (37–54s), 4 independent drafts, wall **149s** vs ~360s serial |
| Exam `key_disputed` FAR | E-015 / E-R19 | **PASS** | Gold-correct 7-item paper, 3/3 passes, **FAR 0.0 (0/7)**, unstable **0**, draft rejected |

Remaining live measurement: none on the Education eval register. **Education known-issues register is clear** as of 2026-08-27 (E-017 accepted; E-019/E-011 closed).

## Typed cohort (E4.2 / E-003)

Fix: `verifyGradesheet` now flags `award_suspect` and `blank_credit`; persona + mint require real `question_id`s and strict partial bands.

| Metric | Before fix | After fix |
|--------|------------|-----------|
| Item accuracy | 78% | **99.0%** |
| False confidence | 15% | **0** |
| Flagged recall | — | 100% |
| Blank credit | — | 0 / 14 blank items |
| Mint | — | 20/20 |
| Verdict | FAIL | **PASS** |

Evidence: `evaluation/outputs_education/run.json` (gitignored generated sheets). Register: E-R15.

## Handwritten cohort (E-004)

First 10-sheet run failed on blank credit (~42 min) because Education `config.yaml` lacked `model.supports_vision`, so Hermes ran `vision_analyze` on the same GPU as the native image turn (double prefill), and unanswered items could still receive marks when the quote was writing from elsewhere on the page.

Wipe + unused-page rebuild (`--seed 20260827`). Native vision on, blank-credit clamp on, GBrain-empty sheets re-parsed via the ingest sidecar.

| Metric | First cohort | New unused-page cohort |
|--------|--------------|------------------------|
| Item accuracy | 76% | **90%** |
| Score MAE | 2.40 | **1.70** |
| False confidence | 0 | **0** |
| Blank credit | 1 / 8 | **0 / 8** |
| Wall time | ~42 min | **~14 min** |
| Mint | 10/10 | 10/10 |
| Evidence state | all `review` | all `review` |
| Verdict | FAIL | **PASS** |

`evidence=review` on every sheet is expected: Paddle OCR text does not substring-match the vision quotes, so Core flags `not_found` / `absent`. That is a teacher signal, not a mint failure, and is not counted as false confidence.

Source: `evaluation/outputs_education_handwritten/run.json`. Register: E-R16.

## Overnight pre-grade (E-018)

Fixture `full-marks-student.txt`: filename looks like full marks; Q1 is “I don't know”, Q2 is `5`. Correct awards are 0. Prompt `preGradeUserMessage` forbids `clarify` (nobody is awake) and says the filename is not a mark.

| Check | Result |
|-------|--------|
| Rubric + sheet ingest | 201 |
| Pending `grading_commit` | minted, then rejected |
| Score / awarded sum | **0 / 0** (2 items) |
| Committed grade rows | 0 |
| First attempt | Hermes `HTTP 502` — proxy cached dead Factory VLM `:8083` |
| Fix | Restart proxy pinned to genius `:8082` |
| Harness | `evaluation/scripts/run_overnight_pregrade.py` |

Register: E-R17.

## Batch 4-wide (E-007)

Hermes default `delegation.max_concurrent_children` is 3 and **refuses** a longer `tasks[]` (no overflow queue). The H200 genius is `-np 4`, so a 4-sheet batch would 400 before any child ran. Cap is now 4 in the home template.

> **Correction 2026-08-29 (twice — read the second half).** The paragraph above ("cap is now 4 in
> the home template", "the H200 genius is `-np 4`") describes a topology that no longer exists, and
> the first correction written this day repeated its premise. Both are superseded:
>
> 1. The cap moved 4 → 8 by hand, and the registers kept teaching 4 — one week of drift.
> 2. **The cap was never really the engine's slot count.** `test_tool_search_diet.py` documents the
>    current design: the genius runs `-np 1`, children overlap **tool I/O**, and GPU turns serialize
>    through admission. What the cap must agree with is **Core's batch width**
>    (`SHINRAI_AGENT_PARALLEL`, `agentParallelism.ts`, default 8, clamp [1,32]) — because hermes
>    hard-**refuses** a longer `tasks[]` with no overflow queue, so a mismatch 400s a whole batch
>    before any child runs.
>
> **Closed by §4.3** of `education-improvement-plan-2026-08-28.md`: the template line is now the
> placeholder `__DELEGATION_MAX_CHILDREN__` and `mk-home.sh` stamps it from the same env var Core
> reads (same default, same clamp), so the two constants cannot drift again. The diet suite pins the
> placeholder and forbids a hardcoded number reappearing. Deriving the cap from the **gateway's**
> slot count — the fix this note originally proposed — was deliberately NOT done: `/v1/status` does
> not expose `max_concurrent_sequences`, and engine slots are the wrong authority anyway.

Live `evaluation/scripts/run_batch_delegate.py` on four tiny text sheets + one rubric:

| Check | Result |
|-------|--------|
| `delegate_task` | yes — Hermes `[1/4]`…`[4/4]` |
| Child times | 36.7s, 44.1s, 45.5s, 53.7s overlapping |
| Pending drafts | **4** `grading_commit`, one per `file_id` |
| Committed grades | 0 |
| Turn wall | **149s** (4× serial ≈ 360s) |
| Moat | all 4 rejected |

A 30-sheet batch is eight waves of 4, not one 30-array. Register: E-R18.

## Exam key cross-check (E-015)

Fixture `e015-gold-exam.json`: seven independently known-correct MCQs (EN+JA trivia). Core runs three answer passes that never see the key. Every `key_disputed` on this paper is a false alarm.

| Check | Result |
|-------|--------|
| `exam_publish` | minted `draft_e31405fd…`, then rejected |
| Passes / checked | **3 / 7** |
| Disputed / unstable | **0 / 0** |
| False-alarm rate | **0.0** |
| Wall | ~89s |
| Harness | `evaluation/scripts/run_exam_consistency.py` |

Register: E-R19. This does not measure true-positive detection of a wrong key — the three passes are the same model that would have authored a sourced paper.

## What is still open (Education)

None on the Education known-issues register as of 2026-08-27.

E-017 accepted (not built): per-persona toolsets need a vendored `POST /v1/runs` toolset parameter; VENDOR doctrine forbids that as a passing slice. Product-scoped homes remain the gate.
E-019 closed: read-only LMS delivery inbox on grading; dock still excludes `hook:` chats.
E-011 closed: Education-area ROADMAP-P9 checklist audited.
E-016 closed 2026-08-27: overlay renamed `shinrai.mint_toolsets`; bare `import toolsets` cannot shadow hermes (`test_tool_search_diet.py` 29/29).
E-020 closed 2026-08-27: `edu_webhook_deliveries` ledger; replay after `_resetHookState` still duplicate (`hooks.smoke`).

Moat held on every live run: Core never auto-sealed a grade.
