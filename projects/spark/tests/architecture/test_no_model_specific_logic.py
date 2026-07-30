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

import re
from pathlib import Path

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
