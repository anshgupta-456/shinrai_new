"""test_persona_intended_toolsets.py — a persona's intent names only what a home offers.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

``intended_toolsets`` is documentation, never a gate (D-007): the runtime home's
config.yaml decides what the model can call. Documentation that lists a toolset
no home offers is wrong in the one way that matters here: ``memory`` and
``skills`` were taken out of every home because each writes what every later
session obeys (PI-7, test_home_memory_skills_off.py), and a persona still
listing them reads as if they were meant to come back.

Every persona that lists intended toolsets is checked.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
_PERSONAS = _AGENTS / "shinrai" / "personas"
_TEMPLATE = _AGENTS / "runtime" / "home-template" / "config.yaml"
_MK_HOME = _AGENTS / "runtime" / "mk-home.sh"

_CHECKED = ("assistant", "orchestrator", "inbox", "calendar", "grading", "exams")


def _offered_by_some_home() -> set[str]:
    """api_server's list in the template plus every product's TOOLSET_LINES."""
    template = _TEMPLATE.read_text(encoding="utf-8")
    block = re.search(r"platform_toolsets:\s*\n\s*api_server:\s*\n((?:\s*-\s*\w+\n)+)", template)
    assert block, "platform_toolsets.api_server not found in the home template"
    offered = set(re.findall(r"-\s*(\w+)", block.group(1)))
    lines = re.findall(r"TOOLSET_LINES=\(([^)]*)\)", _MK_HOME.read_text(encoding="utf-8"))
    assert len(lines) >= 3, f"expected the corporate, factory and education lists: {lines}"
    for line in lines:
        offered |= set(line.split())
    return offered


def _intended(persona: str) -> list[str]:
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load((_PERSONAS / f"{persona}.yaml").read_text(encoding="utf-8"))
    assert doc["key"] == persona
    listed = doc.get("intended_toolsets")
    assert isinstance(listed, list) and listed, f"{persona}: no intended_toolsets list"
    return listed


@pytest.mark.parametrize("persona", _CHECKED)
def test_intended_toolsets_are_offered_by_a_home(persona: str) -> None:
    offered = _offered_by_some_home()
    # CONTROL: the parse sees the toolsets that ARE offered and not the two that
    # were taken out, so the check below cannot pass by reading nothing.
    assert {"web", "session_search", "shinrai_inbox", "shinrai_brain"} <= offered, sorted(offered)
    assert not {"memory", "skills"} & offered, sorted(offered)

    missing = [ts for ts in _intended(persona) if ts not in offered]
    assert not missing, f"{persona}.yaml intends toolsets no home offers: {missing}"
