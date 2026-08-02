"""``resolve_model_artefact`` — plugin directory → GGUF file for ``-m``."""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.errors import ConfigurationError
from spark.plugins.artefact import resolve_model_artefact


def test_file_locator_is_returned_as_resolved_path(tmp_path: Path) -> None:
    gguf = tmp_path / "model.gguf"
    gguf.write_bytes(b"gguf")
    assert Path(resolve_model_artefact(str(gguf))) == gguf.resolve()


def test_weights_gguf_wins_in_a_plugin_directory(tmp_path: Path) -> None:
    (tmp_path / "other.gguf").write_bytes(b"a")
    preferred = tmp_path / "weights.gguf"
    preferred.write_bytes(b"b")
    assert Path(resolve_model_artefact(str(tmp_path))) == preferred.resolve()


def test_single_gguf_is_accepted_without_weights_name(tmp_path: Path) -> None:
    only = tmp_path / "bge-m3-FP16.gguf"
    only.write_bytes(b"x")
    assert Path(resolve_model_artefact(str(tmp_path))) == only.resolve()


def test_empty_directory_refuses(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="no weights.gguf"):
        resolve_model_artefact(str(tmp_path))


def test_multiple_ggufs_without_weights_refuse(tmp_path: Path) -> None:
    (tmp_path / "a.gguf").write_bytes(b"a")
    (tmp_path / "b.gguf").write_bytes(b"b")
    with pytest.raises(ConfigurationError, match="multiple"):
        resolve_model_artefact(str(tmp_path))
