"""A clean run carries the notes its own reading attached to itself.

MEASURED 2026-09-13 on 596-260702-3147-BIN. Its outline was rebuilt to fit the height
its own dimensions state, `outline_reseated_note` was derived onto the IR, and the job
shipped `quote_ready` with an EMPTY worklist -- because the ready path wrote
`job.clarify = [] ` for any run that verified.

That is the half of the fix the comment above `standing_notes` in
`_refresh_verify_on_operator_ir` did not reach: deriving a note from the record is no
use if the last hand-off drops it. A clean run should be clean of the incidental notes
a pipeline accumulates (a page choice, a VLM's `op_profile_missing`) and must still
carry the ones a reading attached about its own geometry -- which is exactly the set
`standing_notes` rebuilds from the record.
"""
from __future__ import annotations

import ast
import pathlib

MAIN = pathlib.Path(__file__).resolve().parents[1] / "main.py"


def _ready_path_clarify_assignment() -> ast.Assign:
    """The `job.clarify = ...` on the emitting path, found in the source.

    Asked of the AST rather than of a live run: standing this route up needs a job, a
    renderer, a compiler and a page, and what has to hold is a property of the code --
    that the clean branch is not the empty list.
    """
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.IfExp):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Attribute)
                and target.attr == "clarify"
                and isinstance(target.value, ast.Name)
                and target.value.id == "job"
            ):
                found.append(node)
    assert len(found) == 1, f"expected one conditional job.clarify assignment, got {len(found)}"
    return found[0]


def test_the_clean_branch_is_not_empty() -> None:
    node = _ready_path_clarify_assignment()
    orelse = node.value.orelse
    assert not (isinstance(orelse, ast.List) and not orelse.elts), (
        "a clean run dropping every note is what shipped 596-BIN with an empty worklist"
    )


def test_the_clean_branch_asks_the_record() -> None:
    node = _ready_path_clarify_assignment()
    called = {
        n.func.id
        for n in ast.walk(node.value.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    assert "standing_notes" in called, (
        "the clean branch has to REBUILD the notes from the IR, not filter a list "
        "that a route may never have populated"
    )


def test_the_review_branch_still_carries_everything() -> None:
    node = _ready_path_clarify_assignment()
    body = ast.dump(node.value.body)
    assert "clarify" in body, body
    assert "standing_notes" not in body, (
        "a run under review keeps every code, not just the record-derived ones"
    )
