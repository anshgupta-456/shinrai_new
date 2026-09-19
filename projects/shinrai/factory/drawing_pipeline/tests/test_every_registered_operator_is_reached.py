"""Spec 10c — every registered operator is reached; every classical producer wins once."""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import numpy as np

from drawing_pipeline import cad, evidence, geometry, ir, ocr, pipeline, semantic
from drawing_pipeline.cad import call as cad_call
from drawing_pipeline.geometry import call
from drawing_pipeline.geometry.engine import CLASSICAL

TABLES = (
    geometry.FUNCTIONS,
    ocr.FUNCTIONS,
    evidence.FUNCTIONS,
    semantic.FUNCTIONS,
    ir.FUNCTIONS,
    cad.FUNCTIONS,
    pipeline.FUNCTIONS,
)

ROOT = Path(__file__).resolve().parents[1] / "drawing_pipeline"


def _call_strings(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args:
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                names.add(arg0.value)
    return names


def _code_names(fn) -> set[str]:
    seen = set()
    stack = [fn.__code__]
    while stack:
        code = stack.pop()
        seen.update(code.co_names)
        stack.extend(const for const in code.co_consts if inspect.iscode(const))
    return seen


def _fn_keys():
    return {(fn.__module__, fn.__name__): name for table in TABLES for name, fn in table.items()}


def _nested_reached(path: Path, keys: dict) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    reached = set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        aliases = {}
        for node in ast.walk(fn):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    mapped = keys.get((node.module, alias.name))
                    aliases[alias.asname or alias.name] = mapped
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = aliases.get(node.func.id)
                if name:
                    reached.add(name)
    return reached


def _identity_reached() -> set[str]:
    by_id = {id(fn): name for table in TABLES for name, fn in table.items()}
    reached = set()
    for path in ROOT.rglob("*.py"):
        spec = importlib_util_from(path)
        if spec is None:
            continue
        used = set()
        for member in vars(spec).values():
            if callable(member) and getattr(member, "__code__", None) is not None:
                used |= _code_names(member)
                names = _code_names(member)
                if "STAGE_FNS" in names and "STAGES" in names:
                    funnel = by_id.get(id(member))
                    if funnel:
                        reached.add(funnel)
        for alias, value in vars(spec).items():
            name = by_id.get(id(value))
            if name is not None and alias in used:
                reached.add(name)
            if alias == "FUNCTIONS" or not isinstance(value, dict) or alias not in used:
                continue
            for item in value.values():
                dispatched = by_id.get(id(item))
                if dispatched:
                    reached.add(dispatched)
    return reached


def importlib_util_from(path: Path):
    import importlib.util
    import sys

    rel = path.relative_to(ROOT.parent)
    mod_name = ".".join(rel.with_suffix("").parts)
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def test_every_registered_operator_is_reached():
    keys = _fn_keys()
    called = set()
    for path in ROOT.rglob("*.py"):
        called |= _call_strings(path)
        called |= _nested_reached(path, keys)
    called |= _identity_reached()
    missing = tuple(
        name
        for table in TABLES
        for name in table
        if name not in called
    )
    assert missing == (), missing


def test_every_classical_producer_wins_once():
    theta = np.linspace(0.0, 2.0 * np.pi, 48, endpoint=False)
    circle = np.column_stack((10.0 + 6.0 * np.cos(theta), 10.0 + 6.0 * np.sin(theta)))
    line = np.array([[0.0, 0.0], [40.0, 0.0], [80.0, 0.05]], dtype=float)
    won = set()
    for producer in CLASSICAL:
        circled = call("engine.measure", ({"kind": "circle", "points": circle, "producer": producer},))
        lined = call("engine.measure", ({"kind": "line", "points": line, "producer": producer},))
        sources = tuple(src for entity in (circled + lined) for src in (entity.get("sources") or ()))
        won |= {producer} & set(sources)
    assert won == CLASSICAL


def test_cad_dof_is_reached_from_build():
    ir_body = {
        "features": ({"id": "h1", "center": (0.0, 0.0), "feature_type": "hole"},),
        "dimensions": (),
        "constraints": (),
    }
    out = cad_call("cad.build", ir_body, package={})
    assert "dof" in out
    assert "dof_remaining" in out["dof"]
