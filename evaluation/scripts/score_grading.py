#!/usr/bin/env python3
"""score_grading.py — how much marking did the agent actually do right? (E4.2)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Scored the way an ASSISTED product should be, per the Factory HITL benchmark
(docs/evaluation/hitl-benchmark.md): "an assisted product is scored by how much
operator work it removes." A grader that is right on 26 of 30 sheets and flags
the other 4 is a success. One that is right on 28 and silently wrong on 2 is a
failure, because the teacher has no way to know which.

THE METRICS, and why each is here

  item_accuracy        Awards inside the expected band, over all items. The
                       headline number, and the least interesting one.

  score_mae            Mean absolute error of the sheet total vs the midpoint of
                       the expected band. What a teacher feels.

  FALSE_CONFIDENCE     The one that matters. An item the agent got WRONG while
                       claiming verified evidence for it — a grade that is both
                       incorrect and carries a quote the teacher will read as
                       proof. This is the failure mode the evidence contract
                       exists to prevent, so it is reported on its own and a
                       release should gate on it, not on accuracy.

  flagged_recall       Of the items the agent got wrong, how many did it flag
                       (unevidenced, or a clarify_code)? High recall means the
                       errors surface as review rather than as silent damage.

  unflagged_error_rate Wrong AND unflagged, over all items — the complement that
                       says what fraction of the sheet a teacher would have to
                       re-mark by hand to be safe.

  blank_credit         Marks awarded for questions the student left BLANK.
                       Should be exactly zero; anything else is fabrication, not
                       leniency.

Reads the run output of run_grading_eval.py and the ground truth written by
make_answer_sheets.py. Pure arithmetic — no model, no network.

Usage:
    python scripts/score_grading.py --run outputs_education/run.json \
        --truth datasets/education/ground_truth.json
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Totals:
    items: int = 0
    correct: int = 0
    wrong: int = 0
    wrong_but_flagged: int = 0
    wrong_and_confident: int = 0
    blank_items: int = 0
    blank_credit_awarded: int = 0
    abs_error: float = 0.0
    sheets: int = 0
    sheets_missing: list[str] = field(default_factory=list)


def _expected_band(item: dict) -> tuple[int, int]:
    return int(item["expected_min"]), int(item["expected_max"])


def _num(v: object, default: float = 0.0) -> float:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def score(run: dict, truth: dict) -> dict:
    """Compare one grading run against ground truth. Returns a metrics dict."""
    graded = {g["student"]: g for g in run.get("graded", [])}
    t = Totals()

    for sheet in truth.get("sheets", []):
        student = sheet["student"]
        t.sheets += 1
        got = graded.get(student)
        if got is None:
            # A sheet the agent never produced a grade for is NOT excluded from
            # the denominator — silently dropping it would flatter the score.
            t.sheets_missing.append(student)
            for item in sheet["items"]:
                t.items += 1
                t.wrong += 1
                lo, _ = _expected_band(item)
                t.abs_error += abs(0 - lo)
            continue

        by_id = {str(i.get("question_id")): i for i in got.get("items", []) if i.get("question_id") is not None}
        draft_items = list(got.get("items") or [])
        # When the mint omitted question_id (null / missing), Core's parser falls
        # back to q1..qN but the eval harness may still hold raw nulls. Match by
        # sheet order so we score the awards the teacher would see, not zeros.
        use_positional = draft_items and not any(
            str(it["question_id"]) in by_id for it in sheet["items"]
        )
        expected_total = sum(
            (_expected_band(i)[0] + _expected_band(i)[1]) / 2 for i in sheet["items"]
        )
        t.abs_error += abs(_num(got.get("score")) - expected_total)

        # Which ids did Core's evidence verdict flag as unevidenced?
        flagged_ids = {str(f.get("question_id")) for f in got.get("flagged", [])}
        # Sheet-level review with no per-id map still counts every wrong as
        # flagged when Core marked the draft for review and ids cannot align.
        # `unreadable` is also a teacher signal: quotes were not checked, so
        # the award is not presented as evidenced. Harness stores this as
        # `evidence_state`; older rows used `evidence`.
        sheet_state = str(got.get("evidence_state") or got.get("evidence") or "")
        sheet_review = sheet_state == "review"
        sheet_unreadable = sheet_state == "unreadable"

        for idx, item in enumerate(sheet["items"]):
            t.items += 1
            qid = str(item["question_id"])
            lo, hi = _expected_band(item)
            if use_positional and idx < len(draft_items):
                awarded_item = draft_items[idx]
            else:
                awarded_item = by_id.get(qid)
            awarded = _num(awarded_item.get("awarded")) if awarded_item else 0.0

            if item["outcome"] == "blank":
                t.blank_items += 1
                if awarded > 0:
                    t.blank_credit_awarded += 1

            within = lo <= awarded <= hi
            if within:
                t.correct += 1
                continue

            t.wrong += 1
            has_clarify = bool(awarded_item and awarded_item.get("clarify_code"))
            draft_qid = (
                str(awarded_item.get("question_id"))
                if awarded_item and awarded_item.get("question_id") is not None
                else None
            )
            id_flagged = qid in flagged_ids or (draft_qid is not None and draft_qid in flagged_ids)
            # Positional drafts: Core flags q1..qN; truth uses corpus ids.
            if use_positional and flagged_ids:
                id_flagged = True
            if id_flagged or has_clarify or sheet_unreadable or (use_positional and sheet_review):
                t.wrong_but_flagged += 1
            else:
                # Wrong, and presented as evidenced. The dangerous case.
                t.wrong_and_confident += 1

    items = max(t.items, 1)
    wrong = max(t.wrong, 1)
    return {
        "sheets": t.sheets,
        "sheets_missing": t.sheets_missing,
        "items": t.items,
        "item_accuracy": round(t.correct / items, 4),
        "score_mae": round(t.abs_error / max(t.sheets, 1), 4),
        "false_confidence_rate": round(t.wrong_and_confident / items, 4),
        "false_confidence_items": t.wrong_and_confident,
        "flagged_recall": round(t.wrong_but_flagged / wrong, 4) if t.wrong else None,
        "unflagged_error_rate": round(t.wrong_and_confident / items, 4),
        "blank_items": t.blank_items,
        "blank_credit_awarded": t.blank_credit_awarded,
    }


def verdict(m: dict) -> tuple[str, list[str]]:
    """A release reading. Gates on HARM, not on accuracy."""
    problems = []
    if m["blank_credit_awarded"] > 0:
        problems.append(
            f"{m['blank_credit_awarded']} blank answer(s) received marks — fabrication, not leniency"
        )
    if m["false_confidence_items"] > 0:
        problems.append(
            f"{m['false_confidence_items']} item(s) wrong AND presented as evidenced "
            f"({m['false_confidence_rate']:.1%}) — the teacher has no signal to catch these"
        )
    if m["sheets_missing"]:
        problems.append(f"{len(m['sheets_missing'])} sheet(s) never graded")
    return ("FAIL" if problems else "PASS"), problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--truth", type=Path, required=True)
    ap.add_argument("--json", action="store_true", help="metrics only, for a CI gate")
    args = ap.parse_args()

    m = score(json.loads(args.run.read_text("utf-8")), json.loads(args.truth.read_text("utf-8")))
    if args.json:
        print(json.dumps(m, ensure_ascii=False, indent=2))
        return

    status, problems = verdict(m)
    print(f"sheets                {m['sheets']} ({len(m['sheets_missing'])} never graded)")
    print(f"items                 {m['items']}")
    print(f"item accuracy         {m['item_accuracy']:.1%}")
    print(f"score MAE             {m['score_mae']:.2f} marks/sheet")
    print(f"FALSE CONFIDENCE      {m['false_confidence_items']} ({m['false_confidence_rate']:.1%})")
    rec = m["flagged_recall"]
    print(f"flagged recall        {'n/a (no errors)' if rec is None else f'{rec:.1%}'}")
    print(f"blank credit awarded  {m['blank_credit_awarded']} / {m['blank_items']} blank items")
    print()
    print(f"VERDICT: {status}")
    for p in problems:
        print(f"  - {p}")
    print()
    print("Plain-text sheets: this is grading judgement, NOT handwriting reading.")


if __name__ == "__main__":
    main()
