"""REPRESENT is a table of named functions. A typo is KeyError, never a silent skip."""
from __future__ import annotations

import pytest

from drawing_pipeline.ir import FUNCTIONS, call


def test_stage6_is_a_named_table():
    assert tuple(FUNCTIONS) == (
        "ir.represent",
        "ir.features",
        "ir.dimensions",
        "ir.relationships",
        "ir.parse_document",
        "ir.parse_feature",
        "ir.driving",
        "ir.constraints",
    )


def test_unknown_name_is_keyerror():
    with pytest.raises(KeyError):
        call("ir.crop")
