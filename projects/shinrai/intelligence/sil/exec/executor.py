"""DAG Executor — topo order, budgets, cancel, retries, idempotency (P4-M5/M10)."""

from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import suppress
from typing import Any

from sil.dto.dag import DagNode, ExecutionDAG, NodeOp
from sil.dto.run import NodeResult, RunState, RunStatus
from sil.exec.handlers import Handler, HandlerContext
from sil.exec.handlers.context_assemble import handle_context_assemble
from sil.exec.handlers.control import handle_control_clarify, handle_control_fail
from sil.exec.handlers.gbrain_index_check import handle_gbrain_index_check
from sil.exec.handlers.gbrain_search import handle_gbrain_search
from sil.exec.handlers.memory_recall import handle_memory_recall
from sil.exec.handlers.memory_write import handle_memory_write
from sil.exec.handlers.product_ocr import handle_product_ocr
from sil.exec.handlers.respond_stream import handle_respond_stream
from sil.exec.handlers.spark_ops import (
    handle_spark_embed,
    handle_spark_generate,
    handle_spark_ocr,
    handle_spark_rerank,
)
from sil.exec.handlers.tool_invoke import handle_tool_invoke
from sil.exec.retries import max_attempts_for, should_retry, sleep_backoff
from sil.memory import default_memory_port
from sil.observability.metrics import get_metrics
from sil.ports.memory import MemoryPort
from sil.ports.retrieval import RetrievalPort
from sil.ports.runstore import RunStorePort
from sil.ports.tools import ToolPort
from sil.retrieval import default_retrieval_port
from sil.spark_client import SparkClient
from sil.spark_client.types import SparkError
from sil.tools import default_tool_port

_HANDLERS: dict[NodeOp, Handler] = {
    "spark.generate": handle_spark_generate,
    "spark.embed": handle_spark_embed,
    "spark.rerank": handle_spark_rerank,
    "spark.ocr": handle_spark_ocr,
    "product.ocr": handle_product_ocr,
    "gbrain.search": handle_gbrain_search,
    "gbrain.index_check": handle_gbrain_index_check,
    "memory.recall": handle_memory_recall,
    "memory.write": handle_memory_write,
    "tool.invoke": handle_tool_invoke,
    "context.assemble": handle_context_assemble,
    "respond.stream": handle_respond_stream,
    "control.clarify": handle_control_clarify,
    "control.fail": handle_control_fail,
}


