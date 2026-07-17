"""Graph layer = DDL behind SHINRAI_GBRAIN_GRAPH=1, DEFAULT OFF (founder #3)."""
from shinrai_gbrain.nsstore import NsStore


def test_graph_tables_absent_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("SHINRAI_GBRAIN_GRAPH", raising=False)
    s = NsStore("t", "corporate", base_dir=str(tmp_path))
    try:
        assert not s.has_table("brain_nodes")
        assert not s.has_table("brain_edges")
    finally:
        s.close()


def test_graph_tables_created_when_gated_on(tmp_path, monkeypatch):
    monkeypatch.setenv("SHINRAI_GBRAIN_GRAPH", "1")
    s = NsStore("t", "corporate", base_dir=str(tmp_path))
    try:
        assert s.has_table("brain_nodes")
        assert s.has_table("brain_edges")
        cols = {r[1] for r in s._conn.execute("PRAGMA table_info(brain_edges)").fetchall()}
        # bi-temporal provenance columns (Graphiti pattern) present from day one
        assert {"valid_at", "invalid_at", "episode_id", "source"} <= cols
    finally:
        s.close()


def test_gate_value_must_be_exactly_1(tmp_path, monkeypatch):
    monkeypatch.setenv("SHINRAI_GBRAIN_GRAPH", "true")  # not the contract → OFF
    s = NsStore("t", "corporate", base_dir=str(tmp_path))
    try:
        assert not s.has_table("brain_nodes")
    finally:
        s.close()
