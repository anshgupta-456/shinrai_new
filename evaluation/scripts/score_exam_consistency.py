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
    return {
        "gold_papers": gold_papers,
        "checked": checked,
        "false_alarms": false_alarms,
        "false_alarm_rate": None if rate is None else round(rate, 4),
        "unstable": unstable,
        "abstained": abstained,
    }


def verdict(m: dict) -> tuple[str, list[str]]:
    problems = []
    if m["abstained"] or m["checked"] == 0:
        problems.append(
            f"{m['abstained']} gold paper(s) produced no verdict — not a clean bill"
        )
    rate = m["false_alarm_rate"]
    if rate is not None and rate > FAR_GATE:
        problems.append(
            f"false-alarm rate {rate:.1%} exceeds {FAR_GATE:.0%} "
            f"({m['false_alarms']}/{m['checked']} disputed on known-correct keys)"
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
    print(f"verdict               {status}")
    for p in problems:
        print(f"  - {p}")


if __name__ == "__main__":
    raise SystemExit(main())
