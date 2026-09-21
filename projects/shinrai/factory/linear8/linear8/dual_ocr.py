"""Linear-8 Stage 2 — dual read of one RasterResult.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Input: Stage 1 RasterResult (the drawing + its page PNGs).
Output: two labelled Read sets in that PNG's pixels. Nothing merged.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from dataclasses import replace
from itertools import chain
from pathlib import Path
from typing import Callable

from linear8.render import raster
from linear8.types import DualReadResult, PageRaster, RasterResult, Read

Post = Callable[[str, dict[str, str], bytes], dict]
PageError = tuple[int, str, str]
#: (page, engine, reason) for an item the engine returned that we could not store
ItemDrop = tuple[int, str, str]
#: what one engine's parser hands back: (kept reads, dropped items)
Parsed = tuple[tuple[Read, ...], tuple[ItemDrop, ...]]
#: reads, answered, per-page errors, status, dropped items
EngineOut = tuple[tuple[Read, ...], bool, tuple[PageError, ...], str, tuple[ItemDrop, ...]]
EngineRun = Callable[[tuple[PageRaster, ...]], EngineOut]
Parse = Callable[[PageRaster, dict], Parsed]

#: Why an engine's tuple is empty. An empty column is not self-explaining:
#: "switched off" and "it broke" both produce () and both drop out of
#: engines_answered, and on a 160-page run those are opposite facts.
ABSENT_BY_CONFIG = "absent_by_config"
ANSWERED = "answered"
ERRORED = "errored"
_STATUS = {True: ANSWERED, False: ERRORED}

#: Each angle here is another FULL detector pass over the page on a CPU-bound server,
#: so this string is a wall-clock multiplier, not a preference. `FACTORY_DIRECT_OCR_-
#: ORIENTATIONS` was already carried by the deploy (0,90,270 -- upright plus the two
#: ways a drawing writes vertical text) and read by nobody: this constant overrode it
#: with a fourth pass for upside-down text, which JIS sheets do not use. Measured
#: 2026-09-20: 359 calls for ONE page of a customer PDF, ~3.75 s each.
ORIENTATIONS_DEFAULT = "0,90,180,270"
PADDLE_FIELDS = {
    "language": "auto",
    "orientations": (os.environ.get("FACTORY_DIRECT_OCR_ORIENTATIONS") or "").strip()
    or ORIENTATIONS_DEFAULT,
}
#: The SAME server, its Latin engine. `PADDLE_FIELDS` is imported by
#: `drawing_pipeline.ocr.live`, so it is left exactly as it is and this is a
#: separate mapping rather than a mutation of it.
PADDLE_EN_FIELDS = {**PADDLE_FIELDS, "language": "en"}

#: How many readers `dual_read` posts per page. Named so a concurrency test can
#: size its barrier to the real number instead of a literal 2 -- a barrier left
#: at 2 while a third reader existed made that reader time out and report as an
#: ENGINE fault, which is a stale test wearing the costume of a real failure.
ENGINE_COUNT = 3
UOCR_FIELDS: dict[str, str] = {}
KILL = frozenset({"", "http://127.0.0.1:1"})

#: Seconds before a post is abandoned. MEASURED over 62 successful
#: Unlimited-OCR page reads on the real corpus: median 41.5 s, p95 68.1 s,
#: **max 91.8 s**. The previous 180 s was more than twice the slowest read
#: that has ever succeeded, so every dead request paid double for nothing --
#: in one 4 h sweep, 74 timeouts x 180 s was 91 % of the entire wall clock
#: and produced zero text. 120 s is ~1.3x the slowest observed success.
#: (An earlier draft of this number was 90 s, chosen from six samples whose
#: max was 41 s; the 62-sample distribution showed that would have cut off a
#: page that was about to answer.)
HTTP_TIMEOUT_S = 120


def dual_read(
    stage1: RasterResult,
    *,
    paddle_url: str = "",
    uocr_url: str = "",
    post: Post | None = None,
    out_dir: Path | None = None,
) -> DualReadResult:
    return DualReadStage(
        paddle_url=paddle_url, uocr_url=uocr_url, post=post, out_dir=out_dir
    ).run(stage1)


class DualReadStage:
    def __init__(
        self,
        *,
        paddle_url: str = "",
        uocr_url: str = "",
        post: Post | None = None,
        out_dir: Path | None = None,
    ) -> None:
        self.paddle_url = paddle_url
        self.uocr_url = uocr_url
        self.post = post or _http_post
        self.out_dir = out_dir

    def run(self, stage1: RasterResult) -> DualReadResult:
        started = time.perf_counter()
        poster = self.post
        with ThreadPoolExecutor(max_workers=3) as pool:
            paddle_f = pool.submit(
                _engine(self.paddle_url, "paddle", _parse_paddle, PADDLE_FIELDS, poster),
                stage1.pages,
            )
            paddle_en_f = pool.submit(
                _engine(
                    self.paddle_url, "paddle_en", _parse_paddle, PADDLE_EN_FIELDS, poster
                ),
                stage1.pages,
            )
            uocr_f = pool.submit(
                _engine(self.uocr_url, "uocr", _parse_uocr, UOCR_FIELDS, poster),
                stage1.pages,
            )
            paddle_reads, paddle_ok, paddle_err, paddle_status, paddle_drop = (
                paddle_f.result()
            )
            (
                paddle_en_reads,
                paddle_en_ok,
                paddle_en_err,
                paddle_en_status,
                paddle_en_drop,
            ) = paddle_en_f.result()
            uocr_reads, uocr_ok, uocr_err, uocr_status, uocr_drop = uocr_f.result()
        result = DualReadResult(
            source=stage1.source,
            sha256=stage1.sha256,
            pages=stage1.pages,
            paddle=paddle_reads,
            paddle_en=paddle_en_reads,
            uocr=uocr_reads,
            engines_answered=(
                ("paddle",) * paddle_ok
                + ("paddle_en",) * paddle_en_ok
                + ("uocr",) * uocr_ok
            ),
            engine_status=(
                ("paddle", paddle_status),
                ("paddle_en", paddle_en_status),
                ("uocr", uocr_status),
            ),
            page_errors=paddle_err + paddle_en_err + uocr_err,
            items_dropped=paddle_drop + paddle_en_drop + uocr_drop,
            seconds=time.perf_counter() - started,
        )
        _write_reads(result, self.out_dir)
        return result


def _engine(
    url: str,
    name: str,
    parse: Parse,
    fields: dict[str, str],
    post: Post,
) -> EngineRun:
    return _ABSENT.get(
        url.rstrip("/"),
        lambda pages: _present(url, name, parse, fields, post, pages),
    )


def _absent(pages: tuple[PageRaster, ...]) -> EngineOut:
    return (), False, (), ABSENT_BY_CONFIG, ()


_ABSENT = {key: _absent for key in KILL}


def _present(
    url: str,
    name: str,
    parse: Parse,
    fields: dict[str, str],
    post: Post,
    pages: tuple[PageRaster, ...],
) -> EngineOut:
    pairs = tuple(_page_reads(url, name, parse, fields, post, page) for page in pages)
    reads = tuple(chain.from_iterable(pair[0] for pair in pairs))
    errors = tuple(chain.from_iterable(pair[2] for pair in pairs))
    drops = tuple(chain.from_iterable(pair[3] for pair in pairs))
    ok = {0: True}.get(len(pages), bool(sum(pair[1] for pair in pairs)))
    return reads, ok, errors, _STATUS[ok], drops


def _page_reads(
    url: str,
    name: str,
    parse: Parse,
    fields: dict[str, str],
    post: Post,
    page: PageRaster,
) -> tuple[tuple[Read, ...], bool, tuple[PageError, ...], tuple[ItemDrop, ...]]:
    try:
        png = page.image_path.read_bytes()
        body = _post_twice(post, _ENDPOINT[name](url), fields, png)
        reads, drops = parse(page, body)
        # THE PARSER DOES NOT KNOW WHICH ENGINE ASKED. `_paddle_item` stamps
        # every Read `engine="paddle"` and every drop `"paddle"`, which was the
        # whole truth while one Paddle engine existed. With the Latin engine
        # added, BOTH recognisers' output came back labelled `paddle` --
        # measured, `items_dropped` held two identical `(1, 'paddle', ...)` rows
        # for what were two different readers. The reads are the stage's whole
        # product and they were unattributable.
        #
        # Relabelled HERE, where the name is known, rather than by threading it
        # through `parse_paddle` -- that function is imported by
        # `drawing_pipeline.ocr.live` and its signature is not ours to churn.
        return _named(reads, name), True, (), _named_drops(drops, name)
    except Exception as exc:
        return (), False, ((page.page_number, name, _why(exc)),), ()


def _named(reads: tuple[Read, ...], name: str) -> tuple[Read, ...]:
    """Every Read stamped with the engine that actually produced it."""
    return tuple(replace(item, engine=name) for item in reads)


def _named_drops(drops: tuple[ItemDrop, ...], name: str) -> tuple[ItemDrop, ...]:
    """(page, engine, reason) -- the engine column, corrected the same way."""
    return tuple((page, name, reason) for page, _engine_name, reason in drops)


def _post_twice(post: Post, endpoint: str, fields: dict[str, str], png: bytes) -> dict:
    """One retry, because the failures are transient and the pages are not.

    MEASURED 2026-09-18: a Dual-69 sweep lost 25 of 69 files to Unlimited-OCR
    errors. Re-posting exactly those files afterwards recovered **22 of them**,
    and individual files were seen to fail, answer, and fail again minutes
    apart on byte-identical input. So a first failure says almost nothing
    about the page.

    Only the POST is retried. A parse failure is deterministic and retrying it
    would just cost another round trip for the same answer.

    Both failures are reported when the second one also fails: a retried error
    must not look like a single one, or the ledger understates what happened.
    """
    try:
        return post(endpoint, fields, png)
    except Exception as first:
        return _second_attempt(post, endpoint, fields, png, first)


def _second_attempt(
    post: Post, endpoint: str, fields: dict[str, str], png: bytes, first: Exception
) -> dict:
    try:
        return post(endpoint, fields, png)
    except Exception as second:
        # `_why` prepends the type at the call site, so the second failure
        # contributes its MESSAGE only — nesting `_why` here produced
        # "ConnectionError: ConnectionError: ...". The first attempt keeps its
        # type because it is the one that would otherwise be invisible.
        raise ConnectionError(
            f"{second} (after retry; first attempt: {_why(first)})"
        ) from second


def _paddle_endpoint(base: str) -> str:
    return f"{_origin(base, '/ocr')}/ocr"


def _uocr_endpoint(base: str) -> str:
    return f"{_origin(_origin(base, '/v1/parse'), '/v1')}/v1/parse?grounding=true"


def _origin(base: str, suffix: str) -> str:
    raw = base.rstrip("/")
    return _STRIP[raw.endswith(suffix)](raw, suffix).rstrip("/")


def _strip(raw: str, suffix: str) -> str:
    return raw[: -len(suffix)]


def _keep(raw: str, suffix: str) -> str:
    return raw


_STRIP = {True: _strip, False: _keep}


#: `paddle_en` is the SAME server as `paddle` -- one PaddleOCR deployment with
#: both recognisers baked in (`SHINRAI_OCR_LANGS=japan,en`), selected per request
#: by the `language` field. It needs a row here or `_engine` raises
#: KeyError('paddle_en') and every page is recorded as a failure of a reader
#: that was in fact configured perfectly.
_ENDPOINT = {
    "paddle": _paddle_endpoint,
    "paddle_en": _paddle_endpoint,
    "uocr": _uocr_endpoint,
}


def read_paddle(page: PageRaster, body: dict) -> Parsed:
    """(kept, dropped). An item the engine sent and Stage 2 cannot store is NAMED.

    Dropping it silently was the one way this stage could report a clean, blank
    run: a 200 OK whose schema drifted produces no HTTP error, so `page_errors`
    stays 0, `engine_status` stays `answered`, and the only trace is a yield of
    zero -- which is also what a genuinely blank corpus looks like (L-018).
    """
    return _split(tuple(_paddle_item(page, item) for item in body.get("results") or ()))


def read_uocr(page: PageRaster, body: dict) -> Parsed:
    return _split(tuple(_uocr_item(page, item) for item in body.get("items") or ()))


def parse_paddle(page: PageRaster, body: dict) -> tuple[Read, ...]:
    """The kept reads only -- the ORIGINAL contract, deliberately unchanged.

    `drawing_pipeline/ocr/paddle.py` binds this name, so widening it to the
    (kept, dropped) pair broke that tree the moment it wired a caller: the pair
    is len 2 and `out[0].text` is an AttributeError, with no test on either side
    exercising it. The pair lives under `read_paddle`; this name keeps its shape.
    A caller that uses THIS function still discards the drops and cannot tell a
    schema drift from a blank page -- prefer `read_paddle`.
    """
    return read_paddle(page, body)[0]


def parse_uocr(page: PageRaster, body: dict) -> tuple[Read, ...]:
    """The kept reads only. See `parse_paddle` -- prefer `read_uocr`."""
    return read_uocr(page, body)[0]


def _split(pairs: tuple[Parsed, ...]) -> Parsed:
    return (
        tuple(chain.from_iterable(pair[0] for pair in pairs)),
        tuple(chain.from_iterable(pair[1] for pair in pairs)),
    )


def _why(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


_parse_paddle = read_paddle
_parse_uocr = read_uocr


def _paddle_item(page: PageRaster, item: dict) -> Parsed:
    try:
        bbox = (
            float(item["bbox"][0]),
            float(item["bbox"][1]),
            float(item["bbox"][2]),
            float(item["bbox"][3]),
        )
        return (
            Read(
                engine="paddle",
                page=page.page_number,
                bbox_px=bbox,
                text=str(item["text"]),
                confidence=float(item["confidence"]),
            ),
        ), ()
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        return (), ((page.page_number, "paddle", _why(exc)),)


def _uocr_item(page: PageRaster, item: dict) -> Parsed:
    try:
        bbox = (
            float(item["bbox"][0]),
            float(item["bbox"][1]),
            float(item["bbox"][2]),
            float(item["bbox"][3]),
        )
        return _UOCR_SPACE[item["coord_space"]](page, item, bbox), ()
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        return (), ((page.page_number, "uocr", _why(exc)),)


def _uocr_page_px(
    page: PageRaster, item: dict, bbox: tuple[float, float, float, float]
) -> tuple[Read, ...]:
    return (
        Read(
            engine="uocr",
            page=page.page_number,
            bbox_px=bbox,
            text=str(item["text"]),
            confidence=None,
        ),
    )


_UOCR_SPACE = {"norm_999": _uocr_page_px}


def _http_post(url: str, fields: dict[str, str], png: bytes) -> dict:
    boundary = "----shinrai-stage2"
    chunks = tuple(_field_chunk(boundary, name, value) for name, value in fields.items())
    header = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="page.png"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode("ascii")
    body = b"".join(chunks) + header + png + f"\r\n--{boundary}--\r\n".encode("ascii")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # The code IS the diagnosis: 500 is the engine choking on THIS page,
        # 404 a wrong endpoint, 413 a page too large. Raising the bare URL made
        # every one of them record the same constant string.
        raise ConnectionError(f"HTTP {exc.code} {exc.reason} at {url}") from exc


def _field_chunk(boundary: str, name: str, value: str) -> bytes:
    return (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
        f"{value}\r\n"
    ).encode("utf-8")


def _write_reads(result: DualReadResult, out_dir: Path | None) -> None:
    try:
        fallback = result.pages[0].image_path.parent
    except IndexError:
        return
    dest = out_dir or fallback
    dest.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": str(result.source),
        "sha256": result.sha256,
        "engines_answered": list(result.engines_answered),
        "engine_status": {engine: state for engine, state in result.engine_status},
        "page_errors": [_error_json(item) for item in result.page_errors],
        "items_dropped": [_error_json(item) for item in result.items_dropped],
        "seconds": result.seconds,
        "paddle": [_read_json(item) for item in result.paddle],
        "paddle_en": [_read_json(item) for item in result.paddle_en],
        "uocr": [_read_json(item) for item in result.uocr],
    }
    (dest / "reads.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _read_json(item: Read) -> dict:
    return {
        "engine": item.engine,
        "page": item.page,
        "bbox_px": list(item.bbox_px),
        "text": item.text,
        "confidence": item.confidence,
    }


def _error_json(item: PageError) -> dict:
    page, engine, reason = item
    return {"page": page, "engine": engine, "reason": reason}


@dataclass(frozen=True)
class DualCorpusRow:
    tier: str
    path: Path
    pages: int
    #: (page x engine) posts actually MADE -- an absent engine posts nothing, so
    #: this is not pages*2. The old `pages_answered` was "pages with no error",
    #: which called a page answered when BOTH engines were switched off.
    posts: int
    posts_answered: int
    page_errors: int
    items_dropped: int
    paddle_n: int
    paddle_chars: int
    uocr_n: int
    uocr_chars: int
    answered: tuple[str, ...]
    status: tuple[tuple[str, str], ...]
    seconds: float


@dataclass(frozen=True)
class DualCorpusReport:
    stage1_root: Path
    out_root: Path
    rows: tuple[DualCorpusRow, ...]
    files: int
    pages: int
    posts: int
    posts_answered: int
    page_errors: int
    items_dropped: int
    paddle_n: int
    uocr_n: int
    paddle_chars: int
    uocr_chars: int
    both_answered: int
    one_answered: int
    none_answered: int
    seconds: float


def dual_read_corpus(
    stage1_root: Path,
    out_root: Path,
    *,
    paddle_url: str = "",
    uocr_url: str = "",
    post: Post | None = None,
) -> DualCorpusReport:
    started = time.perf_counter()
    jobs = _jobs_from_stage1(stage1_root)
    rows = tuple(
        _corpus_row(out_root, paddle_url, uocr_url, post, tier, stage1)
        for tier, stage1 in jobs
    )
    report = DualCorpusReport(
        stage1_root=stage1_root,
        out_root=out_root,
        rows=rows,
        files=len(rows),
        pages=sum(row.pages for row in rows),
        posts=sum(row.posts for row in rows),
        posts_answered=sum(row.posts_answered for row in rows),
        page_errors=sum(row.page_errors for row in rows),
        items_dropped=sum(row.items_dropped for row in rows),
        paddle_n=sum(row.paddle_n for row in rows),
        uocr_n=sum(row.uocr_n for row in rows),
        paddle_chars=sum(row.paddle_chars for row in rows),
        uocr_chars=sum(row.uocr_chars for row in rows),
        both_answered=sum(
            ("paddle" in row.answered) * ("uocr" in row.answered) for row in rows
        ),
        one_answered=sum(len(row.answered) == 1 for row in rows),
        none_answered=sum(len(row.answered) == 0 for row in rows),
        seconds=time.perf_counter() - started,
    )
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "stage2_manifest.json").write_text(
        json.dumps(_corpus_json(report), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_root / "stage2_report.txt").write_text(
        format_dual_report(report), encoding="utf-8"
    )
    return report


def _report_status(report: DualCorpusReport) -> str:
    """Per engine: how many drawings ended in each state. An empty column now says why."""
    return " ".join(
        f"{engine}:" + ",".join(
            f"{state}={sum(dict(row.status)[engine] == state for row in report.rows)}"
            for state in (ANSWERED, ABSENT_BY_CONFIG, ERRORED)
        )
        for engine in ("paddle", "uocr")
    )


def format_dual_report(report: DualCorpusReport) -> str:
    lines = [
        "STAGE 2 DUAL READ",
        f"from: {report.stage1_root}",
        (
            f"files={report.files}  pages={report.pages}  "
            f"posts={report.posts}  "
            f"posts_answered={report.posts_answered}  "
            f"page_errors={report.page_errors}  "
            f"items_dropped={report.items_dropped}  "
            f"status={_report_status(report)}  "
            f"paddle_n={report.paddle_n}  paddle_chars={report.paddle_chars}  "
            f"uocr_n={report.uocr_n}  uocr_chars={report.uocr_chars}  "
            f"both={report.both_answered}  one={report.one_answered}  "
            f"none={report.none_answered}  seconds={report.seconds:.1f}"
        ),
        "",
        (
            f"{'TIER':<10} {'PAGES':>5}  {'POSTS':>7}  {'ERR':>3}  {'DROP':>4}  "
            f"{'PADDLE_N':>8}  {'PADDLE_CHARS':>12}  "
            f"{'UOCR_N':>6}  {'UOCR_CHARS':>10}  {'ANSWERED':<16}  FILE"
        ),
    ]
    lines.extend(_format_dual_row(row) for row in report.rows)
    return "\n".join(lines) + "\n"


def _format_dual_row(row: DualCorpusRow) -> str:
    answered = ",".join(row.answered) or "(none)"
    posts = f"{row.posts_answered}/{row.posts}"
    return (
        f"{row.tier:<10} {row.pages:>5}  {posts:>7}  {row.page_errors:>3}  "
        f"{row.items_dropped:>4}  "
        f"{row.paddle_n:>8}  {row.paddle_chars:>12}  "
        f"{row.uocr_n:>6}  {row.uocr_chars:>10}  {answered:<16}  {row.path.name}"
    )


def _jobs_from_stage1(stage1_root: Path) -> tuple[tuple[str, RasterResult], ...]:
    data = json.loads((stage1_root / "stage1_manifest.json").read_text(encoding="utf-8"))
    return tuple(_job_from_drawing(stage1_root, drawing) for drawing in data["drawings"])


def _page_id(drawing: dict, index: int) -> str:
    """The id STAGE 1 assigned, read back -- never re-derived here.

    It was formatted from the same literal in two modules. Provenance (spec §7.1)
    refers to pages by this id, so two independent format strings is one edit away
    from a silent drift between what Stage 1 wrote and what Stage 2 cites.
    The fallback covers a manifest written before `page_ids` existed.
    """
    ids = drawing.get("page_ids") or ()
    return dict(enumerate(ids)).get(index, f"page_{index + 1:03d}")


def _page_fact(drawing: dict, key: str, index: int) -> float:
    """A per-page Stage 1 fact, or 0.0 when an older manifest predates the field."""
    values = drawing.get(key) or ()
    return float(dict(enumerate(values)).get(index, 0.0))


def _page_flag(drawing: dict, index: int) -> bool:
    """upright_applied from the Stage 1 manifest, or page_rotate on an older file."""
    flags = drawing.get("upright_applied")
    return _UPRIGHT_SOURCE[isinstance(flags, list)](drawing, flags, index)


def _upright_from_flags(drawing: dict, flags: list, index: int) -> bool:
    return bool(dict(enumerate(flags)).get(index, False))


def _upright_from_rotate(drawing: dict, flags: object, index: int) -> bool:
    return bool(_page_fact(drawing, "page_rotate", index))


_UPRIGHT_SOURCE = {True: _upright_from_flags, False: _upright_from_rotate}


def _job_from_drawing(stage1_root: Path, drawing: dict) -> tuple[str, RasterResult]:
    source = Path(drawing["path"])
    job = stage1_root / drawing["tier"] / source.stem
    pages = tuple(
        PageRaster(
            page_id=_page_id(drawing, index),
            source_file=source,
            page_number=int(
                dict(enumerate(drawing.get("page_numbers") or ())).get(index, index + 1)
            ),
            image_path=Path(
                dict(enumerate(drawing.get("image_paths") or ())).get(
                    index, job / f"page_{index + 1:02d}.png"
                )
            ),
            width_px=drawing["widths"][index],
            height_px=drawing["heights"][index],
            dpi=200.0,
            vector_segments=(),
            rendered=True,
            native_dpi_x=_page_fact(drawing, "native_dpi_x", index),
            native_dpi_y=_page_fact(drawing, "native_dpi_y", index),
            pixel_aspect_source=_page_fact(drawing, "pixel_aspect_source", index),
            content_rotate=int(_page_fact(drawing, "content_rotate", index)),
            content_margin=_page_fact(drawing, "content_margin", index),
            page_rotate=int(_page_fact(drawing, "page_rotate", index)),
            upright_applied=_page_flag(drawing, index),
        )
        for index in range(drawing["pages"])
    )
    return drawing["tier"], RasterResult(
        source=source,
        sha256=drawing["sha256"],
        pages=pages,
        seconds=0.0,
    )


def _corpus_row(
    out_root: Path,
    paddle_url: str,
    uocr_url: str,
    post: Post | None,
    tier: str,
    stage1: RasterResult,
) -> DualCorpusRow:
    dest = out_root / tier / stage1.source.stem
    result = dual_read(
        stage1,
        paddle_url=paddle_url,
        uocr_url=uocr_url,
        post=post,
        out_dir=dest,
    )
    _safe_print(result.as_text())
    posted = sum(state != ABSENT_BY_CONFIG for _, state in result.engine_status)
    return DualCorpusRow(
        tier=tier,
        path=stage1.source,
        pages=len(stage1.pages),
        posts=len(stage1.pages) * posted,
        posts_answered=len(stage1.pages) * posted - len(result.page_errors),
        page_errors=len(result.page_errors),
        items_dropped=len(result.items_dropped),
        paddle_n=len(result.paddle),
        paddle_chars=sum(len(item.text) for item in result.paddle),
        uocr_n=len(result.uocr),
        uocr_chars=sum(len(item.text) for item in result.uocr),
        answered=result.engines_answered,
        status=result.engine_status,
        seconds=result.seconds,
    )


def _corpus_json(report: DualCorpusReport) -> dict:
    return {
        "stage1_root": str(report.stage1_root),
        "out_root": str(report.out_root),
        "files": report.files,
        "pages": report.pages,
        "posts": report.posts,
        "posts_answered": report.posts_answered,
        "page_errors": report.page_errors,
        "items_dropped": report.items_dropped,
        "paddle_n": report.paddle_n,
        "uocr_n": report.uocr_n,
        "paddle_chars": report.paddle_chars,
        "uocr_chars": report.uocr_chars,
        "both_answered": report.both_answered,
        "one_answered": report.one_answered,
        "none_answered": report.none_answered,
        "seconds": report.seconds,
        "drawings": [
            {
                "tier": row.tier,
                "path": str(row.path),
                "pages": row.pages,
                "posts": row.posts,
                "posts_answered": row.posts_answered,
                "page_errors": row.page_errors,
                "items_dropped": row.items_dropped,
                "paddle_n": row.paddle_n,
                "paddle_chars": row.paddle_chars,
                "uocr_n": row.uocr_n,
                "uocr_chars": row.uocr_chars,
                "answered": list(row.answered),
                "status": {engine: state for engine, state in row.status},
                "seconds": row.seconds,
            }
            for row in report.rows
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Linear-8 Stage 2 dual read: one drawing or the Stage 1 corpus"
    )
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--from", dest="from_dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--paddle-url",
        default=os.environ.get("FACTORY_DIRECT_OCR_URL", ""),
    )
    parser.add_argument(
        "--uocr-url",
        default=os.environ.get("SHINRAI_UNLIMITED_OCR_URL")
        or os.environ.get("FACTORY_UNLIMITED_OCR_URL", ""),
    )
    args = parser.parse_args(argv)
    _MAIN[args.from_dir is not None](args)


def _main_one(args: argparse.Namespace) -> None:
    stage1 = raster(args.source, args.out)
    result = dual_read(
        stage1,
        paddle_url=args.paddle_url,
        uocr_url=args.uocr_url,
        out_dir=args.out,
    )
    _safe_print(result.as_text())


def _main_corpus(args: argparse.Namespace) -> None:
    report = dual_read_corpus(
        args.from_dir,
        args.out,
        paddle_url=args.paddle_url,
        uocr_url=args.uocr_url,
    )
    _safe_print(format_dual_report(report))


_MAIN = {False: _main_one, True: _main_corpus}


def _safe_print(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
