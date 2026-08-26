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

Remaining live measurement: **E-015** (exam `key_disputed` false-alarm rate).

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

## What is still open (Education)

| ID | Sev | Why it is still open |
|----|-----|----------------------|
| E-015 | S3 | Exam answer-key cross-check (`key_disputed`) false-alarm rate is unmeasured |
| E-001 / E-012 | S2 | Local-first `openNs` on shared ingest/meetings spines |
| E-005 | S3 | Teacher corrections still round-trip through the model |
| E-006 | S3 | Exam answerability from source is unchecked |
| E-017 | S3 | Per-persona toolsets need a vendored gateway change |

Moat held on every live run: Core never auto-sealed a grade.
