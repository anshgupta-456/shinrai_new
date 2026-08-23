"""test_delegate_tenancy.py — a delegate child mints for the RIGHT tenant (E2.1).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Batch grading fans one child per submission (ROADMAP-P9 P9·2.2), and every child
mints its own grading_commit. The tenant on that mint comes from a CONTEXTVAR
the Core BE bound at POST /v1/runs — the model never supplies it — so the whole
separation guarantee rests on how that contextvar behaves across a thread
boundary. A bare worker thread starts with an EMPTY contextvars.Context, which
is why hermes ships propagate_context_to_thread (GHSA-qg5c-hvr5-hjgr class).

Three properties, and the second and third matter more than the first:

  1. a propagated child sees its parent's tenant  → batch grading can work;
  2. a NON-propagated child sees no tenant at all → mint fails closed, never
     silently attributing a grade to whoever ran last;
  3. concurrent runs never bleed → one runtime process serves many tenants over
     time, and a child of tenant A must never observe tenant B.

Property 3 is the one that would be a separation breach rather than a bug.
"""
from __future__ import annotations

import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gateway.session_context import (  # noqa: E402
    clear_session_vars,
    get_session_env,
    set_session_vars,
)
from tools.thread_context import propagate_context_to_thread  # noqa: E402

TENANT_VAR = "HERMES_SESSION_USER_ID"


def _observed_tenant() -> str:
    """What a mint tool would bind (shinrai/tools/_mint.py::mint_draft)."""
    return get_session_env(TENANT_VAR, "")


@pytest.fixture(autouse=True)
def _clean_context():
    # os.environ is the documented fallback in get_session_env; a leaked value
    # there would make every assertion below vacuously pass.
    os.environ.pop(TENANT_VAR, None)
    clear_session_vars([])
    yield
    clear_session_vars([])
    os.environ.pop(TENANT_VAR, None)


def _run_in_thread(fn, propagate: bool):
    box = {}

    def target():
        box["tenant"] = fn()

    wrapped = propagate_context_to_thread(target) if propagate else target
    t = threading.Thread(target=wrapped)
    t.start()
    t.join(timeout=10)
    assert not t.is_alive(), "worker thread hung"
    return box.get("tenant")


def test_propagated_child_sees_the_parents_tenant():
    set_session_vars(platform="api_server", user_id="tenant-edu-0001")
    assert _observed_tenant() == "tenant-edu-0001"
    assert _run_in_thread(_observed_tenant, propagate=True) == "tenant-edu-0001"


def test_unpropagated_child_sees_NO_tenant_and_would_fail_closed():
    set_session_vars(platform="api_server", user_id="tenant-edu-0001")
    leaked = _run_in_thread(_observed_tenant, propagate=False)
    # Empty is the REQUIRED outcome: _mint.mint_draft refuses on a falsy tenant
    # ("no tenant bound to this run (fail-closed)"). Anything else would mean a
    # child could mint under a tenant nobody bound to it.
    assert leaked == "", f"a bare worker thread observed a tenant: {leaked!r}"


def test_concurrent_runs_never_bleed_across_children():
    """The separation property: many tenants, one process, no crosstalk."""
    tenants = [f"tenant-{i:04d}" for i in range(12)]
    seen: dict[str, str] = {}
    barrier = threading.Barrier(len(tenants))

    def one_run(tenant: str) -> None:
        # Each "run" binds its own tenant, exactly as POST /v1/runs does.
        set_session_vars(platform="api_server", user_id=tenant)
        # Force real overlap so a shared/global would be observable.
        barrier.wait(timeout=10)
        seen[tenant] = _run_in_thread(_observed_tenant, propagate=True)

    with ThreadPoolExecutor(max_workers=len(tenants)) as pool:
        list(pool.map(one_run, tenants))

    assert len(seen) == len(tenants)
    for tenant, observed in seen.items():
        assert observed == tenant, f"child of {tenant} observed {observed!r}"


def test_child_context_does_not_leak_back_into_the_parent():
    set_session_vars(platform="api_server", user_id="tenant-parent")

    def rebind_inside_child() -> str:
        set_session_vars(platform="api_server", user_id="tenant-child")
        return _observed_tenant()

    assert _run_in_thread(rebind_inside_child, propagate=True) == "tenant-child"
    # The parent keeps its own binding — a child regrading under a different
    # tenant must not repoint the parent's subsequent mints.
    assert _observed_tenant() == "tenant-parent"
