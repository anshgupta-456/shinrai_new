"""P5-M6 — desktop MemoryPort persistence (no Hermes SessionDB)."""

from __future__ import annotations

import ast
from pathlib import Path

from sil.config import load_sil_config
from sil.dto.memory import ConversationTurn, MemoryFact, MemoryNamespace
from sil.exec import Executor
from sil.memory.factory import build_memory_port, memory_backend_name
from sil.memory.service import MemoryService
from sil.runstore import InMemoryRunStore, build_run_store
from sil.runstore.migrations import SCHEMA_VERSION

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient

_SIL_ROOT = Path(__file__).resolve().parents[2] / "sil"


def test_desktop_memory_persists_across_reopen(tmp_path: Path) -> None:
    db = tmp_path / "desktop.db"
    cfg = load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(db),
            "SIL_DURABLE_PAYLOAD_MODE": "metadata",
        }
    )
    mem1 = build_memory_port(config=cfg)
    try:
        assert memory_backend_name(mem1) == "desktop_sqlite"
        ns = MemoryNamespace(
            tenant_id="t1", product="corporate", user_id="u1", conversation_id="c-resume"
        )
        mem1.write_conversation_turn(
            ns, ConversationTurn(role="user", text="codename is HOSHIZORA")
        )
        mem1.write_workspace_fact(
            ns,
            MemoryFact(
                key="project",
                value="HOSHIZORA",
                tenant_id="t1",
                product="corporate",
                lane="workspace",
            ),
        )
        mem1.write_semantic_fact(
            ns,
            MemoryFact(
                key="pref",
                value="likes keigo",
                tenant_id="t1",
                product="corporate",
                lane="semantic",
            ),
        )
    finally:
        mem1.close()

    # Simulate process restart: new backend on same path.
    mem2 = build_memory_port(config=cfg)
    try:
        assert "HOSHIZORA" in mem2.recall_conversation(ns).turns[0].text
        assert any("HOSHIZORA" in b.text for b in mem2.recall_workspace(ns).blocks)
        assert mem2.recall_semantic(ns, query="keigo").blocks
    finally:
        mem2.close()


def test_sil_chat_resume_without_hermes_sessiondb(tmp_path: Path) -> None:
    """Eval: SIL memory.recall resume does not require Hermes SessionDB."""
    db = tmp_path / "desktop.db"
    cfg = load_sil_config(
        environ={
            "SIL_STATE_MODE": "desktop",
            "SIL_DESKTOP_STORE": str(db),
        }
    )
    mem = build_memory_port(config=cfg)
    try:
        ns = MemoryNamespace(
            tenant_id="t1", product="corporate", user_id="u1", conversation_id="chat-1"
        )
        mem.write_conversation_turn(
            ns, ConversationTurn(role="user", text="remember HOSHIZORA")
        )
    finally:
        mem.close()

    mem_resume = build_memory_port(config=cfg)
    try:
        spark = FakeSparkClient()
        store = InMemoryRunStore()
        dag = make_dag(
            make_node(
                "recall",
                "memory.recall",
                inputs={"conversation_id": "chat-1", "lanes": ["conversation"]},
            ),
        )
        state = store.create(fresh_state("run-mem-resume"))
        out = Executor(store=store, spark=spark, memory=mem_resume).run(dag, state)
        assert out.status == "completed"
        assert "HOSHIZORA" in out.node_results["recall"].output["text"]
        assert spark.generate_calls == 0
    finally:
        mem_resume.close()


def test_desktop_schema_includes_memory_tables(tmp_path: Path) -> None:
    db = tmp_path / "desktop.db"
    cfg = load_sil_config(
        environ={"SIL_STATE_MODE": "desktop", "SIL_DESKTOP_STORE": str(db)}
    )
    store = build_run_store(config=cfg)
    mem = build_memory_port(config=cfg)
    try:
        assert SCHEMA_VERSION >= 2
        assert getattr(store, "schema_version_current", None) == SCHEMA_VERSION
        assert memory_backend_name(mem) == "desktop_sqlite"
    finally:
        mem.close()
        closer = getattr(store, "close", None)
        if callable(closer):
            closer()


def test_sil_package_has_no_hermes_imports() -> None:
    offenders: list[str] = []
    for path in _SIL_ROOT.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "hermes" or alias.name.startswith("hermes."):
                        offenders.append(str(path.relative_to(_SIL_ROOT)))
            if isinstance(node, ast.ImportFrom) and node.module and (
                node.module == "hermes" or node.module.startswith("hermes.")
            ):
                offenders.append(str(path.relative_to(_SIL_ROOT)))
    assert offenders == [], offenders


def test_memory_mode_still_http_or_memory() -> None:
    mem = build_memory_port(environ={"SIL_STATE_MODE": "memory"})
    assert isinstance(mem, MemoryService)
    assert memory_backend_name(mem) == "http_or_memory"
    mem.close()
