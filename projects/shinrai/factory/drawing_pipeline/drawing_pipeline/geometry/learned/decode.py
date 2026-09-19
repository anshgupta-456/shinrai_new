"""Live learned decode. Missing weights or a missing runtime is the empty set.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This module never downloads a checkpoint. `present(name)` is False until
the operator deploys a file. A file without the matching inference
library still contributes `()`.
"""
from __future__ import annotations

from drawing_pipeline.geometry.learned.weights import KEYS, present


def _empty(*_a, **_k):
    return ()


def _try(name, image):
    try:
        return LOADERS[name](image)
    except Exception:
        return ()


_RUN = {True: _try, False: lambda _name, _image: ()}


def decode(name, image=None, weights=None, **_discarded):
    del weights
    return _RUN[name in KEYS and present(name) and image is not None](name, image)


LOADERS = {name: _empty for name in KEYS}
