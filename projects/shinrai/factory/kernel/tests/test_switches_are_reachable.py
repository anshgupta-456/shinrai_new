"""A switch the deploy cannot set is a switch that does not exist.

MEASURED 2026-09-10. Nineteen switches are read through `switches.switch_on` and NOT ONE
of them was passed through `deploy/product/docker-compose.factory-cad.yml`. The code could
turn a lane on; the deploy could not. That covered `FACTORY_ALWAYS_EMIT` — the founder's
standing directive — and the entire ink lane (`ink_faces`, `ink_holes`, `ink_dimensions`)
which was built for this corpus, plus `callout_reread` and `view_crops`, both documented as
"OFF" and therefore unturnable-on.

It is the same defect as an operator registered in a table whose only entry point checks a
different code: registering a thing is not the same as being able to reach it. This test
pins reachability rather than registration, because registration is what kept passing.

Each is wired with an EMPTY default. `switch_on` keeps its coded default for any
unrecognised value, empty included, so an unset variable changes nothing and the default
stays defined in one place. Writing 1/0 into compose would put a second copy of every
default in a file free to drift from the code.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

_FACTORY = Path(__file__).resolve().parents[2]
_REPO = _FACTORY.parents[2]
_COMPOSE = _REPO / "deploy" / "product" / "docker-compose.factory-cad.yml"


def _switches_the_code_reads() -> set[str]:
    names: set[str] = set()
    for path in _FACTORY.rglob("*.py"):
        s = str(path).replace("\\", "/")
        if "/.venv/" in s or "/tests/" in s:
            continue
        try:
            text = io.open(path, encoding="utf-8").read()
        except Exception:  # noqa: BLE001 — an unreadable file is not this test's business
            continue
        names.update(re.findall(r'switch_on\(\s*["\'](FACTORY_[A-Z0-9_]+)["\']', text))
    return names


def test_the_compose_file_is_where_we_think_it_is() -> None:
    """Everything below is vacuous if this path is wrong."""
    assert _COMPOSE.is_file(), _COMPOSE


def test_every_switch_the_code_reads_can_be_set_by_the_deploy() -> None:
    compose = io.open(_COMPOSE, encoding="utf-8").read()
    found = _switches_the_code_reads()
    assert found, "no switch_on() calls found — the scan is broken, not the wiring"
    missing = sorted(n for n in found if f"{n}:" not in compose)
    assert not missing, (
        "these switches are read by the code and cannot be set by the deploy: "
        + ", ".join(missing)
    )


def test_they_are_wired_with_an_empty_default() -> None:
    """So the coded default stays the only default.

    A `1` or `0` here would be a second copy, in a file with no test telling it when the
    code's own default moved.
    """
    compose = io.open(_COMPOSE, encoding="utf-8").read()
    for name in sorted(_switches_the_code_reads()):
        m = re.search(rf"^\s*{name}:\s*(.+)$", compose, re.M)
        assert m, name
        value = m.group(1).strip()
        assert value == "${%s:-}" % name, f"{name} is wired as {value!r}, not an empty default"


def test_the_per_job_override_flag_is_wired_too() -> None:
    """`x-factory-switches` is refused with 403 unless this is set, so an A/B run needs it."""
    compose = io.open(_COMPOSE, encoding="utf-8").read()
    assert "FACTORY_ALLOW_SWITCH_OVERRIDES:" in compose
