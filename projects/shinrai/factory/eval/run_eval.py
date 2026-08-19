#!/usr/bin/env python3
"""FACTORY eval — IR dimension accuracy + emitter smoke (P1/P2 gate).

Run: cd projects/factory/kernel && uv run python ../eval/run_eval.py

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"

try:
    from factory_kernel.emit_openscad import emit_openscad
    from factory_kernel.ir import parse_sketch_ir
except ModuleNotFoundError:
    kernel = ROOT.parent / "kernel"
    sys.path.insert(0, str(kernel))
    from factory_kernel.emit_openscad import emit_openscad
    from factory_kernel.ir import parse_sketch_ir


def _dim_value(ir: dict, target: str) -> float | None:
    for dim in ir.get("dimensions", []):
        if dim.get("target") == target:
            return float(dim["value"])
    return None


def _entity_dim(ir: dict, eid: str, prop: str) -> float | None:
    for ent in ir.get("entities", []):
        if ent.get("id") == eid:
            if prop == "w":
                return float(ent.get("width", 0))
            if prop == "h":
                return float(ent.get("height", 0))
            if prop == "d":
                return float(ent.get("diameter", 0))
    return None


def eval_fixture(path: Path) -> tuple[bool, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    expected = data.pop("_expected", {})
    result = parse_sketch_ir(data)
    notes: list[str] = []
    if not result.ok:
        return False, [f"{path.name}: parse failed: {result.errors or result.clarify}"]

    ir = result.ir.model_dump()
    tol = float(expected.get("tolerance_mm", 0.5))

    for check in expected.get("dims", []):
        target = check["target"]
        want = float(check["value"])
        got = _dim_value(ir, target)
        if got is None:
            # fall back to entity field
            if "." in target:
                eid, prop = target.split(".", 1)
                got = _entity_dim(ir, eid, prop)
        if got is None:
            notes.append(f"{path.name}: missing dim {target}")
            continue
        if abs(got - want) > tol:
            notes.append(f"{path.name}: {target} want={want} got={got}")

    scad = emit_openscad(result.ir)
    if len(scad) < 20:
        notes.append(f"{path.name}: empty scad")

    for needle in expected.get("scad_contains", []):
        if needle not in scad:
            notes.append(f"{path.name}: scad missing {needle!r}")

    return len(notes) == 0, notes


def main() -> int:
    paths = sorted(FIXTURES.glob("*.json"))
    if not paths:
        print("no fixtures")
        return 1

    failures: list[str] = []
    passed = 0
    for path in paths:
        if path.name.endswith(".expected.json"):
            continue
        ok, notes = eval_fixture(path)
        if ok:
            passed += 1
        else:
            failures.extend(notes)

    total = len([p for p in paths if not p.name.endswith(".expected.json")])
    print(f"FACTORY eval: {passed}/{total} passed")
    for note in failures:
        print(f"  FAIL: {note}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
