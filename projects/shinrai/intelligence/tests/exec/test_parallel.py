"""Parallel map for independent ready nodes."""

from __future__ import annotations

import threading
import time

from sil.exec import Executor
from sil.runstore import InMemoryRunStore
from sil.spark_client.types import EmbedResult, SparkRequestMeta

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


class ParallelFake(FakeSparkClient):
    def __init__(self) -> None:
        super().__init__()
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.gate = threading.Barrier(2, timeout=5)

    def embed(self, text: str, meta: SparkRequestMeta) -> EmbedResult:
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            self.gate.wait()
            time.sleep(0.05)
            return super().embed(text, meta)
        finally:
            with self.lock:
                self.active -= 1


def test_independent_nodes_run_in_parallel() -> None:
    store = InMemoryRunStore()
    spark = ParallelFake()
    dag = make_dag(
        make_node("a", "spark.embed", inputs={"text": "1", "model_alias": "embed"}),
        make_node("b", "spark.embed", inputs={"text": "2", "model_alias": "embed"}),
        make_node(
            "c",
            "context.assemble",
            deps=("a", "b"),
            inputs={"message": "join"},
        ),
    )
    state = store.create(fresh_state("run-par"))
    out = Executor(store=store, spark=spark).run(dag, state)
    assert out.status == "completed"
    assert spark.max_active >= 2
    assert spark.embed_calls == 2
