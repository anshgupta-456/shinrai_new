"""§6.1.1 restore — additional variants, never a replacement of the original."""
from __future__ import annotations


def propose(*, restored=None, weights=None, **_discarded):
    del weights
    return _HAVE[restored is not None](restored)


def _flag(image):
    return ({"producer": "restore", "restored_only": True, "ok": True, "image": image},)


def _empty(_image=None):
    return ()


_HAVE = {True: _flag, False: _empty}
