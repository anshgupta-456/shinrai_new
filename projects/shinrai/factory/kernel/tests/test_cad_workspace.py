from factory_kernel.cad_workspace import build_cad_workspace
from factory_kernel.constraint_graph import build_constraint_graph


def test_workspace_blocks_until_every_page_is_read():
    graph = build_constraint_graph("120 x 80 t=10", part_family="plate")
    workspace = build_cad_workspace(graph, source_page_count=2, pages_read=[1])

    assert workspace.task_understood is False
    assert workspace.next_action == "ask_operator"
    assert workspace.blocking_codes() == ["source_pages_unread"]
    assert workspace.clarify_items()[0]["code"] == "source_pages_unread"


def test_workspace_publishes_evidence_before_emit():
    graph = build_constraint_graph("120 x 80 t=10", part_family="plate")
    workspace = build_cad_workspace(graph, source_page_count=1, pages_read=[1])

    assert workspace.task_understood is True
    assert workspace.next_action == "emit_cad_ir_then_validate"
    assert {fact.status for fact in workspace.facts} == {"confirmed"}
    assert len(workspace.evidence) == len(workspace.facts) == 3
