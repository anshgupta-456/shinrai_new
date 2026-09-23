"""ASSEMBLE is a table of named functions. A typo is KeyError, never a silent skip."""
from __future__ import annotations

import pytest

from drawing_pipeline.evidence import FUNCTIONS, call


def test_stage4_is_a_named_table():
    assert tuple(FUNCTIONS) == (
        "evidence.empty_document",
        "evidence.empty_page",
        "provenance.mint",
        "provenance.index",
        "provenance.resolve",
        "provenance.drop_unresolvable",
        "provenance.mark_unresolved",
        "evidence.assemble",
        "evidence.from_measure",
        "evidence.wire",
        "evidence.document",
        "parts.assign",
        "parts.relabel",
    )


def test_call_dispatches_by_name():
    out = call("provenance.mint", "ocr", 2)
    assert out == "ocr_002"


def test_unknown_name_is_keyerror():
    with pytest.raises(KeyError):
        call("evidence.crop")
