"""No model family may be named in ``src/``.

The manifest is the entire contract: the runtime reads declared numbers and capabilities and
never introspects weights. That claim is cheap to make and expensive to keep, because the
first violation is never a branch — it is a name. A constant called ``GEMMA_KV_BYTES``, a
comment explaining what "the 26B" needs, a special case "just for the vision model": each is
individually reasonable, and together they are the reason the plugin boundary stops being
real and adding a model stops being a file drop.

So the test is on the vocabulary rather than on the control flow. A name cannot appear
without someone deciding to write it, and a reviewer who has to delete a family name in order
to make CI pass has been asked the right question: what does the manifest need to declare so
that this knowledge does not have to live in the runtime?

Test files are exempt. A test may legitimately name a real model, because a fixture
describing a plausible artifact is more honest than one describing ``model-a``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Final

import spark

FORBIDDEN_NAMES = (
    "gemma",
    r"llama(?!\.?cpp)",
    "qwen",
    "mistral",
    "deepseek",
    "phi-3",
    "gpt-4",
    "claude",
    "whisper",
    "bge-m3",
)
"""Families this project has actually run, plus the ones a contributor is most likely to
reach for. Not exhaustive by construction — an allow-list of every model in the world is not
writable. It is a tripwire on the names that would really appear.

``llama.cpp`` is excluded because it is an *engine*, and the runner enum has to name the
engines it can host. The distinction is the whole point: knowing that a runner speaks
llama.cpp's ABI is architecture, knowing that a model is a Llama is model-specific
knowledge that belongs in a manifest."""

ALLOWED: frozenset[str] = frozenset(
    {
        "plugins/args.py",  # The llama.cpp engine's executable is literally named "llama-server".
    }
)
"""Empty, and worth keeping that way. If a genuine exception ever arrives it belongs here
with the reason written next to it, so that the exception is reviewable rather than a
weakened pattern nobody notices."""

_WORD = re.compile("|".join(FORBIDDEN_NAMES), re.IGNORECASE)


def _sources() -> list[Path]:
    paths: list[Path] = []
    root = Path(next(iter(spark.__path__)))
    paths.extend(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)

    engine_root = root.parent.parent / "engine" / "src" / "spark_engine"
    if engine_root.exists():
        paths.extend(path for path in engine_root.rglob("*.py") if "__pycache__" not in path.parts)

    return sorted(paths)


def test_no_model_family_is_named_in_the_runtime() -> None:
    root = Path(next(iter(spark.__path__)))
    engine_root = root.parent.parent / "engine" / "src" / "spark_engine"
    offenders: list[str] = []
    for path in _sources():
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError:
            relative = path.relative_to(engine_root).as_posix()
        if relative in ALLOWED:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            match = _WORD.search(line)
            if match is not None:
                offenders.append(f"{relative}:{number} names '{match.group(0)}'")
    assert offenders == [], (
        "the runtime must contain no model-specific knowledge; declare it in a manifest: "
        + "; ".join(offenders)
    )


_FAMILY_DECLARATION_ONLY: Final = frozenset({"models/manifest.py"})
"""The schema may name the field it declares. Nothing else may read it."""


def test_metadata_family_is_never_read_on_a_decision_path() -> None:
    """**Arch Rev §8.1 C3 approved `metadata.family` on one condition, and this is it.**

    The field exists so an operator can group artifacts for eval-gating and answer "which
    models are affected" during an incident without parsing names. The document is explicit
    about the price of that convenience:

    > *"**Never read on a decision path** — an architecture test must assert no module branches
    > on it."*

    Without this test the field is strictly worse than no field: a legible, documented,
    already-populated way to reintroduce exactly the model-specific branching that
    `test_no_model_family_is_named_in_the_runtime` above exists to prevent. `family == "gemma"`
    passes *that* test, because it names no family in source — the family is in the manifest.

    Parsed with `ast` rather than matched with a regex, and the difference is not fastidiousness:
    the first version of this test flagged its own docstring for containing the words it
    forbids. An attribute access is a syntactic fact, so it is read as one.
    """
    root = Path(next(iter(spark.__path__)))
    engine_root = root.parent.parent / "engine" / "src" / "spark_engine"
    offenders: list[str] = []

    for path in _sources():
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError:
            relative = path.relative_to(engine_root).as_posix()
        if relative in _FAMILY_DECLARATION_ONLY:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders.extend(
            f"{relative}:{node.lineno}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr == "family"
        )

    assert offenders == [], (
        "metadata.family is metadata, not a routing input. Arch Rev §8.1 C3 approved it only "
        "on the condition that nothing branches on it: " + "; ".join(offenders)
    )
