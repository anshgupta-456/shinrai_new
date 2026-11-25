"""test_home_memory_skills_off.py — no turn writes what a later turn obeys (PI-7).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

hermes's ``memory`` tool writes MEMORY.md / USER.md, and hermes reads both back
into the system prompt of EVERY later session in the home — unfenced, with no
approval. Its ``skills`` toolset carries ``skill_manage``, which creates and
edits skills whose descriptions land in the same prompt's skills index. A
SHINRAI home is shared by a whole (tenant, product) and any turn may have read
an outsider's email, so either tool turned one poisoned message into a standing
instruction for every session after it; the threat scan passes policy-shaped
text in English and Japanese alike.

So the home offers neither toolset, and the built-in memory is off too — pinned,
because hermes defaults it ON and would keep reading whatever MEMORY.md is
already on disk. SHINRAI's own memory is fenced and namespace-scoped in Core
(BE/src/lib/memory.ts).

Every absence below has a control showing the same check DOES see the tool when
it is there, so none of them can pass by looking at nothing.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

import pytest

_AGENTS = Path(__file__).resolve().parents[2]
for _p in (str(_AGENTS / "hermes"), str(_AGENTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_TEMPLATE = _AGENTS / "runtime" / "home-template" / "config.yaml"
_MK_HOME = _AGENTS / "runtime" / "mk-home.sh"

# What the two toolsets put in front of the model. skills_list / skill_view only
# read, but hermes ships them in one toolset with skill_manage.
_SELF_WRITE_TOOLS = {"memory", "skill_manage", "skills_list", "skill_view"}


def _listed_toolsets() -> list[str]:
    """The api_server list as written — the same parse ops/ws-tool-audit.py uses."""
    text = _TEMPLATE.read_text(encoding="utf-8")
    block = re.search(r"platform_toolsets:\s*\n\s*api_server:\s*\n((?:\s*-\s*\w+\n)+)", text)
    assert block, "platform_toolsets.api_server not found in the home template"
    return re.findall(r"-\s*(\w+)", block.group(1))


def _product_toolsets() -> list[list[str]]:
    """Each product's TOOLSET_LINES, parsed out of mk-home.sh rather than restated."""
    text = _MK_HOME.read_text(encoding="utf-8")
    lists = [m.group(1).split() for m in re.finditer(r"TOOLSET_LINES=\(([^)]*)\)", text)]
    assert len(lists) >= 3, f"expected the corporate, factory and education lists: {lists}"
    return lists


def _home_config(product_toolsets: list[str]) -> dict:
    """The template as mk-home.sh writes it into a home, parsed."""
    yaml = pytest.importorskip("yaml")
    subst = {
        "__GENIUS_BASE_URL__": "http://127.0.0.1:8003/v1",
        "__MODEL_NAME__": "shinrai-genius",
        "__GENIUS_THINKING__": "true",
        "__GENIUS_MAX_TOKENS__": "8192",
        "__DELEGATION_MAX_CHILDREN__": "8",
        "__GENIUS_API_KEY__": "",
    }
    out = []
    for line in _TEMPLATE.read_text(encoding="utf-8").splitlines():
        if line == "__PRODUCT_TOOLSETS__":
            out += [f"    - {ts}" for ts in product_toolsets]
        elif line == "__GENIUS_SAMPLING__":
            out.append("    temperature: 0")
        else:
            for key, value in subst.items():
                line = line.replace(key, value)
            out.append(line)
    return yaml.safe_load("\n".join(out) + "\n")


def _hermes():
    try:
        from hermes_cli.config import DEFAULT_CONFIG, _deep_merge
        from hermes_cli.tools_config import _get_platform_tools
        from toolsets import resolve_multiple_toolsets
    except Exception as exc:  # hermes tree not importable here
        pytest.skip(f"hermes tree unavailable: {exc}")
    return DEFAULT_CONFIG, _deep_merge, _get_platform_tools, resolve_multiple_toolsets


def _model_tools(cfg: dict) -> set[str]:
    """Resolved by hermes's own code, the way api_server._create_agent does it."""
    _, _, platform_tools, resolve = _hermes()
    return set(resolve(sorted(platform_tools(cfg, "api_server"))))


def test_api_server_lists_neither_memory_nor_skills() -> None:
    listed = _listed_toolsets()
    assert {"clarify", "web", "vision"} <= set(listed), f"parsed the wrong block: {listed}"
    assert "memory" not in listed, "memory writes MEMORY.md / USER.md, which every later session obeys"
    assert "skills" not in listed, "skills brings skill_manage, which writes what every later session obeys"


def test_mk_home_adds_neither_back() -> None:
    for toolsets in _product_toolsets():
        assert any(ts.startswith("shinrai_") for ts in toolsets), toolsets
        assert not {"memory", "skills"} & set(toolsets), toolsets


@pytest.mark.parametrize("index", [0, 1, 2], ids=["corporate", "factory", "education"])
def test_no_home_offers_a_tool_that_writes_the_prompt(index: int) -> None:
    cfg = _home_config(_product_toolsets()[index])
    tools = _model_tools(cfg)
    assert {"clarify", "vision_analyze"} <= tools, f"resolution came back hollow: {sorted(tools)}"
    assert not tools & _SELF_WRITE_TOOLS, sorted(tools & _SELF_WRITE_TOOLS)

    # CONTROL: put the two toolsets back and the same resolution reports them.
    restored = copy.deepcopy(cfg)
    restored["platform_toolsets"]["api_server"] += ["memory", "skills"]
    assert {"memory", "skill_manage"} <= _model_tools(restored)


def test_builtin_memory_stays_off_after_hermes_merges_its_defaults() -> None:
    default_config, deep_merge, _, _ = _hermes()
    cfg = _home_config(_product_toolsets()[0])
    assert cfg["memory"] == {"memory_enabled": False, "user_profile_enabled": False}, cfg["memory"]
    # load_config() is DEFAULT_CONFIG deep-merged with the home's file; hermes's
    # own defaults are ON, so only the home's explicit false keeps them off.
    merged = deep_merge(copy.deepcopy(default_config), cfg)["memory"]
    assert merged["memory_enabled"] is False and merged["user_profile_enabled"] is False, merged
