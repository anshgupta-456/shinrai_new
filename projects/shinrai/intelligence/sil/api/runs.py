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
)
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


def _http_status(exc: ValidationError) -> int:
    if exc.code.startswith("sil.auth."):
        return 401
    if "not_found" in exc.code:
        return 404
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

        if execute:
            executor = Executor(
                store=run_store,
                spark=spark,
                retrieval=retrieval or NullRetrieval(),
                memory=memory,
            )
            state = executor.run(dag, state, cancel=cancel_ev)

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
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        state = store.get(run_id)
        if state is None:
            raise ValidationError("sil.run.not_found", "run not found", field="run_id")
        # Tenant binding: status payload does not include foreign runs (lookup by id only
        # after service auth). Full claim binding lands with Core proxy.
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
) -> tuple[int, dict[str, object]]:
    try:
        authorize_intel(auth_header)
        state = store.get(run_id)
        if state is None:
            raise ValidationError("sil.run.not_found", "run not found", field="run_id")
        with _LOCK:
            ev = _CANCEL.get(run_id)
        if ev is not None:
            ev.set()
        state.status = "cancelled"
        store.save(state)
        store.append_event(run_id, {"type": "cancelled"})
        if spark is not None:
            for req_id in list(state.spark_request_ids):
                with suppress(Exception):
                    spark.cancel(req_id)
        return 200, {"ok": True, "run_id": run_id, "status": "cancelled"}
    except ValidationError as exc:
        return _http_status(exc), {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message, "field": exc.field},
        }
