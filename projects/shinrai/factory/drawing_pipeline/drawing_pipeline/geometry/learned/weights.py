"""Learned-producer weight files. Missing is False, never a download.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`present()` is a table. A typo is KeyError. Live SAM/M-LSD files are
operator-deployed; this module does not fetch them.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = "DRAWING_PIPELINE_WEIGHTS"

KEYS = {
    "sam": "DRAWING_PIPELINE_SAM_WEIGHTS",
    "mlsd": "DRAWING_PIPELINE_MLSD_WEIGHTS",
    "symbols": "DRAWING_PIPELINE_SYMBOLS_WEIGHTS",
    "layout": "DRAWING_PIPELINE_LAYOUT_WEIGHTS",
    "restore": "FACTORY_ESRGAN_WEIGHTS",
    "handwriting": "DRAWING_PIPELINE_HANDWRITING_WEIGHTS",
}

FILES = {
    "sam": "sam.pt",
    "mlsd": "mlsd.pt",
    "symbols": "symbols.pt",
    "layout": "layout.pt",
    "restore": "esrgan.pth",
    "handwriting": "handwriting.pt",
}


def _join(root, name):
    return str(Path(root) / FILES[name])


def _empty(_root, _name):
    return ""


_ROOT = {True: _join, False: _empty}


def _path(name):
    explicit = os.environ.get(KEYS[name], "")
    return explicit or _ROOT[bool(os.environ.get(ROOT))](os.environ.get(ROOT, ""), name)


def _one(name):
    path = _path(name)
    return bool(path) and Path(path).is_file()


def _all(_name=None):
    return {name: _one(name) for name in KEYS}


def present(name=None):
    return {True: _all, False: _one}[name is None](name)
