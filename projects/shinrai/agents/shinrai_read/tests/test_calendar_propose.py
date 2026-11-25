"""calendar_propose on the Hermes runtime: free slots fill each free stretch, and the busy read asks for every event.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Live 2026-11-24: a Thursday with no events, two one-hour slots asked for, and only 09:00-10:00 came back — the model told
the user "the calendar only returned one available slot". A free stretch now gives every slot it holds, back to back.
The read asks Core for ``busy=1``: inside a project chat Core then still returns every event's start and end, because a
slot is free only if NO meeting holds it (the harness gateway's ``proposeSlots`` does the same arithmetic).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from shinrai_read.tools import calendar_tools
except Exception as exc:  # hermes tree not importable here
    pytest.skip(f"hermes tree unavailable: {exc}", allow_module_level=True)


def _propose(monkeypatch, events, **kw):
    asked: list[dict] = []

    def fake_read(path, params=None):
        asked.append({"path": path, **(params or {})})
        return {"events": events}

    monkeypatch.setattr(calendar_tools, "core_read", fake_read)
    out = json.loads(
        calendar_tools._calendar_propose("2026-11-26T00:00+05:30", "2026-11-27T00:00+05:30", **kw)
    )
    return out, asked


def _starts(out):
    return [p["starts_at"][11:16] for p in out["proposals"]]


def test_an_empty_day_offers_more_than_its_first_hour(monkeypatch):
    out, asked = _propose(monkeypatch, [], max_slots=2)
    assert out["proposals"] == [
        {"starts_at": "2026-11-26T09:00+05:30", "ends_at": "2026-11-26T10:00+05:30"},
        {"starts_at": "2026-11-26T10:00+05:30", "ends_at": "2026-11-26T11:00+05:30"},
    ]
    assert asked == [{"path": "calendar/events", "from": "2026-11-26T00:00+05:30", "to": "2026-11-27T00:00+05:30", "busy": 1}]


def test_slots_fill_the_stretches_around_a_meeting(monkeypatch):
    meeting = [{"starts_at": "2026-11-26T11:30+05:30", "ends_at": "2026-11-26T16:00+05:30"}]
    out, _ = _propose(monkeypatch, meeting, max_slots=10)
    assert _starts(out) == ["09:00", "10:00", "16:00", "17:00"]
    assert out["based_on_events"] == 1


def test_max_slots_still_caps_the_list(monkeypatch):
    out, _ = _propose(monkeypatch, [], max_slots=3)
    assert _starts(out) == ["09:00", "10:00", "11:00"]
