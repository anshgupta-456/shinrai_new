"""INTERPRET is a table of named functions. A typo is KeyError, never a silent skip."""
from __future__ import annotations

import pytest

from drawing_pipeline.semantic import FUNCTIONS, PLUGINS, call


def test_stage5_is_a_named_table():
    assert tuple(FUNCTIONS) == (
        "semantic.interpret",
        "semantic.ask",
        "semantic.schema",
        "semantic.value_keys",
        "semantic.plugins",
        "plugins.register",
        "skills.load",
        "skills.bundle",
    )


def test_unknown_name_is_keyerror():
    with pytest.raises(KeyError):
        call("semantic.crop")


def test_plugins_are_a_named_table():
    names = call("semantic.plugins")
    assert "qwen" in names
    assert "cpu" in names
    assert tuple(PLUGINS)


def test_unknown_plugin_is_keyerror():
    with pytest.raises(KeyError):
        call("semantic.ask", page={}, package_page={}, skills=(), plugin="not_a_model")
