"""Run lookups must not cross the tenant×product wall (invariant #3 / #5).

The shared SIL_INTEL_TOKEN authenticates Core, not a tenant. Before this,
`GET /intel/v1/runs/{id}`, its `/events` stream and `/cancel` took no namespace
at all, so any holder of the service token could read and cancel any run.
"""

from __future__ import annotations

import pytest
from sil.api.events import handle_run_events
from sil.api.runs import _CANCEL, handle_cancel_run, handle_create_run, handle_get_run
from sil.runstore import InMemoryRunStore

AUTH = "Bearer svc-token"
OWNER = {"tenant_id": "tenantA", "product": "corporate"}


@pytest.fixture(autouse=True)
def _token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "svc-token")


def _owned_run(store: InMemoryRunStore) -> str:
    body = {
        "session": {
            "tenant_id": "tenantA",
            "product": "corporate",
            "user_id": "alice",
            "auth_scopes": [],
        },
        "ingress": {"message": "Q3 restructuring plan", "ui_surface": "assistant"},
    }
    _, res = handle_create_run(body, auth_header=AUTH, store=store)
    return str(res["run_id"])


@pytest.mark.parametrize(
    ("tenant_id", "product"),
    [
        ("tenantB", "corporate"),  # foreign tenant
        ("tenantA", "education"),  # Edu⟂Corp wall
        ("tenantB", "education"),
    ],
)
def test_foreign_ns_cannot_read_run(tenant_id: str, product: str) -> None:
    store = InMemoryRunStore()
    run_id = _owned_run(store)
    for handler in (handle_get_run, handle_run_events):
        status, payload = handler(  # type: ignore[operator]
            run_id, auth_header=AUTH, store=store, tenant_id=tenant_id, product=product
        )
        assert status == 404
        assert payload["ok"] is False


def test_foreign_ns_cannot_cancel_run() -> None:
    store = InMemoryRunStore()
    run_id = _owned_run(store)
    status, _ = handle_cancel_run(
        run_id, auth_header=AUTH, store=store, tenant_id="tenantB", product="corporate"
    )
    assert status == 404
    run = store.get(run_id)
    assert run is not None
    assert run.status != "cancelled"


def test_owner_ns_still_reads_run() -> None:
    store = InMemoryRunStore()
    run_id = _owned_run(store)
    status, payload = handle_get_run(
        run_id, auth_header=AUTH, store=store, **OWNER
    )
    assert status == 200
    assert payload["run_id"] == run_id


def test_strict_mode_requires_ns(monkeypatch: pytest.MonkeyPatch) -> None:
    store = InMemoryRunStore()
    run_id = _owned_run(store)
    monkeypatch.setenv("SIL_REQUIRE_RUN_NS", "1")
    status, payload = handle_get_run(run_id, auth_header=AUTH, store=store)
    assert status == 401
    assert payload["error"]["code"] == "sil.auth.unbound_run_ns"  # type: ignore[index]
    assert handle_get_run(run_id, auth_header=AUTH, store=store, **OWNER)[0] == 200


def test_cancel_channel_does_not_leak() -> None:
    store = InMemoryRunStore()
    before = len(_CANCEL)
    for _ in range(5):
        _owned_run(store)
    assert len(_CANCEL) == before


def test_cancel_does_not_rewrite_terminal_status() -> None:
    """A finished run must not be relabelled 'cancelled' after the fact."""
    store = InMemoryRunStore()
    run_id = _owned_run(store)
    run = store.get(run_id)
    assert run is not None
    run.status = "completed"
    store.save(run)
    status, payload = handle_cancel_run(run_id, auth_header=AUTH, store=store, **OWNER)
    assert status == 200
    assert payload["status"] == "completed"
    assert store.get(run_id).status == "completed"  # type: ignore[union-attr]
