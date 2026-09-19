"""Learned weight paths are a table. Missing files are False, never a fetch."""
from __future__ import annotations

from pathlib import Path

import pytest

from drawing_pipeline.geometry.learned.weights import KEYS, present


def test_present_is_false_when_no_files_are_deployed():
    table = present()
    assert tuple(table) == tuple(KEYS)
    assert all(value is False for value in table.values())


def test_present_sees_an_explicit_file(monkeypatch, tmp_path):
    weights = tmp_path / "sam.pt"
    weights.write_bytes(b"not-a-real-checkpoint")
    monkeypatch.setenv("DRAWING_PIPELINE_SAM_WEIGHTS", str(weights))
    assert present("sam") is True
    assert present("mlsd") is False


def test_unknown_weight_name_is_keyerror():
    with pytest.raises(KeyError):
        present("yolo")


def test_root_dir_does_not_invent_a_missing_file(monkeypatch, tmp_path):
    monkeypatch.setenv("DRAWING_PIPELINE_WEIGHTS", str(tmp_path))
    assert present("sam") is False
    (tmp_path / "sam.pt").write_bytes(b"x")
    assert present("sam") is True
    assert Path(tmp_path / "sam.pt").is_file()
