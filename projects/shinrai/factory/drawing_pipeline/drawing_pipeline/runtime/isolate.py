"""Isolation — §7A.4. One failure is one empty collection, recorded, never swallowed."""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

_EMPTY = {
    "producer": (),
    "region": None,
    "page": None,
    "part": None,
}


def isolate(level: str, name: str, fn: Callable, *args: Any, **kwargs: Any) -> dict[str, Any]:
    try:
        value = fn(*args, **kwargs)
        return {"level": level, "name": name, "value": value, "errors": ()}
    except Exception as exc:  # noqa: BLE001 — recorded, never a failed document
        empty = dict(_EMPTY)
        empty["part"] = {"status": "failed", "reason": f"{name}: {exc}"}
        return {
            "level": level,
            "name": name,
            "value": empty.get(level, ()),
            "errors": (f"{name}: {type(exc).__name__}: {exc}",),
        }


def _stage_ok(_state: dict, boxed: dict) -> dict:
    return boxed["value"]


def _stage_failed(state: dict, boxed: dict) -> dict:
    return {**state, "stage_errors": tuple(state.get("stage_errors") or ()) + tuple(boxed["errors"])}


_STAGED = {True: _stage_ok, False: _stage_failed}


def staged(name: str, fn: Callable, state: dict) -> dict:
    """§7A.4 at DOCUMENT level — one stage, one recorded reason, carry on.

    The rule is "one failure is one empty collection, recorded, never
    swallowed", and it was applied in exactly one place: per page, inside
    READ. Stages 4-9 had none, so an `IndexError` in a tolerance lookup ended
    `596-BIN` twelve minutes in, writing no IR and no verify report.

    A raising stage loses its own output and nothing else: the job dict comes
    through unchanged, every later stage still runs, and the reason lands in
    `stage_errors`."""
    boxed = isolate("document", name, fn, state)
    return _STAGED[isinstance(boxed["value"], dict)](state, boxed)


def carry_unknown(kind: str, raw: Any) -> dict[str, Any]:
    return {"kind": kind, "status": "unknown", "raw": raw}


def sanitize_ir(ir: Any) -> Any:
    """No NaN or infinity may enter the IR."""
    return _cell(ir)


def _cell(value: Any) -> Any:
    by_type = {
        float: lambda v: _FINITE[math.isfinite(v)](v),
        dict: lambda v: {k: _cell(item) for k, item in v.items()},
        list: lambda v: [_cell(item) for item in v],
        tuple: lambda v: tuple(_cell(item) for item in v),
    }
    return by_type.get(type(value), lambda v: v)(value)


def _finite(value: float) -> float:
    return value


def _not_finite(value: float) -> None:
    """NaN and infinity leave the IR as null -- never as a number."""
    return None


#: A ternary is a branch. The rule is the same here as everywhere in this tree.
_FINITE = {True: _finite, False: _not_finite}

