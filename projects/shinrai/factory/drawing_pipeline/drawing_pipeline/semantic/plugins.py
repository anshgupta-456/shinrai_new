"""Named vision plugins. Swap the model by changing the row, not interpret.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`PLUGINS[name]` is the look. A typo is KeyError. The HTTP transport is
lazy — this module does not import it — so the 0c path stays free of
network clients. Adding a model is one row: name, ask path, default model id.
"""
from __future__ import annotations

import importlib
import os

PLUGINS = {}


def names():
    return tuple(PLUGINS)


def register(name, spec):
    PLUGINS[name] = spec
    return name


def _boot():
    register(
        "qwen",
        {
            "ask": "drawing_pipeline.semantic.openai_compat:ask",
            "model": "qwen35-9b-vision",
            "url_env": "FACTORY_INTERPRET_URL",
            "model_env": "FACTORY_INTERPRET_MODEL",
            "timeout": float(os.environ.get("FACTORY_INTERPRET_TIMEOUT") or os.environ.get("FACTORY_VISION_TIMEOUT") or 180),
            "fallback": "cpu",
        },
    )
    register("cpu", {"ask": "drawing_pipeline.semantic.cpu:ask", "model": "cpu"})


_boot()


def _load(path):
    module_name, attr = path.split(":")
    return getattr(importlib.import_module(module_name), attr)


def ask(page=None, package_page=None, skills=(), plugin=None, **kwargs):
    name = plugin or os.environ.get("FACTORY_INTERPRET_PLUGIN") or "qwen"
    known = {item: item for item in names()}
    spec = PLUGINS[known[name]]
    fn = _ASK[callable(spec.get("ask"))](spec)
    return fn(page=page, package_page=package_page, skills=skills, spec=spec, plugin=name, **kwargs)


def _call_fn(spec):
    return spec["ask"]


def _call_path(spec):
    return _load(spec["ask"])


_ASK = {True: _call_fn, False: _call_path}
