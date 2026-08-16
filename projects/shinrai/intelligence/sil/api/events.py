"""SSE-style event read API (buffer from RunStore)."""

from __future__ import annotations

from sil.api.classify import authorize_intel, resolve_run_for_ns
from sil.errors import ValidationError
from sil.ports.runstore import RunStorePort


def handle_run_events(
    run_id: str,
    *,
    auth_header: str | None,
    store: RunStorePort,
    after: int = 0,
    tenant_id: str | None = None,
    product: str | None = None,
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        # This surface returns the full frame stream (token text, citations,
        # approval drafts) — the ns check matters most here.
        state = resolve_run_for_ns(
            store, run_id, tenant_id=tenant_id, product=product
        )
        events = state.events[after:]
        return 200, {
            "ok": True,
            "run_id": run_id,
            "events": events,
            "next_cursor": after + len(events),
            "status": state.status,
        }
    except ValidationError as exc:
        if exc.code.startswith("sil.auth."):
            status = 401
        elif "not_found" in exc.code:
            status = 404
        else:
            status = 400
        return status, {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }
