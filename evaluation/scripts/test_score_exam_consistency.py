"""test_score_exam_consistency.py — E-015 false-alarm rate cannot flatter the check.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

``examConsistency`` raises ``key_disputed`` when a 2-of-3 majority disagrees
with the recorded key. The failure that matters is the FALSE ALARM: a teacher
who sees three wrong "questioned" flags on a correct paper will stop reading
the fourth. Unstable (the passes disagreed with each other) is a different
signal and must not inflate the rate. A missing verdict is not a clean bill.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from score_exam_consistency import score, verdict  # noqa: E402


def paper(**kwargs):
    row = {
        "checked": 0,
        "disputed": [],
        "unstable": [],
        "passes": 3,
        "gold_keys_correct": True,
    }
    row.update(kwargs)
    return row


def test_false_alarm_rate_is_disputed_over_checked_on_gold_correct_keys():
    m = score(
        {
            "papers": [
                paper(checked=8, disputed=[{"index": 3}]),
                paper(checked=2, disputed=[], unstable=[1]),
            ]
        }
    )
    assert m["checked"] == 10
    assert m["false_alarms"] == 1
    assert m["false_alarm_rate"] == 0.1
    assert m["unstable"] == 1
    assert verdict(m)[0] == "PASS"


def test_unstable_is_not_counted_as_a_false_alarm():
    m = score({"papers": [paper(checked=5, disputed=[], unstable=[1, 2, 3])]})
    assert m["false_alarms"] == 0
    assert m["false_alarm_rate"] == 0.0
    assert m["unstable"] == 3


def test_a_missing_verdict_is_not_a_clean_bill():
    m = score({"papers": [paper(checked=0, passes=0)]})
    assert m["abstained"] == 1
    assert m["checked"] == 0
    assert verdict(m)[0] == "FAIL"


def test_a_paper_whose_keys_are_not_gold_does_not_enter_the_rate():
    m = score(
        {
            "papers": [
                paper(checked=4, disputed=[{"index": 1}, {"index": 2}], gold_keys_correct=False),
                paper(checked=4, disputed=[]),
            ]
        }
    )
    assert m["checked"] == 4
    assert m["false_alarms"] == 0
    assert m["false_alarm_rate"] == 0.0
