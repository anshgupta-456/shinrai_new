"""Validate the curated product-agent skills are well-formed.
Run: python3 projects/shinrai/agents/shinrai/tests/test_skills.py
Also discoverable by pytest. Producer: SHRISTYVERSE G.K (JAPAN).

A malformed SKILL.md (missing name/description, name≠dir) would be silently
dropped by the hermes skills loader → the agent never sees the skill. These
checks fail loudly instead, and pin the on-prem invariants we require every
shipped skill's TEXT to honor (it's instructions the agent will follow).
"""
import os
import re

_SKILLS_DIR = os.path.join(os.path.dirname(__file__), "..", "skills")
_EXPECTED = {"define-goal", "create-plan"}

_fails = 0


def check(name, fn):
    global _fails
    try:
        fn()
        print(f"  ok  {name}")
    except AssertionError as e:
        _fails += 1
        print(f"  FAIL {name}: {e}")


def _parse_frontmatter(text):
    """Minimal `---`-fenced YAML-ish frontmatter parse (zero-dep): returns
    (dict_of_top_level_scalars, body). Mirrors what the hermes loader extracts
    for name/description without needing PyYAML."""
    assert text.startswith("---"), "SKILL.md must start with a --- frontmatter fence"
    end = text.find("\n---", 3)
    assert end != -1, "frontmatter fence is not closed"
    fm_block = text[3:end].strip("\n")
    body = text[end + 4:]
    fm = {}
    for line in fm_block.splitlines():
        # top-level "key: value" only (ignore nested metadata: indented lines)
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip()
    return fm, body


def _skill_dirs():
    return sorted(
        d for d in os.listdir(_SKILLS_DIR)
        if os.path.isdir(os.path.join(_SKILLS_DIR, d)) and not d.startswith(".")
    )


def test_expected_skills_present():
    found = set(_skill_dirs())
    missing = _EXPECTED - found
    assert not missing, f"missing curated skills: {missing}"


def test_every_skill_wellformed():
    for d in _skill_dirs():
        path = os.path.join(_SKILLS_DIR, d, "SKILL.md")
        assert os.path.isfile(path), f"{d}/SKILL.md missing"
        with open(path, encoding="utf-8") as f:
            text = f.read()
        fm, body = _parse_frontmatter(text)
        assert fm.get("name"), f"{d}: frontmatter missing 'name'"
        assert fm["name"] == d, f"{d}: name '{fm['name']}' must match dir '{d}'"
        desc = fm.get("description", "")
        assert len(desc) >= 40, f"{d}: description too thin (trigger guidance must be specific)"
        assert "## Workflow" in body, f"{d}: body missing a '## Workflow' section"


def test_skills_honor_invariants_in_text():
    # Each skill is instructions the agent follows — its text must reinforce the
    # approve-then-send + namespace doctrine and must not invite cloud egress.
    for d in _skill_dirs():
        with open(os.path.join(_SKILLS_DIR, d, "SKILL.md"), encoding="utf-8") as f:
            text = f.read().lower()
        assert "approve" in text or "approval" in text, f"{d}: should reference the approve-then-send gate"
        assert "namespace" in text or "tenant" in text, f"{d}: should reference namespace isolation"
        # no skill should instruct uploading tenant data to an external cloud service
        for bad in ("upload to the cloud", "send to openai", "post to https://api."):
            assert bad not in text, f"{d}: contains an egress-shaped instruction ({bad!r})"


if __name__ == "__main__":
    print("test_skills:")
    check("expected skills present", test_expected_skills_present)
    check("every skill well-formed", test_every_skill_wellformed)
    check("skills honor invariants in text", test_skills_honor_invariants_in_text)
    print("FAILED" if _fails else "ALL PASS")
    raise SystemExit(1 if _fails else 0)
