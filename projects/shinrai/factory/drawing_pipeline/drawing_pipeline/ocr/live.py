"""§4.2 2c — the ladder's transport: the rungs, actually posted to the engines.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`run_ladder` takes `read_page` and `read_sheet` as callables and, until now, the
only things that supplied them were test lambdas — so the 24-treatment grid had
never sent a single crop to PaddleOCR or Unlimited-OCR. This is that supplier.

THE BATCHING IS THE POINT, AND IT NEEDS NO CONDITION. Naively a page costs
`24 x 2 x N_regions` calls — 9,600 on a dense sheet. Instead every region crop
for one (treatment, engine) is composited into ONE contact sheet and sent as a
single request, and boxes come back by tile. That is **8 page-level + 16
region-level = 24 passes x 2 engines = 48 calls per page, independent of region
count**, exactly as §4.2 specifies.

A TILE IS FOUND BY ITS OWN GEOMETRY, NOT BY A MATCH. `compose_contact_sheet`
lays tiles out with a 16 px separator and hands back each tile's rectangle, so a
returned box belongs to the tile whose x-span contains its centre — a lookup
against a layout this module created, not an IoU against something an engine
proposed. Reads inside a tile are joined in x order, which is how `_page_text`
already assembles a region's text on the page rungs.

ABSENCE IS AN EMPTY COLLECTION, AT EVERY LEVEL. An undeployed rung (ESRGAN and
SwinIR have no weights here) is a zero-sized image: it is not posted, and it
yields nothing — so it reaches `settle` as `not_run` rather than as a
disagreement. A kill-switch URL is absence in the same way. Neither is a branch:
both are a map lookup on "is there anything to send".

EVERY CALL IS RECORDED. `calls` carries one row per (treatment, engine) with its
outcome, duration and yield, so a rung that errored is a row and never a quieter
character count (§7A.4, and the L-018 lesson that a blind pass outscores a real
read). Nothing here raises: an engine that fails one rung costs that rung.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from types import SimpleNamespace

from drawing_pipeline.ocr.coords import to_page

#: Engine name -> (endpoint builder, form fields, response parser). Adding an
#: engine is a row here; there is no dispatch to edit.
_WIRE: dict[str, dict] = {}


def _wire() -> dict[str, dict]:
    """Bound late so importing this package never drags in linear8 (0c rule)."""
    from linear8.dual_ocr import (
        PADDLE_FIELDS,
        UOCR_FIELDS,
        _paddle_endpoint,
        _uocr_endpoint,
        parse_paddle,
        parse_uocr,
    )

    return {
        "paddle": {
            "endpoint": _paddle_endpoint,
            "fields": PADDLE_FIELDS,
            "parse": parse_paddle,
        },
        # THE SAME SERVER, THE OTHER ENGINE. PaddleOCR-japan does not read
        # Latin, it TRANSLITERATES it -- at high confidence, so nothing
        # downstream can tell a reading from a garbling. `language="auto"`
        # already exists on the server but decides PER REQUEST from cjk_ratio,
        # so a sheet mixing Japanese prose with Latin fields stays on the JA
        # engine and those fields are destroyed. Measured on page 1, whole page:
        #
        #     auto  59 items  'TEL048-2229830'  '1332-0011'   <- identical to
        #     japan 59 items  'TEL048-2229830'  '1332-0011'      japan; the
        #     en    29 items  '048 - 222 - 9830'  'T3320011'     re-read never fired
        #
        # Neither language is sufficient: `en` recovers the numbers and loses
        # the Japanese. So both are asked, always. PaddleOCR answers in ~1 s
        # against Unlimited-OCR's ~12.5 s, so a third reader is nearly free.
        "paddle_en": {
            "endpoint": _paddle_endpoint,
            "fields": {**PADDLE_FIELDS, "language": "en"},
            "parse": parse_paddle,
        },
        "uocr": {
            "endpoint": _uocr_endpoint,
            "fields": UOCR_FIELDS,
            "parse": parse_uocr,
        },
    }


@dataclass
class LiveReaders:
    """`read_page` / `read_sheet` bound to real engines for ONE page."""

    page: object
    urls: dict[str, str]
    post: object = None
    calls: list[dict] = field(default_factory=list)

    def read_page(self, treatment: str, engine: str, image) -> tuple[dict, ...]:
        """One whole-page rung. Boxes arrive in that image's pixels, which for a
        page rung IS page space — stated through `to_page` rather than assumed."""
        reads = self._post(treatment, engine, image)
        return tuple(
            {
                "text": item.text,
                "engine": engine,
                "bbox": to_page(
                    item.bbox_px, space="page", origin=(0.0, 0.0), upscale=1.0
                ),
            }
            for item in reads
        )

    def read_sheet(self, treatment: str, engine: str, sheet: dict) -> dict[int, str]:
        """One contact sheet -> {tile index: text}. One call, every region."""
        reads = self._post(treatment, engine, sheet.get("image"))
        return _by_tile(reads, sheet.get("tiles", ()))

    def _post(self, treatment: str, engine: str, image):
        started = time.perf_counter()
        png = _png(image)
        reads, error = _SEND[bool(png) and bool(self.urls.get(engine, ""))](
            self, engine, png
        )
        self.calls.append(
            {
                "treatment": treatment,
                "engine": engine,
                "posted": bool(png) and bool(self.urls.get(engine, "")),
                "items": len(reads),
                "error": error,
                "seconds": time.perf_counter() - started,
            }
        )
        return reads


def readers(
    page, *, paddle_url: str = "", uocr_url: str = "", post=None
) -> LiveReaders:
    """The pair `run_ladder` wants, pointed at real engines.

    A missing URL is absence, not an error: that engine contributes nothing and
    every rung still runs for the other one.
    """
    from linear8.dual_ocr import KILL

    urls = {
        name: _live(url, KILL)
        for name, url in (
            ("paddle", paddle_url),
            ("paddle_en", paddle_url),  # same server, the Latin engine
            ("uocr", uocr_url),
        )
    }
    return LiveReaders(page=page, urls=urls, post=post)


def original(
    page, *, image, paddle_url: str = "", uocr_url: str = "", post=None
) -> dict:
    """Read one unmodified whole page once with every configured reader.

    This is the intake needed to classify non-drawing pages before the costly
    treatment ladder and to seed regions with real engine boxes.
    """
    live = readers(page, paddle_url=paddle_url, uocr_url=uocr_url, post=post)
    names = ("paddle", "paddle_en", "uocr")
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        futures = {
            name: pool.submit(live.read_page, "t1_original", name, image)
            for name in names
        }
        rows = {name: futures[name].result() for name in names}
    return {**rows, "calls": tuple(live.calls)}


def _live(url: str, kill) -> str:
    """A kill-switch URL is the empty string, so nothing is ever posted to it."""
    return _KILLED[url.rstrip("/") in kill](url)


def _killed(url: str) -> str:
    return ""


def _kept(url: str) -> str:
    return url


_KILLED = {True: _killed, False: _kept}


def _send(readers_obj: LiveReaders, engine: str, png: bytes):
    from linear8.dual_ocr import _http_post

    wire = _wire()[engine]
    poster = readers_obj.post or _http_post
    try:
        body = poster(wire["endpoint"](readers_obj.urls[engine]), wire["fields"], png)
        return wire["parse"](_parser_page(readers_obj.page), body), None
    except Exception as exc:  # recorded in `calls`, never raised at the ladder
        return (), f"{type(exc).__name__}: {exc}"


def _skip(readers_obj: LiveReaders, engine: str, png: bytes):
    """Nothing to send, or nowhere to send it. Not a failure."""
    return (), None


_SEND = {True: _send, False: _skip}


def _parser_page(page):
    """Bridge pipeline page dictionaries to linear8's parser contract.

    Stage 1 deliberately turns ``PageRaster`` into a dict so later stages can
    add OCR and geometry fields. The shared Paddle/UOCR parsers only require
    ``page_number`` but access it as an attribute.
    """
    return _PARSER_PAGE[isinstance(page, dict)](page)


def _from_dict(page):
    return SimpleNamespace(page_number=int(page.get("page_number") or 1))


def _as_given(page):
    return page


_PARSER_PAGE = {True: _from_dict, False: _as_given}


def _png(image) -> bytes:
    """PNG bytes for an image, or b"" when the rung produced nothing.

    Encoded in memory. `cv2.imwrite` takes a path and fails on the Japanese
    customer names 61% of this corpus carries, which is the same defect
    `linear8.preprocess` was carrying until 2026-09-17.
    """
    return _ENCODE[getattr(image, "size", 0) > 0](image)


def _encode(image) -> bytes:
    import cv2

    return cv2.imencode(".png", _bgr(image))[1].tobytes()


def _nothing(image) -> bytes:
    return b""


_ENCODE = {True: _encode, False: _nothing}


def _bgr(image):
    """`original` is RGB and every other rung is single channel; imencode wants
    BGR, so the three-channel case is swapped rather than shipped inverted."""
    return _CHANNELS[getattr(image, "ndim", 2) == 3](image)


def _swap(image):
    import cv2

    return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)


def _same(image):
    return image


_CHANNELS = {True: _swap, False: _same}


def _by_tile(reads, tiles) -> dict[int, str]:
    """Each read joins the tile whose x-span holds its centre, in x order."""
    ordered = sorted(reads, key=lambda item: item.bbox_px[0])
    found: dict[int, list[str]] = {}
    for item in ordered:
        for index in _tile_of(item.bbox_px, tiles):
            found.setdefault(index, []).append(item.text)
    return {index: "".join(parts) for index, parts in found.items()}


def _tile_of(box, tiles) -> tuple[int, ...]:
    """The tile a box sits in — at most one, and none when it straddles the
    separator, which is what the separator is for."""
    mid_x = (box[0] + box[2]) / 2.0
    mid_y = (box[1] + box[3]) / 2.0
    return tuple(
        tile["index"]
        for tile in tiles
        if tile["x"] <= mid_x < tile["x"] + tile["w"]
        and tile["y"] <= mid_y < tile["y"] + tile["h"]
    )
