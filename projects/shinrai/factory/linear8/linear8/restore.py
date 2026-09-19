"""Linear-8 Stage 1b — Real-ESRGAN / SwinIR page restoration.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Spec of record: DRAWING-PIPELINE-SPEC-2026-09-16.md §4.1 1b and §6.1.1.

ADDITIONAL, never a replacement. The original page still feeds its own producers.
A candidate found only after restoration is flagged `restored_only` later, in
geometry — this module only yields pixels.

A model that is not deployed contributes an empty array (the empty set). There is
no fallback to gray: that would make undeployed restoration look like an identity
restore. Deployed means a runner is registered AND its weights file exists.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

_ENV = {
    "esrgan": "FACTORY_ESRGAN_WEIGHTS",
    "swinir": "FACTORY_SWINIR_WEIGHTS",
}

#: Injected by a deployment that actually serves the model. Empty here: this
#: machine has no weights, so every call is the empty set until a runner lands.
RUNNERS: dict[str, object] = {}


def restored_esrgan(rgb: np.ndarray) -> np.ndarray:
    return _restore("esrgan", rgb)


def restored_swinir(rgb: np.ndarray) -> np.ndarray:
    return _restore("swinir", rgb)


def _restore(name: str, rgb: np.ndarray) -> np.ndarray:
    return _DISPATCH[_can_run(name)](name, rgb)


def _can_run(name: str) -> bool:
    return _WEIGHT_CHECK[name in RUNNERS](name)


def _weights_exist(name: str) -> bool:
    return Path(os.environ.get(_ENV[name], "")).is_file()


def _no(name: str) -> bool:
    return False


_WEIGHT_CHECK = {True: _weights_exist, False: _no}


def _run(name: str, rgb: np.ndarray) -> np.ndarray:
    return np.asarray(RUNNERS[name](rgb), dtype=np.uint8)


def _empty(name: str, rgb: np.ndarray) -> np.ndarray:
    return np.zeros((0, 0), dtype=np.uint8)


_DISPATCH = {True: _run, False: _empty}
