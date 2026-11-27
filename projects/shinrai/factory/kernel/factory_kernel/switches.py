"""Per-job switch overrides, so an A/B run does not restart the API four times.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Phase 0 of `CAD-ARCHITECTURE-PLAN-2026-09-05.md` is four passes over the same pairs
with two switches crossed — crops on/off, EUD on/off. Every switch is read from the
environment at call time, which means "the API's environment": the 2026-09-04 re-score
restarted the API from the tree before each pass, and passes were comparable only because
someone remembered to. A config that lives in a process's environment is also a config
the job record cannot see, so a run and its result are joined only by a log line.

WHAT. A context variable that ``switch(name)`` consults BEFORE the environment. The API
sets it for the duration of one job from the job record, and the record carries the
mapping, so the config is attributable per job and a pass needs no restart. Readers keep
their defaults and their env fallback: with no override active nothing changes.

WHAT IT IS NOT. A way for a client to reconfigure production. The API honours the header
only when ``FACTORY_ALLOW_SWITCH_OVERRIDES=1`` is set on the process — off by default —
and refuses (403, not silently ignores) a header it will not apply, because an A/B run
that quietly ran the default config would report a difference that was never tested.
Names are allow-listed; values are a short token. Nothing here reads a file or a secret.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import re
from typing import Iterator

#: Every switch a job may override. Import-time constants (the Qwen lane's budgets, the
#: render DPI) are deliberately absent: they cannot change per job and listing them
#: would promise a control that does not exist.
ALLOWED_SWITCHES: frozenset[str] = frozenset(
    {
        "FACTORY_VIEW_CROPS",
        "FACTORY_VIEW_CROPS_MAX",
        "FACTORY_VLM_JSON_SCHEMA",
        "FACTORY_FEATURE_CAP_MAX",
        "FACTORY_EXTENT_BINDING",
        "FACTORY_CALLOUT_REREAD",
        "FACTORY_VECTOR_PDF",
        "FACTORY_INK_FACES",
        "FACTORY_INK_DIMENSIONS",
        "FACTORY_INK_HOLES",
        "FACTORY_SIDE_VIEW_DEPTH",
        "FACTORY_PART_CROPS",
        "FACTORY_BEST_OF_N",
        "FACTORY_EUD",
        "FACTORY_EUD_MULTIPASS",
        "FACTORY_REPROJECTION_GATE",
        "FACTORY_EDGE_SCORER",
        "FACTORY_SKETCH_VERDICT",
        "FACTORY_INK_LOOPS",
        "FACTORY_INK_LOOP_SEAL_MM",
        "FACTORY_INK_LOOP_BRIDGE_MM",
        "FACTORY_INK_LOOP_OPEN_MM",
        "FACTORY_INK_LOOP_TABLE_GUARD",
        "FACTORY_INK_LOOP_MAX_LEVEL",
        "FACTORY_HOLE_SYMBOLS",
        "FACTORY_SLOT_SYMBOLS",
        "FACTORY_HOLE_SIZES",
        "FACTORY_CORNER_RADII",
        "FACTORY_BRACKET_DETAILS",
        "FACTORY_HOLE_COLUMN",
        "FACTORY_REQUIRE_VISION",
        "FACTORY_EXTENT_FROM_INK",
        "FACTORY_BEND_LOOK",
        "FACTORY_SECTION_LOOK",
        "FACTORY_FACE_VIEW_STITCH",
        "FACTORY_PLATE_CHAINS",
        "FACTORY_DRAWN_HOLE_SIZE",
        "FACTORY_STACKED_PARTS",
        "FACTORY_CENTRE_THREAD_HOLE",
        "FACTORY_ALWAYS_EMIT",
        "FACTORY_VERTICAL_REREAD",
        "FACTORY_MATERIAL_REREAD",
        "FACTORY_MATERIAL_ZOOM",
        "FACTORY_VERTICAL_ASPECT",
        "FACTORY_HOLE_SYMBOL_MIN_SCORE",
    }
)

_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_ON = ("1", "true", "on", "yes")
_OFF = ("0", "false", "off", "none", "no")

_OVERRIDES: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "factory_switch_overrides", default=None
)


def switch(name: str, default: str = "") -> str:
    """The active value of a switch: the job's override, else the environment."""
    overrides = _OVERRIDES.get()
    if overrides and name in overrides:
        return overrides[name]
    value = os.environ.get(name)
    return default if value is None else value


def switch_on(name: str, *, default: bool) -> bool:
    """A boolean switch. Unrecognised text keeps the default rather than guessing."""
    raw = switch(name, "").strip().lower()
    if raw in _ON:
        return True
    if raw in _OFF:
        return False
    return default


def active_overrides() -> dict[str, str]:
    return dict(_OVERRIDES.get() or {})


@contextlib.contextmanager
def override_switches(mapping: dict[str, str] | None) -> Iterator[None]:
    """Apply ``mapping`` for the block. Unknown names are dropped, not applied."""
    clean = {k: v for k, v in (mapping or {}).items() if k in ALLOWED_SWITCHES}
    token = _OVERRIDES.set(clean or None)
    try:
        yield
    finally:
        _OVERRIDES.reset(token)


def switch_overrides_allowed() -> bool:
    return os.environ.get("FACTORY_ALLOW_SWITCH_OVERRIDES", "").strip().lower() in _ON


def parse_switch_header(raw: str | None) -> tuple[dict[str, str], list[str]]:
    """``"FACTORY_VIEW_CROPS=1, FACTORY_EUD=0"`` → ``({...}, rejected)``.

    A name outside the allow-list or a value that is not a short token is rejected and
    NAMED, so the caller can refuse the whole request rather than run part of it.
    """
    out: dict[str, str] = {}
    rejected: list[str] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        name, sep, value = part.partition("=")
        name, value = name.strip().upper(), value.strip()
        if not sep or name not in ALLOWED_SWITCHES or not _TOKEN.match(value):
            rejected.append(part)
            continue
        out[name] = value
    return out, rejected
