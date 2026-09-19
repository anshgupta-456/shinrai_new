"""§9.0.1 handwriting labels. Values still come from consensus OCR and fits."""
from __future__ import annotations


def _no_ink(_label, _binary=None):
    return False


def _struck(label, binary):
    import numpy as np

    x0, y0, x1, y1 = (int(v) for v in label["bbox"])
    crop = np.asarray(binary)[y0:y1, x0:x1]
    mid = crop[crop.shape[0] // 2]
    ink = mid < 128
    return int(ink.sum()) >= max(int(0.6 * mid.size), 1)


_STRUCK = {True: _struck, False: _no_ink}


def _one(label, binary):
    return {
        "kind": label.get("kind", "handwritten"),
        "bbox": label["bbox"],
        "producer": "handwriting",
        "ok": True,
        "struck": _STRUCK[binary is not None](label, binary),
    }


def propose(*, labels=(), binary=None, weights=None, **_discarded):
    del weights
    return tuple(_one(label, binary) for label in labels)
