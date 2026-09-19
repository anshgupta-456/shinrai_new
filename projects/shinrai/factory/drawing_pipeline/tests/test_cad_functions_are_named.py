"""BUILD is a table of named functions. A typo is KeyError, never a silent skip."""
from __future__ import annotations

import pytest

from drawing_pipeline.cad import FUNCTIONS, call


def test_stage7_is_a_named_table():
    assert tuple(FUNCTIONS)[:6] == (
        "cad.build",
        "cad.solve",
        "cad.standards",
        "cad.sheetmetal",
        "cad.features",
        "cad.dof",
    )
    assert "cad.cam" in FUNCTIONS
    assert "cad.validate" in FUNCTIONS
    assert "cad.dfm" in FUNCTIONS
    assert "cad.deliver" in FUNCTIONS


def test_unknown_name_is_keyerror():
    with pytest.raises(KeyError):
        call("cad.crop")
