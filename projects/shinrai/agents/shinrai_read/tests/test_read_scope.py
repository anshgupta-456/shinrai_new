"""A project page's turn on the Hermes runtime: the read tools carry Core's read scope.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Core gives a Corporate project turn a read scope (BE lib/projects/readScope.ts) in the run body; the runtime binds it
per run and every read sends it back as ``x-shinrai-read-scope``, so Core answers from that project only. Pinned: a
valid scope is sent; no scope sends nothing (an ordinary turn, unchanged); a scope that cannot be passed on is sent as
an unusable value Core refuses — the reads fail instead of reading the whole mailbox; one run's scope does not survive
into the next run's body.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from shinrai import runtime_hooks
    from shinrai_read.tools import _read
except Exception as exc:  # hermes tree not importable here
    pytest.skip(f"hermes tree unavailable: {exc}", allow_module_level=True)

SCOPE = "rs_" + "ab" * 16


@pytest.fixture
def sent(monkeypatch):
    """Capture the headers of every read; the run is bound to tenant-a / corporate."""
    seen: list[dict] = []

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        seen.append({k.lower(): v for k, v in req.header_items()})
        return _Resp(json.dumps({"threads": []}).encode())

    monkeypatch.setenv("SHINRAI_RUNTIME_SERVICE_KEY", "k" * 48)
    monkeypatch.setenv("SHINRAI_PRODUCT", "corporate")
    monkeypatch.setattr(_read, "_ctx", lambda: ("tenant-a", "corporate"))
    monkeypatch.setattr(_read.urllib.request, "urlopen", fake_urlopen)
    return seen


def _run(body: dict) -> None:
    runtime_hooks.configure_session_from_run_body(body)


def test_a_project_turn_sends_its_scope_on_every_read(sent):
    _run({"input": "x", "read_scope": SCOPE})
    _read.core_read("inbox/threads", {"limit": 5})
    _read.core_read("inbox/search", {"q": "budget"})
    assert [h.get("x-shinrai-read-scope") for h in sent] == [SCOPE, SCOPE]


def test_an_ordinary_turn_sends_no_scope_and_a_scope_does_not_outlive_its_run(sent):
    _run({"input": "x", "read_scope": SCOPE})
    _run({"input": "next run, no scope"})
    _read.core_read("inbox/threads")
    assert "x-shinrai-read-scope" not in sent[0]


@pytest.mark.parametrize("bad", [42, "rs_short", "RS_" + "ab" * 16, "rs_" + "ab" * 16 + "\r\nx-shinrai-tenant: other", ["rs_x"]])
def test_a_scope_that_cannot_be_passed_on_narrows_to_nothing_never_widens(sent, bad):
    _run({"input": "x", "read_scope": bad})
    _read.core_read("inbox/threads")
    # Core refuses this value as malformed (403): the read fails rather than seeing the whole mailbox.
    assert sent[0].get("x-shinrai-read-scope") == "rs_unusable"
