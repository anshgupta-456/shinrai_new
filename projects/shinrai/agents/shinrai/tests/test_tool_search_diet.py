"""test_tool_search_diet.py — the moat is never hidden behind a bridge (E2.3).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

hermes ships progressive tool disclosure: past a share of the context window,
"deferrable" tools leave the model-visible array and are replaced by three
bridge tools (tool_search / tool_describe / tool_call). It is ON in `auto` mode
for every SHINRAI home — model_tools.get_tool_definitions() calls
assemble_tool_defs() on every assembly — and today it simply never fires,
because our schemas are under the threshold.

The reason that matters is WHO would be deferred. hermes never defers its own
core tools, and every generic platform tool a SHINRAI home enables (clarify,
delegate_task, memory, todo, session_search, skills_*, web_search) is already
in that core list. So the deferrable set in a SHINRAI home is exactly the
SHINRAI tools: the moat's mint tools and the agent's eyes. The first thing tool
search would hide, on the day the tool count crosses the threshold, is
`exam_publish` and `grading_commit`.

E2.3 pins them. These tests hold that pin in place.

NON-VACUITY IS THE WHOLE POINT HERE (education-known-issues E-010): every
assertion below is paired with a POSITIVE CONTROL, because
`is_deferrable_tool_name` returns False both for a pinned tool AND for a tool
the registry has never heard of. Without a control, this file would pass just as
happily with the pin deleted — the exact class of test that let E-R01 ship.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shinrai.mint_toolsets import SHINRAI_NEVER_DEFER, SHINRAI_TOOLSETS  # noqa: E402
from shinrai_read.toolsets import (  # noqa: E402
    SHINRAI_READ_NEVER_DEFER,
    SHINRAI_READ_TOOLSETS,
)
from tools import tool_search as ts  # noqa: E402

ALL_PINNED = SHINRAI_NEVER_DEFER | SHINRAI_READ_NEVER_DEFER

# A tool name the registry will report as a plugin tool, standing in for
# whatever P9·4/5 adds next. It is the control: it MUST classify as deferrable,
# or every "not deferrable" assertion in this file proves nothing.
CONTROL_TOOL = "some_future_plugin_tool"


class _StubEntry:
    """The two attributes tool_search reads off a registry entry."""

    def __init__(self, toolset: str) -> None:
        self.toolset = toolset


@pytest.fixture
def registry_knows_everything(monkeypatch: pytest.MonkeyPatch):
    """Make the registry answer for every tool name, as it does on the WS.

    On a dev box without the hermes venv the SHINRAI tools are not registered,
    and `is_deferrable_tool_name` short-circuits to False on a missing entry.
    That would make the pin untestable here — the assertions would pass for the
    wrong reason. Stubbing the registry removes that escape hatch, so the ONLY
    thing that can keep a SHINRAI tool out of the deferrable set is the pin.
    """
    from tools.registry import registry

    monkeypatch.setattr(
        registry, "get_entry", lambda name: _StubEntry("shinrai_overlay"), raising=False
    )
    return registry


def test_every_shinrai_tool_is_pinned() -> None:
    """The pin covers the whole SHINRAI surface — mint tools AND read tools."""
    core = ts._core_tool_names()
    missing = sorted(name for name in ALL_PINNED if name not in core)
    assert missing == [], f"unpinned SHINRAI tools would be deferrable: {missing}"


def _hermes_toolsets():
    """Load hermes's own `toolsets` module BY PATH."""
    import importlib.util

    path = _AGENTS / "hermes" / "toolsets.py"
    spec = importlib.util.spec_from_file_location("_hermes_toolsets_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def toolsets_resolves_like_production(monkeypatch: pytest.MonkeyPatch):
    """Make a bare `import toolsets` mean HERMES's module, as it does live.

    Production PYTHONPATH is `agents/` + `agents/hermes/` (never `agents/shinrai/`).
    Pytest can put the overlay package directory on the path; pin sys.modules so
    the diet tests measure the pin rather than the invocation. E-016 is the
    stronger gate: the overlay must not occupy the filename `toolsets.py` at all.
    """
    monkeypatch.setitem(sys.modules, "toolsets", _hermes_toolsets())


def test_overlay_cannot_shadow_hermes_toolsets(monkeypatch: pytest.MonkeyPatch) -> None:
    """E-016: shinrai/toolsets.py made `import toolsets` path-order-dependent.

    pytest tests/ from the overlay package put that directory first, so the
    overlay won; `_core_tool_names()` swallowed the missing `_HERMES_CORE_TOOLS`
    and the pin looked broken. The overlay must not occupy that top-level name,
    even when its directory is prepended.
    """
    assert not (_AGENTS / "shinrai" / "toolsets.py").exists(), (
        "agents/shinrai/toolsets.py shadows hermes on a bare `import toolsets`"
    )
    monkeypatch.syspath_prepend(str(_AGENTS / "hermes"))
    monkeypatch.syspath_prepend(str(_AGENTS / "shinrai"))
    monkeypatch.delitem(sys.modules, "toolsets", raising=False)
    import importlib

    mod = importlib.import_module("toolsets")
    assert hasattr(mod, "_HERMES_CORE_TOOLS"), (
        f"bare import toolsets resolved {getattr(mod, '__file__', '?')}, not hermes"
    )


def test_pin_still_unions_hermes_own_core_set() -> None:
    """Ours is ADDITIVE. Weakening hermes's pin to install our own is a defect."""
    hermes_core = _hermes_toolsets()._HERMES_CORE_TOOLS

    core = ts._core_tool_names()
    missing = sorted(name for name in hermes_core if name not in core)
    assert missing == [], f"vendored pin dropped hermes core tools: {missing}"


def test_pin_is_derived_from_the_toolsets_not_restated() -> None:
    """A hand-maintained second list is how the pin would silently go stale.

    Adding a tool to a toolset must pin it with no further action, so this
    asserts the sets are equal to what the toolset dicts declare — not merely
    that they overlap.
    """
    declared_mint = {t for ts_ in SHINRAI_TOOLSETS.values() for t in ts_.get("tools", ())}
    declared_read = {t for ts_ in SHINRAI_READ_TOOLSETS.values() for t in ts_.get("tools", ())}
    assert SHINRAI_NEVER_DEFER == declared_mint
    assert SHINRAI_READ_NEVER_DEFER == declared_read


def test_control_tool_is_deferrable(registry_knows_everything) -> None:
    """POSITIVE CONTROL. If this fails, every assertion below is vacuous."""
    assert ts.is_deferrable_tool_name(CONTROL_TOOL) is True


@pytest.mark.parametrize("tool", sorted(ALL_PINNED))
def test_shinrai_tool_is_not_deferrable(tool: str, registry_knows_everything) -> None:
    """Even with a registry entry that would otherwise make it deferrable."""
    assert ts.is_deferrable_tool_name(tool) is False


def _defs(*names: str) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": n,
                "description": "x" * 200,
                "parameters": {"type": "object", "properties": {}},
            },
        }
        for n in names
    ]


