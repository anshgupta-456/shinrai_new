"""Design §24 — rate limits at SIL ingress, above Spark admission.

Spark admission protects the GPU. It does not stop one tenant from opening
unbounded SIL runs, each pinning a thread, a RunStore transaction and a slot.
"""

from __future__ import annotations

import pytest
from sil.api.ratelimit import (
    RateLimiter,
    enforce_ingress_rate_limit,
    rate_limit_enabled,
    reset_rate_limiter_for_tests,
)
from sil.api.runs import handle_create_run
from sil.errors import ValidationError
from sil.runstore import InMemoryRunStore

AUTH = "Bearer svc-token"


@pytest.fixture(autouse=True)
def _token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_INTEL_TOKEN", "svc-token")


def _body(tenant: str = "tenantA", product: str = "corporate") -> dict:
    return {
        "session": {
            "tenant_id": tenant,
            "product": product,
            "user_id": "alice",
            "auth_scopes": [],
        },
        "ingress": {"message": "hello", "ui_surface": "assistant"},
    }


def test_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SIL_RATE_LIMIT", raising=False)
    assert rate_limit_enabled() is False
    store = InMemoryRunStore()
    for _ in range(30):
        status, _ = handle_create_run(_body(), auth_header=AUTH, store=store)
        assert status == 200


def test_over_budget_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_RATE_LIMIT", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_RPS", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_BURST", "3")
    reset_rate_limiter_for_tests()
    store = InMemoryRunStore()
    statuses = [
        handle_create_run(_body(), auth_header=AUTH, store=store)[0] for _ in range(6)
    ]
    assert statuses[:3] == [200, 200, 200]
    assert 429 in statuses
    reset_rate_limiter_for_tests()


def test_limit_is_per_namespace(monkeypatch: pytest.MonkeyPatch) -> None:
    """One noisy tenant must not exhaust another tenant's budget."""
    monkeypatch.setenv("SIL_RATE_LIMIT", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_RPS", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_BURST", "2")
    monkeypatch.setenv("SIL_RATE_LIMIT_GLOBAL_BURST", "100")
    monkeypatch.setenv("SIL_RATE_LIMIT_GLOBAL_RPS", "100")
    reset_rate_limiter_for_tests()
    store = InMemoryRunStore()
    for _ in range(4):
        handle_create_run(_body("noisy"), auth_header=AUTH, store=store)
    status, _ = handle_create_run(_body("quiet"), auth_header=AUTH, store=store)
    assert status == 200
    reset_rate_limiter_for_tests()


def test_edu_and_corp_have_separate_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_RATE_LIMIT", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_RPS", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_BURST", "2")
    reset_rate_limiter_for_tests()
    store = InMemoryRunStore()
    for _ in range(4):
        handle_create_run(_body("t1", "corporate"), auth_header=AUTH, store=store)
    status, _ = handle_create_run(_body("t1", "education"), auth_header=AUTH, store=store)
    assert status == 200
    reset_rate_limiter_for_tests()


def test_bucket_refills_over_time() -> None:
    limiter = RateLimiter(per_ns_rps=10.0, per_ns_burst=1.0, global_rps=100.0, global_burst=100.0)
    assert limiter.allow("t1", "corporate", now=0.0) is True
    assert limiter.allow("t1", "corporate", now=0.0) is False
    assert limiter.allow("t1", "corporate", now=0.5) is True


def test_enforce_raises_typed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_RATE_LIMIT", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_BURST", "1")
    monkeypatch.setenv("SIL_RATE_LIMIT_RPS", "1")
    reset_rate_limiter_for_tests()
    enforce_ingress_rate_limit("t1", "corporate")
    with pytest.raises(ValidationError) as exc:
        for _ in range(5):
            enforce_ingress_rate_limit("t1", "corporate")
    assert exc.value.code == "sil.ingress.rate_limited"
    reset_rate_limiter_for_tests()
