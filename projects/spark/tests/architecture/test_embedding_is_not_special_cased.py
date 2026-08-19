"""S3-M7 — the assertion the milestone actually exists to make.

Building an embedding runner proves an embedding runner can be built. It does not prove the
plane is **general**, and the difference is the whole milestone: a runtime that hosts embeddings
because someone special-cased embeddings has learned a model kind, which is precisely what
`test_no_model_specific_logic.py` exists to prevent one layer up.

So these tests assert absence. Nothing outside the embedding modules may name an embedding, and
nothing anywhere may branch on the fields that were added to let the manifest describe one.

S3-M8 is the second half of this proof — a kind built *after* the plane was declared general,
requiring zero diff outside `/models` and its own transport. This file is what makes that claim
measurable, because it draws the boundary before the second kind exists.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import spark

_KIND_MEMBERS: Final = frozenset({"EMBED", "RERANK", "TRANSCRIBE", "OCR", "EMBEDDING"})
"""Non-generative members of the frozen `ExecuteKind` / `Modality` vocabularies.

Matched as **attribute reads**, not as words. An earlier version of this test grepped for
"embed" and failed on twenty-five lines that were docstrings explaining the design and on
`embed()` — an ABI method every runner must implement and therefore name. Prose is where an
explanation belongs, and naming an ABI method is the ABI. What must not happen is a control-plane
module *reaching for a kind*, which is a syntactic act and is read as one.
"""

_MAY_REACH_FOR_A_KIND: Final = frozenset(
    {
        "interfaces/runner.py",  # defines the vocabulary
        "gateway/routes/embed.py",  # the producer: one route, one kind, by design
        "gateway/routes/rerank.py",  # the producer: one route, one kind, by design
        "gateway/routes/ocr.py",  # the producer: one route, one kind, by design (S3-M12)
        # The dispatch table itself. Naming a kind *here* is registration — the mechanism by
        # which a kind becomes reachable — and is the opposite of a special case: it is what
        # lets every other module stay ignorant. The same latitude `memory/cost.py` has for
        # naming cost-model kinds, and for the same reason.
        "scheduler/dispatch_registry.py",
        # Product-role predicates. Naming a kind *here* is the bind contract —
        # which role a plugin may fill — not a scheduler/runtime special case.
        # Adding the next kind still does not teach memory, bootstrap, or the
        # engine factory; it only extends role_fits.
        "models/roles.py",
    }
)

_RESOLVED_BY_LOOKUP: Final = ("cost_model", "residency_class")
"""Fields that OAD-7 and OAD-9 approved **on the condition that nothing branches on them**.

Both are resolved by lookup — `cost_model` through the registry, `residency_class` through an
identity comparison in one policy function. That is the same mechanism `runner_kind` uses and
the reason §8.2's *"no field the scheduler branches on by value"* is not violated by either.
The condition is only real if something checks it.
"""


def _sources() -> list[tuple[str, Path]]:
    root = Path(next(iter(spark.__path__)))
    return [
        (path.relative_to(root).as_posix(), path)
        for path in sorted(root.rglob("*.py"))
        if "__pycache__" not in path.parts
    ]


def test_the_control_plane_does_not_reach_for_a_model_kind() -> None:
    """**The generalisation claim, asserted as an absence.**

    `spark.*` is the control plane: scheduler, models, memory, bootstrap. Exactly one module may
    name a non-generative kind — the route that produces it — because a request has to be given
    a kind somewhere. Everywhere else, reaching for `ExecuteKind.EMBED` means a component has
    learned that embeddings exist, and hosting the *next* kind would require teaching it that
    one too. The plane would then be general only for kinds someone remembered.
    """
    offenders: list[str] = []

    for relative, path in _sources():
        if relative in _MAY_REACH_FOR_A_KIND:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders.extend(
            f"{relative}:{node.lineno} reaches for {node.attr}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and node.attr in _KIND_MEMBERS
            and isinstance(node.value, ast.Name)
            and node.value.id in {"ExecuteKind", "Modality"}
        )

    assert offenders == [], (
        "the control plane must not reach for a model kind; it learns about one through the "
        "manifest, the cost registry and the transport: " + "; ".join(offenders)
    )


def test_nothing_branches_on_the_fields_that_describe_a_kind() -> None:
    """OAD-7 and OAD-9 were approved **on this condition**, so this is the condition.

    Both fields are resolved by lookup rather than compared by value. A `==` or a `match` on
    either would turn a declaration into the branch Arch Rev §8.2 forbids outright — and it
    would do so in source, where review is least likely to see it.
    """
    offenders: list[str] = []

    for relative, path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            # An identity check against the enum member is the lookup, not a branch on a value:
            # it asks "which member is this", which is what a closed set is for.
            if any(isinstance(op, ast.Is | ast.IsNot) for op in node.ops):
                continue
            offenders.extend(
                f"{relative}:{node.lineno} compares {operand.attr}"
                for operand in (node.left, *node.comparators)
                if isinstance(operand, ast.Attribute) and operand.attr in _RESOLVED_BY_LOOKUP
            )

    assert offenders == [], (
        "cost_model and residency_class are resolved by lookup, never compared by value — "
        "Arch Rev §8.2: " + "; ".join(offenders)
    )


def test_the_embedding_runner_lives_outside_the_control_plane() -> None:
    """It is engine-plane code, like every other runner.

    A runner inside `spark.*` would be reachable by the control plane, and the import-linter
    contract that keeps the two apart is what makes "the manager cannot know" structural rather
    than a matter of everyone remembering.
    """
    root = Path(next(iter(spark.__path__)))

    assert not (root / "embedding.py").exists()
    assert (root.parent.parent / "engine" / "src" / "spark_engine" / "embedding.py").is_file()


def test_the_rerank_runner_lives_outside_the_control_plane() -> None:
    """The second non-generative runner follows the same structural rule."""
    root = Path(next(iter(spark.__path__)))

    assert not (root / "rerank.py").exists()
    assert (root.parent.parent / "engine" / "src" / "spark_engine" / "rerank.py").is_file()


def test_the_ocr_runner_lives_outside_the_control_plane() -> None:
    """S3-M12's third kind follows the same structural rule."""
    root = Path(next(iter(spark.__path__)))

    assert not (root / "ocr.py").exists()
    assert (root.parent.parent / "engine" / "src" / "spark_engine" / "ocr.py").is_file()
