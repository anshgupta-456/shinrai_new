"""Runs API tests (auth + lifecycle)."""

from __future__ import annotations

import pytest
from sil.api.events import handle_run_events
from sil.api.runs import handle_cancel_run, handle_create_run, handle_get_run
from sil.runstore import InMemoryRunStore

from tests.helpers.fake_spark import FakeSparkClient


def _body(message: str = "hello") -> dict[str, object]:
    return {
        "session": {
            "tenant_id": "t1",
            "product": "corporate",
            "user_id": "u1",
            "auth_scopes": ["chat:write"],
        },
        "ingress": {
            "message": message,
            "locale": "en",
            "attachments": [],
            "ui_surface": "chat",
            "mode_flags": {},
            "budget_hints": {},
        },
    }


def test_runs_require_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SIL_INTEL_TOKEN", raising=False)
    status, body = handle_create_run(_body(), auth_header="Bearer x", store=InMemoryRunStore())
    assert status == 401
    assert body["ok"] is False


def test_create_run_chat_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "tok")
    monkeypatch.setenv("SIL_INTENT_USE_SPARK", "0")
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.generate_text = "reply"
    status, body = handle_create_run(
        _body("hi there"),
        auth_header="Bearer tok",
        store=store,
        spark=spark,
    )
    assert status == 200
    assert body["ok"] is True
    run_id = str(body["run_id"])
    assert body["status"] == "completed"
    assert spark.generate_calls == 1

    st, snap = handle_get_run(run_id, auth_header="Bearer tok", store=store)
    assert st == 200
    assert snap["status"] == "completed"

    ev_st, ev = handle_run_events(run_id, auth_header="Bearer tok", store=store)
    assert ev_st == 200
    types = [e["type"] for e in ev["events"]]  # type: ignore[index]
    assert "intent" in types
    assert "plan" in types
    assert "done" in types


def test_cancel_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "tok")
    monkeypatch.setenv("SIL_INTENT_USE_SPARK", "0")
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    status, body = handle_create_run(
        _body(),
        auth_header="Bearer tok",
        store=store,
        spark=spark,
        execute=False,
    )
    assert status == 200
    run_id = str(body["run_id"])
    c_st, c_body = handle_cancel_run(run_id, auth_header="Bearer tok", store=store, spark=spark)
    assert c_st == 200
    assert c_body["status"] == "cancelled"
