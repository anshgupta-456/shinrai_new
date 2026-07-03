"""Genius skill loader for FACTORY CAD extraction / reverify.

Skills are versioned markdown playbooks under vision/skills/. They become the
system prompts for the vision genius. Loading is fail-soft: if the file is
missing (or a deployment strips it), callers pass an embedded default so the
pipeline never breaks.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
from pathlib import Path

_SKILLS_DIR = Path(os.environ.get("FACTORY_SKILLS_DIR", str(Path(__file__).parent / "skills")))

# Small cache so we read each skill file once per process.
_CACHE: dict[str, str] = {}


def load_skill(name: str, default: str = "") -> str:
    """Return the text of skill `name` (without .md), or `default` if unavailable.

    Set FACTORY_SKILLS_DISABLE=1 to force the embedded default (useful to A/B the
    skill vs the baseline prompt).
    """
    if os.environ.get("FACTORY_SKILLS_DISABLE") == "1":
        return default
    if name in _CACHE:
        return _CACHE[name] or default
    path = _SKILLS_DIR / f"{name}.md"
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        text = ""
    _CACHE[name] = text
    return text or default
