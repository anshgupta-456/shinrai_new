"""Hermes read tools give the model local times, and each mail's age — the same as the harness gateway does.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

2026-11-17 the gateway's tools stopped passing Core's UTC times through (the model converted them itself, wrongly, and
differently each run); 2026-11-25 they added how long ago each mail was sent. Hermes — the rollback runtime, and
Education's and Factory's — still passed UTC. The zone here is Asia/Tokyo on purpose: the laptop and the server are both
in India, so a zone that never reached the tools would pass by coincidence in Asia/Kolkata.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    import tools.registry  # noqa: F401 — Hermes itself; without it the read tools cannot load
except Exception as exc:  # hermes tree not importable here
    pytest.skip(f"hermes tree unavailable: {exc}", allow_module_level=True)

# Not guarded: a missing or broken module of ours must FAIL here, never read as "Hermes unavailable".
from shinrai_read.tools import _time, calendar_tools, email_tools  # noqa: E402

NOW = datetime(2026, 11, 25, 10, 30, tzinfo=timezone.utc)  # Wednesday 25 Nov, 19:30 in Tokyo


@pytest.fixture
def tokyo(monkeypatch):
    monkeypatch.setenv("SHINRAI_TIME_ZONE", "Asia/Tokyo")
    monkeypatch.setattr(_time, "now", lambda: NOW)


def _with(monkeypatch, module, data):
    monkeypatch.setattr(module, "core_read", lambda path, params=None: data)


def test_mail_times_are_local_with_the_days_since_sent(monkeypatch, tokyo):
    mails = [
        {"message_id": "m1", "thread_id": "t1", "from_addr": "info@tndrr.in", "sent_at": "2026-11-22T06:26:00Z", "snippet": "Your interview today"},
        {"message_id": "m2", "thread_id": "t2", "from_addr": "a@b.c", "sent_at": "2026-11-24T20:30:00Z", "snippet": "x"},
    ]
    _with(monkeypatch, email_tools, {"messages": mails})
    out = json.loads(email_tools._email_search("interview"))
    first, second = out["messages"]
    assert first["sent_at"] == "2026-11-22T15:26+09:00"
    assert first["sent"] == "Sunday, 22 Nov 2026 — 3 days before today"
    assert second["sent"] == "Wednesday, 25 Nov 2026 — today", "counted in the user's zone, not in UTC"
    assert "relative to the day that message was sent" in out["dates"]
    assert "2026-11-22T06:26" not in json.dumps(out), "the UTC value is not sent beside the local one"

    _with(monkeypatch, email_tools, {"thread": {"thread_id": "t1", "subject": "x"}, "messages": [mails[0]]})
    read = json.loads(email_tools._email_read("t1"))
    assert read["messages"][0]["sent"] == "Sunday, 22 Nov 2026 — 3 days before today"
    assert "dates" in read

    _with(monkeypatch, email_tools, {"threads": [{"thread_id": "t1", "subject": "x", "last_message_at": "2026-11-24T06:00:00Z"}]})
    lst = json.loads(email_tools._email_list())
    assert lst["threads"][0]["last_message_at"] == "2026-11-24T15:00+09:00"
    assert lst["threads"][0]["last_message"] == "Tuesday, 24 Nov 2026 — yesterday"


def test_calendar_times_are_local_with_the_local_weekday(monkeypatch, tokyo):
    # The live case of 2026-11-17: 21:00Z is the NEXT morning in Asia (02:30 in India, 06:00 in Tokyo).
    _with(monkeypatch, calendar_tools, {"events": [
        {"event_id": "e1", "title": "Review", "starts_at": "2026-11-18T21:00:00Z", "ends_at": "2026-11-18T21:45:00Z"},
        {"event_id": "e2", "title": "Holiday", "starts_at": "2026-11-23", "ends_at": "2026-11-24"},
    ]})
    out = json.loads(calendar_tools._calendar_list("2026-11-16T00:00:00Z", "2026-11-30T00:00:00Z"))
    review, holiday = out["events"]
    assert (review["starts_at"], review["ends_at"], review["weekday"]) == ("2026-11-19T06:00+09:00", "2026-11-19T06:45+09:00", "Thursday")
    assert (holiday["starts_at"], holiday["weekday"]) == ("2026-11-23", "Monday"), "an all-day date is left as it is"
    assert "local time" in out["times"]


def test_an_unknown_zone_falls_back_to_the_machine_zone(monkeypatch):
    monkeypatch.setenv("SHINRAI_TIME_ZONE", "Not/AZone")
    iso = _time.local_iso("2026-11-18T21:00:00Z", _time.user_zone())
    assert iso[:4] == "2026" and (iso.endswith(":00") or iso.endswith(":30")) and ("+" in iso[10:] or "-" in iso[10:])
    assert _time.local_iso("2026-11-18T21:00:00", _time.user_zone()) == "2026-11-18T21:00:00", "no offset: left alone"


def test_a_search_that_finds_nothing_says_it_is_no_evidence_of_absence(monkeypatch, tokyo):
    # Live 2026-11-26: "rejected" found nothing, and the answer said no company had rejected the user; four had.
    _with(monkeypatch, email_tools, {"messages": []})
    out = json.loads(email_tools._email_search("rejected"))
    assert out["count"] == 0
    assert out["note"] == email_tools.SEARCH_FOUND_NOTHING
    assert "not evidence that no such mail exists" in out["note"] and "email_list" in out["note"]
    one = {"message_id": "m", "thread_id": "t", "from_addr": "a@b.c", "sent_at": "2026-11-24T06:00:00Z", "snippet": "x"}
    _with(monkeypatch, email_tools, {"messages": [one]})
    assert "note" not in json.loads(email_tools._email_search("x"))
