"""§7A.3 applied to Stage 2 — the expensive read, paid once.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A real page costs ~650 s in READ, and the census in `ladder_corpus` puts a
full corpus pass at several days. `runtime/cache.py` was written for exactly
this — `ResultCache`, `cache_key`, and `envelope.run_job` around them — and
**nothing on the job path ever called it**. This module is that caller. It
does not implement a cache; it uses the one that already exists.

WHAT IDENTIFIES A READ. The pixels, plus everything that could change the
answer: which rungs ran, which engines answered, and where those engines
live. Change any of them and this must miss, because a hit would otherwise
serve an answer the current pipeline cannot produce.

WHAT IS STORED. Only the DERIVED read — the settled rows and the per-engine
originals. The page's arrays are input, not evidence, and JSON is deliberate:
§7A.3 asks for content-addressed evidence, which is no use as a pickle.

FAIL-SOFT IN BOTH DIRECTIONS. No configured directory is today's behaviour,
unchanged. An unreadable or corrupt entry is a miss, never an error — a cache
may cost time, never correctness.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib

from drawing_pipeline.runtime.cache import ResultCache, cache_key

#: The fields a read produces. Everything else on the page dict is input.
CACHED_FIELDS = ("ocr", "paddle", "paddle_en", "uocr", "ocr_calls", "page_role")

ENV_DIR = "FACTORY_READ_CACHE_DIR"


def _digest(parts):
    return hashlib.sha256(json.dumps([str(p) for p in parts]).encode("utf-8")).hexdigest()[:16]


#: The modules that turn raw detections into the rows this cache stores.
#:
#: The key covered the pixels, treatments, engines, URLs and dpi —
#: everything about how a page is READ, and nothing about how those
#: detections become ROWS. MEASURED 2026-09-22: `regions.form` began
#: keeping each engine's own text and `_ocr_row` began falling back to it,
#: taking a page from 1 non-empty row to 4 including the `尺度1:1.5` token
#: that resolves the drawing's scale — and every cached entry still
#: replayed the OLD rows. A corpus re-run would have shown none of it and
#: reported the old numbers as new.
#:
#: This module's own contract, one paragraph up: "Change any of them and
#: this must miss, because a hit would otherwise serve an answer the
#: current pipeline cannot produce."
#: `region_refiner.py` joined them 2026-09-23. It decides WHICH regions ride
#: the treatment grid, so it changes the readings a page comes back with --
#: and a cached entry made before that decision would replay a read the
#: current ladder would never produce. Exactly the failure the paragraph
#: above records, one module along.
DERIVED_FROM = ("regions.py", "consensus.py", "region_refiner.py")


def _source_digest():
    """The derivation's own source, so the key moves when it does.

    Coarse on purpose: a comment edit busts the cache and costs a re-read,
    which is the safe direction. The unsafe direction is serving rows the
    current code would never produce."""
    here = pathlib.Path(__file__).resolve().parent
    return _digest(tuple(
        hashlib.sha256((here / name).read_bytes()).hexdigest()
        for name in DERIVED_FROM
    ))


def _identity():
    """What the answer depends on, beside the pixels."""
    from drawing_pipeline.ocr.region_refiner import ENGINES, TREATMENTS, UOCR_TREATMENTS

    return {
        "treatments": _digest(TREATMENTS + ("|",) + UOCR_TREATMENTS),
        "engines": _digest(ENGINES),
        "derivation": _source_digest(),
    }


def _pixels_hash(page):
    gray = page.get("gray")
    return _BYTES[hasattr(gray, "tobytes")](gray, page)


def _from_array(gray, _page):
    return hashlib.sha256(memoryview(gray.tobytes())).hexdigest()


def _from_path(_gray, page):
    return _digest((page.get("image_path") or page.get("page_id") or "",))


_BYTES = {True: _from_array, False: _from_path}


def key_for(page, job):
    ident = _identity()
    return cache_key(
        _pixels_hash(page),
        ident["treatments"],
        # The engines AND the code that turns their detections into rows.
        # `cache_key` takes five slots, and how a row is derived belongs
        # with what produced it rather than in a slot of its own.
        _digest((ident["engines"], ident["derivation"])),
        _digest((job.get("paddle_url") or "", job.get("uocr_url") or "")),
        _digest((page.get("dpi") or 200.0, page.get("rotation") or 0)),
    )


def _dir(job):
    return job.get("read_cache_dir") or os.environ.get(ENV_DIR) or ""


def _store(root):
    try:
        return ResultCache(root)
    except Exception:  # an unusable directory is no cache, never a failure
        return None


def _get(store, key):
    try:
        return store.get(key)
    except Exception:  # a corrupt entry is a miss
        return None


def _put(store, key, body):
    try:
        store.put(key, body)
    except Exception:  # a cache that cannot write must not fail the read
        return None


def _keep(body):
    return {name: body[name] for name in CACHED_FIELDS if name in body}


def _jsonable(body):
    try:
        json.dumps(body)
        return True
    except (TypeError, ValueError):
        return False


def _uncached(page, job, produce):
    return produce()


def _through(page, job, produce):
    store = _store(_dir(job))
    return _STORE[store is not None](store, page, job, produce)


def _no_store(_store, page, job, produce):
    return produce()


def _with_store(store, page, job, produce):
    key = key_for(page, job)
    hit = _get(store, key)
    return _HIT[isinstance(hit, dict)](store, key, hit, page, produce)


def _retuple(value):
    """JSON has one sequence type and this pipeline has two.

    A fresh read hands downstream stages TUPLES; a naive replay hands them
    lists, so the same page would produce a subtly different job dict
    depending on whether it had been read before. §7A.1 asks for a rerun that
    is byte-identical, and "identical unless cached" is not that."""
    return _RETUPLE.get(type(value), lambda v: v)(value)


_RETUPLE = {
    list: lambda v: tuple(_retuple(item) for item in v),
    tuple: lambda v: tuple(_retuple(item) for item in v),
    dict: lambda v: {key: _retuple(item) for key, item in v.items()},
}


def _replay(_store, _key, hit, page, _produce):
    return {**page, **_retuple(hit)}


def _compute(store, key, _hit, _page, produce):
    body = produce()
    kept = _keep(body)
    _PUT[_jsonable(kept)](store, key, kept)
    return body


def _skip_put(_store, _key, _kept):
    return None


_STORE = {True: _with_store, False: _no_store}
_HIT = {True: _replay, False: _compute}
_PUT = {True: _put, False: _skip_put}


def cached(page, job, produce):
    """Return this page's read, from disk when it is already known.

    `produce` is a zero-argument thunk doing the real work, so a hit never
    constructs the readers, never opens a socket, and never runs a rung."""
    return _CACHED[bool(_dir(job))](page, job, produce)


_CACHED = {True: _through, False: _uncached}
