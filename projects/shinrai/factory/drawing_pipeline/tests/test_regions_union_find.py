"""§4.2 2d — region identity, with the last loop in the tree removed.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`_root` was the one `while` left in `drawing_pipeline/`. Rewriting control flow
is exactly where a silent correctness change hides, so this pins the new
implementation against the loop it replaced: same representative, same
compressed parent array, same complexity.
"""
from __future__ import annotations

import ast
import random
import threading
import time
from pathlib import Path

from drawing_pipeline.ocr import regions as regions_mod
from drawing_pipeline.ocr.regions import _root

SOURCE = Path(regions_mod.__file__)


def _reference(parent: list[int], index: int) -> int:
    """The original loop, kept here as the oracle and nowhere else."""
    walk = index
    seen = []
    while parent[walk] != walk:
        seen.append(walk)
        walk = parent[walk]
    for node in seen:
        parent[node] = walk
    return walk


def _random_forest(rng: random.Random, size: int) -> list[int]:
    parent = list(range(size))
    for _ in range(rng.randint(0, size)):
        a, b = rng.randrange(size), rng.randrange(size)
        parent[_reference(parent[:], a)] = _reference(parent[:], b)
    return parent


def test_it_matches_the_loop_it_replaced() -> None:
    """Representative AND the compression it writes back, on random forests."""
    rng = random.Random(7)
    for _ in range(2000):
        size = rng.randint(1, 30)
        forest = _random_forest(rng, size)
        query = rng.randrange(size)
        mine, oracle = forest[:], forest[:]
        assert _root(mine, query) == _reference(oracle, query)
        assert mine == oracle, "path compression must write back identically"


def test_a_node_that_is_its_own_root_returns_itself() -> None:
    """The empty-chain case: prepending the index is what makes it total."""
    parent = [0, 1, 2]
    assert _root(parent, 1) == 1
    assert parent == [0, 1, 2], "nothing to compress, nothing written"


def test_it_compresses_a_deep_chain_in_linear_time() -> None:
    """The reason the rewrite had to stay O(path) per find.

    A page carries thousands of glyph clusters. An implementation that rebuilt
    the whole walk per find would be O(n^2) here and would have shown up as the
    region stage hanging, not as a test failure.
    """
    size = 20_000
    chain = [max(i - 1, 0) for i in range(size)]

    started = time.perf_counter()
    root = _root(chain, size - 1)
    assert root == 0
    assert chain[size // 2] == root, "the whole path was compressed onto the root"

    for index in range(size):
        _root(chain, index)
    assert time.perf_counter() - started < 10.0, "quadratic behaviour would blow this"


def test_a_corrupt_cycle_terminates_instead_of_spinning() -> None:
    """`_join_all` cannot build a cycle, but a hang is the wrong failure mode.

    The `islice(..., len(parent) + 1)` bound makes a corrupt parent array give a
    wrong answer quickly rather than never returning -- the same lesson as the
    plane lease.
    """
    cycle = [1, 2, 0]
    # On a thread, so that losing the bound FAILS this test rather than hanging
    # the suite -- a hang is the very failure mode being guarded against.
    done: list[int] = []
    worker = threading.Thread(target=lambda: done.append(_root(cycle, 0)), daemon=True)
    worker.start()
    worker.join(timeout=5.0)
    assert not worker.is_alive(), "_root spun on a cycle instead of terminating"
    assert done, "it returned a representative"


def test_the_module_has_no_loop_left() -> None:
    """The condition-free rule, asserted on the source rather than trusted."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    offenders = [
        f"{type(node).__name__} at line {node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, (ast.If, ast.IfExp, ast.While, ast.Break, ast.Continue))
    ]
    assert offenders == [], offenders
