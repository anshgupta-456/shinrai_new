"""Executor handler context + registry."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from sil.dto.dag import DagNode, ExecutionDAG
from sil.dto.run import NodeResult, RunState
from sil.ports.memory import MemoryPort
from sil.ports.retrieval import RetrievalPort
from sil.ports.runstore import RunStorePort
from sil.ports.tools import ToolPort
from sil.spark_client import SparkClient


@dataclass
class HandlerContext:
    run_id: str
    dag: ExecutionDAG
    node: DagNode
    state: RunState
    spark: SparkClient | None
    store: RunStorePort
    retrieval: RetrievalPort
    cancel: threading.Event
    node_outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    cancel_token: str | None = None
    tools: ToolPort | None = None
    memory: MemoryPort | None = None


class NodeHandler(Protocol):
    def __call__(self, ctx: HandlerContext) -> NodeResult: ...


Handler = Callable[[HandlerContext], NodeResult]
