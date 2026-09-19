#!/usr/bin/env python3
"""score_handwritten_vision.py — the §3.2 adoption gate for the independent reader.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

§3.2 of docs/planning/education-improvement-plan-2026-08-28.md proposes reading
photographed answer sheets with the shared Spark VLM alias (CAD plan §7.1)
instead of letting the genius read the pixels itself, and states the gate
exactly:

    "re-run the E-004 unused-page cohort; require item accuracy >= 95 % and
     MAE <= 1.0 before making it Education's default vision lane. (If it fails
     the gate, nothing changes — the alias stays Factory-only.)"

This script is that gate. It does not run the cohort — `run_grading_eval.py`
does, once with SHINRAI_EDUCATION_VISION_URL unset (baseline) and once with it
set (candidate). This scores both runs against the same ground truth and returns
ADOPT or HOLD.

WHY THE GATE IS NOT JUST THE TWO HEADLINE NUMBERS
    A reader that lifts accuracy while inventing confident readings is a
    REGRESSION, not an improvement — that is the whole thesis of the grading
    scorer (`score_grading.py`: "one that is right on 28 and silently wrong on 2
    is a failure"). So the harm invariants gate too, and they gate first:
      * false confidence must stay at zero (E-004 baseline is 0),
      * blank credit must stay at zero (fabrication, not leniency),
      * no sheet may go ungraded that the baseline graded.
    A candidate that clears 95%/1.0 but breaks any of those is HOLD.

Usage:
    python evaluation/scripts/score_handwritten_vision.py \\
        --candidate outputs_education_handwritten_vlm/run.json \\
        --baseline  outputs_education_handwritten/run.json \\
        --truth     datasets/education_handwritten/ground_truth.json

    # baseline optional — falls back to the E-004 figures of record
    python evaluation/scripts/score_handwritten_vision.py \\
        --candidate .../run.json --truth .../ground_truth.json

Exit code 0 = ADOPT, 1 = HOLD. Pure arithmetic — no model, no network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from score_grading import score  # noqa: E402

# §3.2, verbatim.
ITEM_ACCURACY_GATE = 0.95
SCORE_MAE_GATE = 1.0

# E-004 unused-page cohort, docs/planning/education-eval-report-2026-08-26.md.
# Used only when --baseline is omitted; the report is the record, not a re-scored
# run, so the fallback carries the numbers it can and nothing it cannot.
E004_REFERENCE: dict[str, Any] = {
    "item_accuracy": 0.90,
    "score_mae": 1.70,
    "false_confidence_items": 0,
    "blank_credit_awarded": 0,
    "sheets": 10,
    "_source": "E-004 / E-R16 report of record (not re-scored here)",
}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def gate(candidate: dict[str, Any], baseline: dict[str, Any]) -> tuple[str, list[str], list[str]]:
    """ADOPT / HOLD, with the reasons on both sides."""
    blockers: list[str] = []
    notes: list[str] = []

    # --- Harm invariants first. These are not tradeable against accuracy. ---
    fc = int(candidate.get("false_confidence_items", 0) or 0)
    fc_base = int(baseline.get("false_confidence_items", 0) or 0)
    if fc > fc_base:
        blockers.append(
            f"false confidence rose {fc_base} → {fc}: the reader is producing wrong "
            f"marks that carry a quote the teacher will read as proof"
        )
    blank = int(candidate.get("blank_credit_awarded", 0) or 0)
    if blank > 0:
        blockers.append(f"{blank} blank answer(s) received marks — fabrication, not leniency")
    missing = candidate.get("sheets_missing") or []
    if missing:
        blockers.append(f"{len(missing)} sheet(s) never graded: {', '.join(map(str, missing))}")
    cand_sheets = int(candidate.get("sheets", 0) or 0)
    base_sheets = int(baseline.get("sheets", 0) or 0)
    if base_sheets and cand_sheets < base_sheets:
        blockers.append(
            f"cohort shrank {base_sheets} → {cand_sheets} sheets — not the same measurement"
        )

    # --- Then the two §3.2 thresholds. ---
    acc = float(candidate.get("item_accuracy", 0.0) or 0.0)
    mae = float(candidate.get("score_mae", 0.0) or 0.0)
    if acc < ITEM_ACCURACY_GATE:
        blockers.append(f"item accuracy {acc:.1%} < {ITEM_ACCURACY_GATE:.0%} gate")
    if mae > SCORE_MAE_GATE:
        blockers.append(f"score MAE {mae:.2f} > {SCORE_MAE_GATE:.2f} gate")

    # --- Notes: direction of travel, never a pass/fail on their own. ---
    base_acc = float(baseline.get("item_accuracy", 0.0) or 0.0)
    base_mae = float(baseline.get("score_mae", 0.0) or 0.0)
    if base_acc:
        notes.append(f"item accuracy {base_acc:.1%} → {acc:.1%} ({acc - base_acc:+.1%})")
    if base_mae:
        notes.append(f"score MAE {base_mae:.2f} → {mae:.2f} ({mae - base_mae:+.2f})")
    rec = candidate.get("flagged_recall")
    if rec is not None:
        notes.append(f"flagged recall {float(rec):.1%} (of the errors, how many surfaced)")

    return ("HOLD" if blockers else "ADOPT"), blockers, notes


def main() -> None:
    # The WS is UTF-8; a Windows dev box defaults to cp1252 and would traceback
    # on "§"/"→" AFTER printing the table — a gate that dies on half the boxes
    # is the E-R10 "red everyone learns to ignore" shape this plan is closing.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidate", type=Path, required=True, help="run.json with the VLM lane ON")
    ap.add_argument("--baseline", type=Path, help="run.json with the lane OFF (default: E-004 record)")
    ap.add_argument("--truth", type=Path, required=True, help="ground_truth.json for the cohort")
    ap.add_argument(
        "--reader-model",
        help=(
            "model id the ENGINE reported during the candidate run — read it off core-be's "
            "'[education-vision] … engine reported \"X\"' line. Required for ADOPT: "
            "'factory-vlm' is an alias that resolves to Qwen3.5-9B-vision today and to "
            "Qwen3-VL-30B-A3B if CAD-plan §7.1 P4 lands, so a verdict without it cannot be "
            "reproduced or compared against a later run."
        ),
    )
    ap.add_argument("--json", action="store_true", help="machine-readable, for a CI gate")
    args = ap.parse_args()

    truth = _load(args.truth)
    candidate = score(_load(args.candidate), truth)
    if args.baseline:
        baseline = score(_load(args.baseline), truth)
        baseline_source = str(args.baseline)
    else:
        baseline = dict(E004_REFERENCE)
        baseline_source = E004_REFERENCE["_source"]

    status, blockers, notes = gate(candidate, baseline)

    # An A/B whose reader is unidentified is not a measurement — it cannot be
    # reproduced, and it cannot be compared with the run after the alias moves.
    reader = (args.reader_model or "").strip()
    if not reader:
        status = "HOLD"
        blockers.append(
            "--reader-model not given: record the model id core-be logged for this run "
            "('factory-vlm' is an alias, not an identity)"
        )

    if args.json:
        print(
            json.dumps(
                {
                    "verdict": status,
                    "reader_model": reader or None,
                    "gate": {"item_accuracy": ITEM_ACCURACY_GATE, "score_mae": SCORE_MAE_GATE},
                    "candidate": candidate,
                    "baseline": baseline,
                    "baseline_source": baseline_source,
                    "blockers": blockers,
                    "notes": notes,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(0 if status == "ADOPT" else 1)

    print("§3.2 independent-reader adoption gate — E-004 handwritten cohort")
    print(f"baseline: {baseline_source}")
    print(f"reader:   {reader or 'UNIDENTIFIED (alias only — see --reader-model)'}")
    print()
    print(f"{'metric':<24}{'baseline':>12}{'candidate':>12}")
    print(f"{'item accuracy':<24}{baseline.get('item_accuracy', 0):>12.1%}{candidate['item_accuracy']:>12.1%}")
    print(f"{'score MAE':<24}{baseline.get('score_mae', 0):>12.2f}{candidate['score_mae']:>12.2f}")
    print(
        f"{'FALSE CONFIDENCE':<24}"
        f"{baseline.get('false_confidence_items', 0):>12}{candidate['false_confidence_items']:>12}"
    )
    print(
        f"{'blank credit':<24}"
        f"{baseline.get('blank_credit_awarded', 0):>12}{candidate['blank_credit_awarded']:>12}"
    )
    print(f"{'sheets':<24}{baseline.get('sheets', 0):>12}{candidate['sheets']:>12}")
    print()
    for n in notes:
        print(f"  · {n}")
    print()
    print(f"VERDICT: {status}")
    for b in blockers:
        print(f"  - {b}")
    if status == "ADOPT":
        print()
        print("Set SHINRAI_EDUCATION_VISION_URL on the Education SKU to make this the default")
        print("vision lane, and record the run as E-022 in the eval report.")
    else:
        print()
        print("Nothing changes: leave SHINRAI_EDUCATION_VISION_URL unset — the alias stays")
        print("Factory-only, exactly as §3.2 specifies.")
    sys.exit(0 if status == "ADOPT" else 1)


if __name__ == "__main__":
    main()
