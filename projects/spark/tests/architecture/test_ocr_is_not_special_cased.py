"""S3-M12 — OCR is addable by registration alone, not by teaching the control plane.

Mirrors the embedding boundary: nothing outside the OCR modules, the OCR route, the dispatch
table, and the manifest vocabulary may learn that OCR exists as a branch.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import spark

_OCR_MODULES: Final = frozenset(
    {
        "gateway/routes/ocr.py",
        "gateway/dto/requests.py",
        "gateway/dto/responses.py",
        "scheduler/dispatch_registry.py",
        "models/manifest.py",  # RunnerKind.OCR vocabulary
        "plugins/args.py",  # resolve_engine_argv registration
        "interfaces/runner.py",  # ExecuteKind.OCR vocabulary
    }
)

_FORBIDDEN_ATTRS: Final = frozenset({"OCR"})


def _sources() -> list[tuple[str, Path]]:
    root = Path(next(iter(spark.__path__)))
    return [
        (path.relative_to(root).as_posix(), path)
        for path in sorted(root.rglob("*.py"))
        if "__pycache__" not in path.parts
    ]


def test_control_plane_does_not_branch_on_ocr_outside_allowlist() -> None:
    offenders: list[str] = []
    for relative, path in _sources():
        if relative in _OCR_MODULES:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        offenders.extend(
            f"{relative}:{node.lineno} reaches for {node.attr}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and node.attr in _FORBIDDEN_ATTRS
            and isinstance(node.value, ast.Name)
            and node.value.id in {"ExecuteKind", "RunnerKind", "Modality"}
        )
    assert offenders == [], (
        "OCR must be reachable by registration alone; control-plane special cases: "
        + "; ".join(offenders)
    )


def test_ocr_transport_lives_in_the_engine_plane() -> None:
    root = Path(next(iter(spark.__path__)))
    engine = root.parent.parent / "engine" / "src" / "spark_engine"
    assert (engine / "ocr.py").is_file()
    assert (engine / "ocr_transport.py").is_file()
    assert not (root / "ocr_transport.py").exists()