class Executor:
    def __init__(
        self,
        *,
        store: RunStorePort,
        spark: SparkClient | None = None,
        retrieval: RetrievalPort | None = None,
        tools: ToolPort | None = None,
        memory: MemoryPort | None = None,
    ) -> None:
        self.store = store
        self.spark = spark
        self.retrieval = retrieval or default_retrieval_port()
        self.tools = tools or default_tool_port()
        self.memory = memory or default_memory_port()
        self.metrics = get_metrics()

    def run(
        self,
        dag: ExecutionDAG,
        state: RunState,
        *,
        cancel: threading.Event | None = None,
    ) -> RunState:
        cancel_ev = cancel or threading.Event()
        state.status = "running"
        self.store.save(state)
        self.store.append_event(
            state.run_id,
            {"type": "run_started", "run_id": state.run_id, "recipe_id": dag.run_recipe_id},
        )

        deadline = time.monotonic() + float(os.environ.get("SIL_MAX_RUN_WALL_CLOCK_S", "300"))
        node_by_id = {n.node_id: n for n in dag.nodes}
        pending = set(node_by_id)
        completed: set[str] = set()
        failed: set[str] = set()
        outputs: dict[str, dict[str, Any]] = {}
        cancel_token = f"sil-{state.run_id}"

        # P5-M5 / SIL-BUG-04: resume from durable node journal.
        for nid, prior in list(state.node_results.items()):
            if nid not in node_by_id:
                continue
            if prior.status == "completed":
                completed.add(nid)
                pending.discard(nid)
                outputs[nid] = dict(prior.output)
            elif prior.status in {"failed", "cancelled", "skipped"}:
                failed.add(nid)
                pending.discard(nid)

        try:
            while pending:
                if cancel_ev.is_set():
                    self._cancel_remaining(state, dag, pending, cancel_token)
                    self._skip_remaining(state, pending, reason="cancelled")
                    state.status = "cancelled"
                    self.store.save(state)
                    self.store.append_event(state.run_id, {"type": "done", "status": "cancelled"})
                    self.metrics.inc_runs(
                        intent=state.intent,
                        recipe=state.recipe_id,
                        product=state.product,
                        status="cancelled",
                    )
                    return state
                if time.monotonic() > deadline:
                    state.status = "failed"
                    state.error = "max_run_wall_clock"
                    self._skip_remaining(state, pending, reason="budget")
                    self.store.save(state)
                    self.store.append_event(state.run_id, {"type": "error", "message": state.error})
                    self.store.append_event(state.run_id, {"type": "done", "status": "failed"})
                    self.metrics.inc_runs(
                        intent=state.intent,
                        recipe=state.recipe_id,
                        product=state.product,
                        status="failed",
                    )
                    return state

                ready = [
                    nid
                    for nid in pending
                    if set(node_by_id[nid].deps).issubset(completed)
                    and not (set(node_by_id[nid].deps) & failed)
                ]
                blocked = [
                    nid
                    for nid in pending
                    if set(node_by_id[nid].deps) & failed
                ]
                for nid in blocked:
                    pending.remove(nid)
                    failed.add(nid)
                    result = NodeResult(
                        node_id=nid,
                        status="skipped",
                        output={},
                        error="upstream_failed",
                        attempts=0,
                        idempotency_key=node_by_id[nid].idempotency_key_template.format(
                            run_id=state.run_id
                        ),
                    )
                    state.node_results[nid] = result
                    self.store.append_node(state.run_id, result)

                if not ready:
                    if pending:
                        state.status = "failed"
                        state.error = "deadlock_or_unsatisfiable_deps"
                        self.store.save(state)
                        self.store.append_event(
                            state.run_id, {"type": "error", "message": state.error}
                        )
                        self.store.append_event(state.run_id, {"type": "done", "status": "failed"})
                        self.metrics.inc_runs(
                            intent=state.intent,
                            recipe=state.recipe_id,
                            product=state.product,
                            status="failed",
                        )
                        return state
                    break

                # Parallel map for independent ready nodes.
                results = self._run_ready_parallel(
                    ready,
                    node_by_id=node_by_id,
                    dag=dag,
                    state=state,
                    outputs=outputs,
                    cancel_ev=cancel_ev,
                    cancel_token=cancel_token,
                )
                for nid, result in results.items():
                    pending.discard(nid)
                    state.node_results[nid] = result
                    self.store.append_node(state.run_id, result)
                    self.store.append_event(
                        state.run_id,
                        {
                            "type": "node_finished",
                            "node_id": nid,
                            "status": result.status,
                        },
                    )
                    if result.status == "completed":
                        completed.add(nid)
                        outputs[nid] = result.output
                    elif result.status == "cancelled":
                        state.status = "cancelled"
                        failed.add(nid)
                    else:
                        failed.add(nid)
                        state.status = "failed"
                        state.error = result.error or f"node {nid} failed"

                if state.status in {"failed", "cancelled"}:
                    self._cancel_remaining(state, dag, pending, cancel_token)
                    self._skip_remaining(state, pending, reason=state.status)
                    self.store.save(state)
                    self.store.append_event(
                        state.run_id, {"type": "done", "status": state.status}
                    )
                    self.metrics.inc_runs(
                        intent=state.intent,
                        recipe=state.recipe_id,
                        product=state.product,
                        status=state.status,
                    )
                    return state

            # A resumed run can drain `pending` without any node executing in this
            # pass: nodes journalled as failed/cancelled are seeded into `failed`
            # up front, and their dependents are skipped inside the loop. Falling
            # through to "completed" there would emit a `done: completed` frame for
            # a run where nothing succeeded (fail-open). Terminal state is derived
            # from the journal, not from having reached the end of the loop.
            terminal = self._terminal_status_from_results(state, node_by_id)
            if terminal is not None:
                state.status = terminal
                if terminal == "failed" and not state.error:
                    state.error = "resume_upstream_failed"
                self.store.save(state)
                if terminal == "failed":
                    self.store.append_event(
                        state.run_id, {"type": "error", "message": state.error}
                    )
                self.store.append_event(state.run_id, {"type": "done", "status": terminal})
                self.metrics.inc_runs(
                    intent=state.intent,
                    recipe=state.recipe_id,
                    product=state.product,
                    status=terminal,
                )
                return state

            current_status: str = state.status
            if current_status == "clarifying":
                self.store.save(state)
                self.store.append_event(state.run_id, {"type": "done", "status": "clarifying"})
                self.metrics.inc_runs(
                    intent=state.intent,
                    recipe=state.recipe_id,
                    product=state.product,
                    status="clarifying",
                )
                return state
            state.status = "completed"
            self.store.save(state)
            self.store.append_event(state.run_id, {"type": "done", "status": "completed"})
            self.metrics.inc_runs(
                intent=state.intent,
                recipe=state.recipe_id,
                product=state.product,
                status="completed",
            )
            return state
        except Exception as exc:
            state.status = "failed"
            state.error = str(exc)
            self.store.save(state)
            self.store.append_event(state.run_id, {"type": "error", "message": str(exc)})
            self.store.append_event(state.run_id, {"type": "done", "status": "failed"})
            self.metrics.inc_runs(
                intent=state.intent,
                recipe=state.recipe_id,
                product=state.product,
                status="failed",
            )
            return state

    @staticmethod
    def _terminal_status_from_results(
        state: RunState,
        node_by_id: dict[str, DagNode],
    ) -> RunStatus | None:
        """Non-completed terminal status implied by this DAG's node journal.

        Returns ``None`` when every node in the DAG completed (the normal path).
        """
        saw_failed = False
        saw_cancelled = False
        saw_other = False
        for nid in node_by_id:
            result = state.node_results.get(nid)
            if result is None or result.status == "completed":
                continue
            if result.status == "failed":
                saw_failed = True
            elif result.status == "cancelled":
                saw_cancelled = True
            else:
                # `skipped` (and any node left pending/running after the drain) is a
                # consequence, not a cause — it must still block "completed", but it
                # must not outrank an explicit cancel upstream.
                saw_other = True
        if saw_failed:
            return "failed"
        if saw_cancelled:
            return "cancelled"
        if saw_other:
            return "failed"
        return None

    def _run_ready_parallel(
        self,
        ready: list[str],
        *,
        node_by_id: dict[str, DagNode],
        dag: ExecutionDAG,
        state: RunState,
        outputs: dict[str, dict[str, Any]],
        cancel_ev: threading.Event,
        cancel_token: str,
    ) -> dict[str, NodeResult]:
        if len(ready) == 1:
            nid = ready[0]
            return {
                nid: self._execute_node(
                    node_by_id[nid],
                    dag=dag,
                    state=state,
                    outputs=outputs,
                    cancel_ev=cancel_ev,
                    cancel_token=cancel_token,
                )
            }

        out: dict[str, NodeResult] = {}
        with ThreadPoolExecutor(max_workers=min(8, len(ready))) as pool:
            futs = {
                pool.submit(
                    self._execute_node,
                    node_by_id[nid],
                    dag=dag,
                    state=state,
                    outputs=outputs,
                    cancel_ev=cancel_ev,
                    cancel_token=cancel_token,
                ): nid
                for nid in ready
            }
            for fut in as_completed(futs):
                nid = futs[fut]
                out[nid] = fut.result()
        return out

    def _execute_node(
        self,
        node: DagNode,
        *,
        dag: ExecutionDAG,
        state: RunState,
        outputs: dict[str, dict[str, Any]],
        cancel_ev: threading.Event,
        cancel_token: str,
    ) -> NodeResult:
        if cancel_ev.is_set():
            return NodeResult(
                node_id=node.node_id,
                status="cancelled",
                output={},
                error="cancelled",
                attempts=0,
                idempotency_key=node.idempotency_key_template.format(run_id=state.run_id),
            )

        idem = node.idempotency_key_template.format(run_id=state.run_id)
        cached = self.store.get_by_idempotency(idem)
        if cached is not None and cached.status == "completed":
            return cached
        if cached is not None and cached.status == "running":
            # Crash resume: same key, re-enter handler (Spark reuses idempotency_key).
            self.metrics.inc_idempotent_resume(op=node.op)
            self.store.append_event(
                state.run_id,
                {
                    "type": "node_resume",
                    "node_id": node.node_id,
                    "op": node.op,
                    "idempotency_key": idem,
                },
            )

        handler = _HANDLERS.get(node.op)
        if handler is None:
            return NodeResult(
                node_id=node.node_id,
                status="failed",
                output={},
                error=f"no handler for op {node.op}",
                attempts=0,
                idempotency_key=idem,
            )

        if node.op.startswith("spark.") and self.spark is None:
            return NodeResult(
                node_id=node.node_id,
                status="failed",
                output={},
                error="spark_client_not_configured",
                attempts=0,
                idempotency_key=idem,
            )

        # Write-ahead: durable running + key BEFORE Spark / side effects (SIL-BUG-04).
        if cached is None or cached.status != "running":
            running = NodeResult(
                node_id=node.node_id,
                status="running",
                output={},
                error=None,
                attempts=0,
                idempotency_key=idem,
            )
            state.node_results[node.node_id] = running
            self.store.append_node(state.run_id, running)
            self.store.put_idempotency(idem, running)

        self.store.append_event(
            state.run_id, {"type": "node_started", "node_id": node.node_id, "op": node.op}
        )

        attempt = 0
        last: NodeResult | None = None
        mid_stream = False
        t0 = time.monotonic()
        while True:
            attempt += 1
            if cancel_ev.is_set():
                return NodeResult(
                    node_id=node.node_id,
                    status="cancelled",
                    output={},
                    error="cancelled",
                    attempts=attempt,
                    idempotency_key=idem,
                )
            ctx = HandlerContext(
                run_id=state.run_id,
                dag=dag,
                node=node,
                state=state,
                spark=self.spark,
                store=self.store,
                retrieval=self.retrieval,
                cancel=cancel_ev,
                node_outputs=dict(outputs),
                cancel_token=cancel_token,
                tools=self.tools,
                memory=self.memory,
            )
            try:
                result = handler(ctx)
                result = NodeResult(
                    node_id=result.node_id,
                    status=result.status,
                    output=result.output,
                    error=result.error,
                    attempts=attempt,
                    idempotency_key=idem,
                )
                if result.status == "completed":
                    self.store.put_idempotency(idem, result)
                    self._record_node_metrics(node, result, t0)
                    self._record_spark_tokens(node, result)
                    return result
                last = result
                mid_stream = bool(result.output.get("mid_stream"))
                http_status = 500
            except SparkError as exc:
                mid_stream = exc.spark_code == "generate_mid_stream"
                last = NodeResult(
                    node_id=node.node_id,
                    status="failed",
                    output={"mid_stream": mid_stream, "request_id": exc.request_id},
                    error=str(exc),
                    attempts=attempt,
                    idempotency_key=idem,
                )
                http_status = exc.http_status
                self.metrics.inc_spark_calls(
                    kind=node.op.replace("spark.", ""),
                    alias=str(node.inputs.get("model_alias") or ""),
                    code=str(exc.spark_code or "error"),
                )
                if exc.retry_after_ms:
                    sleep_backoff(exc.retry_after_ms / 1000.0)
            except Exception as exc:
                last = NodeResult(
                    node_id=node.node_id,
                    status="failed",
                    output={},
                    error=str(exc),
                    attempts=attempt,
                    idempotency_key=idem,
                )
                http_status = 500

            decision = should_retry(
                node.op,
                attempt=attempt,
                http_status=http_status,
                mid_stream=mid_stream,
                mint_tool=node.op == "tool.invoke",
            )
            if not decision.retry or attempt >= max_attempts_for(node.op, mid_stream=mid_stream):
                assert last is not None
                if last.status != "completed" and node.degrade_alternate:
                    degraded = self._soft_degrade(node, state, last, idem, outputs=outputs)
                    self.store.put_idempotency(idem, degraded)
                    self._record_node_metrics(node, degraded, t0)
                    return degraded
                self.store.put_idempotency(idem, last)
                self._record_node_metrics(node, last, t0)
                return last
            sleep_backoff(decision.sleep_s)

    def _soft_degrade(
        self,
        node: DagNode,
        state: RunState,
        failed: NodeResult,
        idem: str,
        *,
        outputs: dict[str, dict[str, Any]] | None = None,
    ) -> NodeResult:
        alt = str(node.degrade_alternate)
        reasons = [alt]
        if node.op == "spark.embed":
            reasons.append("dense_unused")
        if node.op == "spark.rerank":
            reasons.append("rerank_unused")
        if "lexical" in alt:
            reasons.append("lexical_only")
        for reason in reasons:
            if reason not in state.degraded_flags:
                state.degraded_flags.append(reason)
                self.store.append_event(state.run_id, {"type": "degraded", "reason": reason})
                self.metrics.inc_degraded(reason=reason)

        # Pass through upstream search hits when rerank soft-fails so assemble/citations
        # still bind to lexical/FTS evidence instead of an empty map.
        chunks: list[Any] = []
        results: list[Any] = []
        if node.op == "spark.rerank" and outputs:
            for dep in node.deps:
                prev = outputs.get(dep) or {}
                raw_chunks = prev.get("chunks")
                if isinstance(raw_chunks, list) and raw_chunks:
                    chunks = list(raw_chunks)
                raw_results = prev.get("results")
                if isinstance(raw_results, list) and raw_results:
                    results = list(raw_results)
                if chunks or results:
                    break

        return NodeResult(
            node_id=node.node_id,
            status="completed",
            output={
                "degraded": True,
                "alternate": alt,
                "prior_error": failed.error,
                "embeddings": [],
                "results": results,
                "chunks": chunks,
            },
            error=None,
            attempts=failed.attempts,
            idempotency_key=idem,
        )

    def _record_node_metrics(self, node: DagNode, result: NodeResult, t0: float) -> None:
        self.metrics.observe_node_seconds(
            op=node.op,
            status=result.status,
            seconds=time.monotonic() - t0,
        )

    def _record_spark_tokens(self, node: DagNode, result: NodeResult) -> None:
        if not node.op.startswith("spark."):
            return
        tokens = result.output.get("tokens")
        alias = str(
            result.output.get("model_alias")
            or node.inputs.get("model_alias")
            or node.op
        )
        if isinstance(tokens, int):
            self.metrics.add_tokens_out(alias=alias, tokens=tokens)
            self.metrics.inc_spark_calls(
                kind=node.op.replace("spark.", ""),
                alias=alias,
                code="ok",
            )

    def _cancel_remaining(
        self,
        state: RunState,
        dag: ExecutionDAG,
        pending: set[str],
        cancel_token: str,
    ) -> None:
        del dag, cancel_token
        if self.spark is not None:
            for req_id in list(state.spark_request_ids):
                with suppress(Exception):
                    self.spark.cancel(req_id)
        # pending skipped by caller

    def _skip_remaining(self, state: RunState, pending: set[str], *, reason: str) -> None:
        # pending is mutated by copying
        for nid in list(pending):
            pending.discard(nid)
            result = NodeResult(
                node_id=nid,
                status="skipped" if reason != "cancelled" else "cancelled",
                output={},
                error=reason,
                attempts=0,
                idempotency_key=f"{state.run_id}:{nid}:skipped",
            )
            state.node_results[nid] = result
            self.store.append_node(state.run_id, result)


def new_run_id() -> str:
    return str(uuid.uuid4())
