"""score_exam_consistency.py — E-015 false-alarm rate of exam key_disputed.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

On papers whose keys are independently known-correct, a ``key_disputed`` flag
is a false alarm. Unstable (the three passes did not agree with each other)
is a different signal and is counted separately. A missing verdict is not a
clean bill of health — that is how this check would flatter itself.

    python scripts/score_exam_consistency.py --run outputs_education_exam/run.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


# A teacher can absorb about one wrong flag in seven. Above that they stop
# reading the rest, which is the failure mode E-015 exists to measure.
FAR_GATE = 0.15

# §3.3 (education-improvement-plan-2026-08-28): FAR without TPR is half a
# metric. On papers whose keys are SEEDED WRONG, a key must be caught by the
# genius majority (``disputed``) or the independent fast-lane
# (``independent_disputed``). Gate ≥ 5/7 detected.
TPR_GATE = 5 / 7


def _as_list(value) -> list:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def score(run: dict) -> dict:
    checked = 0
    false_alarms = 0
    unstable = 0
    abstained = 0
    gold_papers = 0
    for paper in run.get("papers") or []:
        if not paper.get("gold_keys_correct", True):
            continue
        gold_papers += 1
        passes = int(paper.get("passes") or 0)
        n_checked = int(paper.get("checked") or 0)
        if passes <= 0 or n_checked <= 0:
            abstained += 1
            continue
        checked += n_checked
        false_alarms += len(_as_list(paper.get("disputed")))
        unstable += len(_as_list(paper.get("unstable")))
    rate = (false_alarms / checked) if checked else None

    # §3.3 — seeded wrong-key papers (gold_keys_correct: False). A wrong key is
    # DETECTED when its index appears in ``disputed`` (genius majority) or
    # ``independent_disputed`` (fast-lane). Correct items on the same paper
    # that get disputed are false alarms, counted separately from the gold FAR
    # so the two measurements never launder each other.
    def _indices(rows) -> set:
        out = set()
        for d in _as_list(rows):
            if isinstance(d, dict) and d.get("index") is not None:
                out.add(int(d["index"]))
        return out

    wrong_papers = 0
    wrong_abstained = 0
    wrong_total = 0
    wrong_detected = 0
    mixed_checked = 0
    mixed_false_alarms = 0
    for paper in run.get("papers") or []:
        if paper.get("gold_keys_correct", True):
            continue
        wrong_papers += 1
        passes = int(paper.get("passes") or 0)
        n_checked = int(paper.get("checked") or 0)
        if passes <= 0 or n_checked <= 0:
            wrong_abstained += 1
            continue
        wrong_idx = {int(i) for i in _as_list(paper.get("wrong_key_indices"))}
        disputed_idx = _indices(paper.get("disputed")) | _indices(paper.get("independent_disputed"))
        wrong_total += len(wrong_idx)
        wrong_detected += len(wrong_idx & disputed_idx)
        mixed_checked += max(0, n_checked - len(wrong_idx))
        mixed_false_alarms += len(disputed_idx - wrong_idx)
    tpr = (wrong_detected / wrong_total) if wrong_total else None

    return {
        "gold_papers": gold_papers,
        "checked": checked,
        "false_alarms": false_alarms,
        "false_alarm_rate": None if rate is None else round(rate, 4),
        "unstable": unstable,
        "abstained": abstained,
        "wrong_key_papers": wrong_papers,
        "wrong_keys_seeded": wrong_total,
        "wrong_keys_detected": wrong_detected,
        "true_positive_rate": None if tpr is None else round(tpr, 4),
        "wrong_abstained": wrong_abstained,
        "mixed_checked": mixed_checked,
        "mixed_false_alarms": mixed_false_alarms,
    }


def verdict(m: dict) -> tuple[str, list[str]]:
    problems = []
    # Gold half (FAR) — only judged when gold papers are in the run.
    if m["gold_papers"] and (m["abstained"] or m["checked"] == 0):
        problems.append(
            f"{m['abstained']} gold paper(s) produced no verdict — not a clean bill"
        )
    rate = m["false_alarm_rate"]
    if rate is not None and rate > FAR_GATE:
        problems.append(
            f"false-alarm rate {rate:.1%} exceeds {FAR_GATE:.0%} "
            f"({m['false_alarms']}/{m['checked']} disputed on known-correct keys)"
        )
    # Wrong-key half (TPR) — only judged when seeded papers are in the run.
    # An absent measurement is reported as absent, never as passing.
    if m.get("wrong_key_papers"):
        if m.get("wrong_abstained") or m.get("wrong_keys_seeded", 0) == 0:
            problems.append(
                f"{m.get('wrong_abstained', 0)} wrong-key paper(s) produced no "
                "verdict — TPR not measured, not a clean bill"
            )
        tpr = m.get("true_positive_rate")
        if tpr is not None and tpr < TPR_GATE:
            problems.append(
                f"true-positive rate {tpr:.1%} below {TPR_GATE:.1%} "
                f"({m.get('wrong_keys_detected', 0)}/{m.get('wrong_keys_seeded', 0)} "
                "seeded wrong keys caught)"
            )
    return ("FAIL" if problems else "PASS"), problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    m = score(json.loads(args.run.read_text(encoding="utf-8")))
    if args.json:
        print(json.dumps(m, ensure_ascii=False, indent=2))
        return
    status, problems = verdict(m)
    print(f"gold papers           {m['gold_papers']} ({m['abstained']} no verdict)")
    print(f"checked items         {m['checked']}")
    print(f"false alarms          {m['false_alarms']}")
    rate = m["false_alarm_rate"]
    print(f"false-alarm rate      {rate:.1%}" if rate is not None else "false-alarm rate      n/a")
    print(f"unstable              {m['unstable']}")
    print(f"wrong-key papers      {m['wrong_key_papers']} ({m['wrong_abstained']} no verdict)")
    print(f"wrong keys caught     {m['wrong_keys_detected']}/{m['wrong_keys_seeded']}")
    tpr = m["true_positive_rate"]
    print(f"true-positive rate    {tpr:.1%}" if tpr is not None else "true-positive rate    n/a")
    print(f"mixed false alarms    {m['mixed_false_alarms']} (of {m['mixed_checked']} correct items on seeded papers)")
    print(f"verdict               {status}")
    for p in problems:
        print(f"  - {p}")


if __name__ == "__main__":
    raise SystemExit(main())