def test_assembly_never_hides_a_mint_tool_even_forced_on(registry_knows_everything) -> None:
    """The end-to-end property, with the threshold gate forced out of the way.

    `enabled="on"` is the worst case: activate whenever there is anything at all
    to defer. The mint tools must still be in the array the model sees, and the
    control tool must still be deferred — otherwise this passed because tool
    search did nothing.
    """
    cfg = ts.ToolSearchConfig.from_raw({"enabled": "on"})
    result = ts.assemble_tool_defs(
        _defs("exam_publish", "grading_commit", "file_read", CONTROL_TOOL),
        context_length=64000,
        config=cfg,
    )
    visible = {(d.get("function") or {}).get("name") for d in result.tool_defs}

    assert result.activated is True, "control tool should have triggered activation"
    assert result.deferred_count == 1, "only the control tool should have deferred"
    assert CONTROL_TOOL not in visible
    for tool in ("exam_publish", "grading_commit", "file_read"):
        assert tool in visible, f"{tool} was hidden behind the tool_search bridge"


def test_shipped_config_default_is_auto() -> None:
    """The home template declares `auto`; an absent key resolves to the same.

    Pinned in a test because the declaration in home-template/config.yaml is
    documentation until something checks it, and `off` would quietly retire the
    mechanism for the MCP/plugin tools it is genuinely for.
    """
    assert ts.ToolSearchConfig.from_raw(None).enabled == "auto"
    assert ts.ToolSearchConfig.from_raw({"enabled": "auto", "threshold_pct": 10}).enabled == "auto"


def test_home_template_enables_vision_for_photographed_sheets() -> None:
    """E2.4 — vision_analyze must be on the api_server allow-list, not only in hermes.

    shinrai-genius is a custom alias, so models.dev has no caps. Without
    ``supports_vision: true`` Hermes treats the 26B+mmproj as text-only and
    runs vision_analyze on the same GPU before every native image turn
    (double prefill). ``image_input_mode: native`` is the matching agent
    routing pin.
    """
    text = (_AGENTS / "runtime" / "home-template" / "config.yaml").read_text(encoding="utf-8")
    assert "    - vision\n" in text
    assert "  supports_vision: true\n" in text
    assert "  image_input_mode: native\n" in text
    # hermes rejects a tasks[] longer than this cap (no overflow queue).
    # The cap is STAMPED by mk-home from SHINRAI_AGENT_PARALLEL — the same env
    # Core's agentParallelism.ts reads (default 8, clamp [1,32]) — so the two
    # sides cannot drift apart the way the hand-edited constant did (4 → 8;
    # education-improvement-plan §4.3). Genius is `-np 1`; children overlap
    # tool I/O, not extra GPU slots.
    assert "  max_concurrent_children: __DELEGATION_MAX_CHILDREN__\n" in text
    # No hardcoded number may reappear in the template — that is the drift.
    assert not re.search(r"max_concurrent_children:\s*\d", text)


def test_grading_persona_forbids_vision_analyze_when_page_already_attached() -> None:
    """Native fast-path vision_analyze re-attaches the page on the next API call."""
    text = (_AGENTS / "shinrai" / "personas" / "grading.yaml").read_text(encoding="utf-8")
    assert "NEVER call vision_analyze" in text
    assert "double vision" in text
    assert "Blank / 未回答" in text
    assert "awarded = 0 only" in text
    assert "MUST call delegate_task" in text
    assert "one child per submission" in text
