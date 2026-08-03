"""POST/GET /intel/v1/runs* handlers (P4-M5)."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from contextlib import suppress
from typing import Any

from sil.analyze import analyze
from sil.api.classify import (
    _ingress_from_body,
    _session_from_body,
    authorize_intel,
    resolve_run_for_ns,
)
from sil.api.ratelimit import enforce_ingress_rate_limit
from sil.capabilities import CapabilityRegistry, plan_capabilities
from sil.dto.run import RunState
from sil.errors import ValidationError
from sil.exec import Executor, new_run_id
from sil.intent import classify
from sil.intent.sanitize import assert_no_digest_fields
from sil.plan import plan_preview, plan_workflow
from sil.ports.memory import MemoryPort
from sil.ports.retrieval import NullRetrieval, RetrievalPort
from sil.ports.runstore import RunStorePort
from sil.runstore import InMemoryRunStore
from sil.spark_client import SparkClient

_CANCEL: dict[str, threading.Event] = {}
_LOCK = threading.Lock()

_TERMINAL_RUN_STATUS = frozenset({"completed", "failed", "cancelled"})


def _http_status(exc: ValidationError) -> int:
    if exc.code.startswith("sil.auth."):
        return 401
    if "not_found" in exc.code:
        return 404
    if exc.code == "sil.ingress.rate_limited":
        return 429
    return 400


def handle_create_run(
    body: Mapping[str, Any],
    *,
    auth_header: str | None,
    store: RunStorePort | None = None,
    spark: SparkClient | None = None,
    retrieval: RetrievalPort | None = None,
    memory: MemoryPort | None = None,
    execute: bool = True,
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        assert_no_digest_fields(body, where="runs_request")
        session = _session_from_body(body.get("session"))
        if not session.tenant_id or not session.user_id:
            raise ValidationError(
                "sil.auth.unbound_session",
                "session tenant_id and user_id are required",
                field="session",
            )
        # §24: SIL ingress limit sits above Spark admission — Spark protects the
        # GPU, not SIL's own threads / RunStore / run slots.
        enforce_ingress_rate_limit(session.tenant_id, session.product)
        ingress = _ingress_from_body(body.get("ingress"))
        analyzed = analyze(ingress, session)
        decision = classify(analyzed)
        reg = CapabilityRegistry.load()
        cap_plan = plan_capabilities(decision, analyzed, registry=reg)
        dag = plan_workflow(cap_plan, analyzed, decision)
        preview = plan_preview(dag, intent=decision, plan=cap_plan)

        run_store = store or InMemoryRunStore()
        run_id = new_run_id()
        state = RunState(
            run_id=run_id,
            status="pending",
            recipe_id=dag.run_recipe_id,
            recipe_version=dag.recipe_version,
            intent=decision.intent,
            product=session.product,
            tenant_id=session.tenant_id,
            user_id=session.user_id,
        )
        run_store.create(state)
        run_store.append_event(
            run_id,
            {
                "type": "intent",
                "intent": decision.intent,
                "confidence": decision.confidence,
                "source": decision.source,
            },
        )
        run_store.append_event(
            run_id,
            {
                "type": "plan",
                "recipe_id": preview.recipe_id,
                "recipe_version": preview.recipe_version,
                "node_ids": list(preview.node_ids),
                "capability_ids": list(preview.capability_ids),
            },
        )

        cancel_ev = threading.Event()
        with _LOCK:
            _CANCEL[run_id] = cancel_ev

        try:
            if execute:
                executor = Executor(
                    store=run_store,
                    spark=spark,
                    retrieval=retrieval or NullRetrieval(),
                    memory=memory,
                )
                state = executor.run(dag, state, cancel=cancel_ev)
        finally:
            # The cancel channel is only meaningful while the run is in flight.
            # Without this the module-global grows one Event per run, forever.
            if execute:
                with _LOCK:
                    _CANCEL.pop(run_id, None)

        return 200, {
            "ok": True,
            "run_id": run_id,
            "status": state.status,
            "recipe_id": state.recipe_id,
            "intent": state.intent,
        }
    except ValidationError as exc:
        return _http_status(exc), {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }


def handle_get_run(
    run_id: str,
    *,
    auth_header: str | None,
    store: RunStorePort,
    tenant_id: str | None = None,
    product: str | None = None,
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        state = resolve_run_for_ns(
            store, run_id, tenant_id=tenant_id, product=product
        )
        return 200, {
            "ok": True,
            "run_id": state.run_id,
            "status": state.status,
            "recipe_id": state.recipe_id,
            "recipe_version": state.recipe_version,
            "intent": state.intent,
            "error": state.error,
            "nodes": {
                k: {
                    "status": v.status,
                    "attempts": v.attempts,
                    "error": v.error,
                }
                for k, v in state.node_results.items()
            },
            "degraded_flags": list(state.degraded_flags),
        }
    except ValidationError as exc:
        return _http_status(exc), {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }


def handle_cancel_run(
    run_id: str,
    *,
    auth_header: str | None,
    store: RunStorePort,
    spark: SparkClient | None = None,
    tenant_id: str | None = None,
    product: str | None = None,
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        state = resolve_run_for_ns(
            store, run_id, tenant_id=tenant_id, product=product
        )
        with _LOCK:
            ev = _CANCEL.get(run_id)
        if ev is not None:
            ev.set()
        # Signalling the executor is the authoritative act. Only stamp the status
        # here for runs that are not already terminal — otherwise this races the
        # executor thread and can rewrite a finished run's outcome.
        if state.status not in _TERMINAL_RUN_STATUS:
            state.status = "cancelled"
            store.save(state)
        store.append_event(run_id, {"type": "cancelled"})
        if spark is not None:
            for req_id in list(state.spark_request_ids):
                with suppress(Exception):
                    spark.cancel(req_id)
        return 200, {"ok": True, "run_id": run_id, "status": state.status}
    except ValidationError as exc:
        return _http_status(exc), {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }
