"""Factory VLM artefact path resolution (projector beside weights)."""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.errors import ConfigurationError
from spark.plugins.artefact import resolve_mmproj_artefact, resolve_model_artefact


def test_resolve_mmproj_refuses_absolute_and_traversal(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="basename"):
        resolve_mmproj_artefact(str(tmp_path), "/etc/passwd")
    with pytest.raises(ConfigurationError, match="basename"):
        resolve_mmproj_artefact(str(tmp_path), "../mmproj.gguf")


def test_resolve_mmproj_and_weights(tmp_path: Path) -> None:
    (tmp_path / "weights.gguf").write_bytes(b"w")
    (tmp_path / "mmproj.gguf").write_bytes(b"m")
    assert Path(resolve_model_artefact(str(tmp_path))).name == "weights.gguf"
    assert Path(resolve_mmproj_artefact(str(tmp_path), "mmproj.gguf")).name == "mmproj.gguf"


def test_resolve_model_ignores_mmproj_when_counting_ggufs(tmp_path: Path) -> None:
    (tmp_path / "weights.gguf").write_bytes(b"w")
    (tmp_path / "mmproj.gguf").write_bytes(b"m")
    # Still prefers weights.gguf; does not treat mmproj as a second model candidate.
    assert Path(resolve_model_artefact(str(tmp_path))).name == "weights.gguf"
