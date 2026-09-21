import json
from dataclasses import replace
from collections import Counter
from pathlib import Path
from shutil import copyfile

from linear8 import dual_read, raster
from linear8.corpus import raster_corpus
from linear8.types import PageRaster, RasterResult

FIXTURES = Path(__file__).parent / "fixtures"
PADDLE = "http://paddle.test/v1"
UOCR = "http://uocr.test/v1"
KILL = "http://127.0.0.1:1"


def _stage1(tmp_path: Path):
    return raster(FIXTURES / "blank.png", tmp_path)


def _stage1_corpus(tmp_path: Path) -> Path:
    """A two-drawing Stage 1 root, rastered for real."""
    easy = tmp_path / "cad" / "簡単-pack" / "簡単"
    easy.mkdir(parents=True)
    copyfile(FIXTURES / "one_page.pdf", easy / "alpha.pdf")
    copyfile(FIXTURES / "one_page.pdf", easy / "beta.pdf")
    stage1_root = tmp_path / "s1"
    raster_corpus(tmp_path / "cad", stage1_root)
    return stage1_root


def test_dual_read_is_callable():
    assert callable(dual_read)


def test_as_text_shows_the_input_pages_and_the_output_reads(tmp_path: Path):
    stage1 = _stage1(tmp_path)
    posted: list[str] = []

    def post(url: str, fields: dict, png: bytes) -> dict:
        posted.append(url)
        paddle = {
            "results": [
                {"text": "3.2t", "bbox": [10.0, 20.0, 110.0, 44.0], "confidence": 0.99}
            ]
        }
        uocr = {
            "items": [
                {
                    "text": "3.2t",
                    "bbox": [12.0, 22.0, 108.0, 40.0],
                    "label": "text",
                    "page": 1,
                    "coord_space": "norm_999",
                }
            ]
        }
        return {True: paddle, False: uocr}["/ocr" in url]

    result = dual_read(stage1, paddle_url=PADDLE, uocr_url=UOCR, post=post)
    text = result.as_text()
    assert "INPUT" in text
    assert "OUTPUT" in text
    assert str(stage1.source) in text
    assert "blank.png" in text or "page_01.png" in text
    assert "3.2t" in text
    assert result.source == stage1.source
    assert result.sha256 == stage1.sha256
    assert result.pages == stage1.pages
    assert len(result.paddle) == 1
    assert result.paddle[0].engine == "paddle"
    assert result.paddle[0].page == 1
    assert result.paddle[0].bbox_px == (10.0, 20.0, 110.0, 44.0)
    assert result.paddle[0].text == "3.2t"
    assert result.paddle[0].confidence == 0.99
    page = stage1.pages[0]
    assert 0 <= result.paddle[0].bbox_px[0] < page.width_px
    assert 0 <= result.paddle[0].bbox_px[1] < page.height_px
    assert result.uocr[0].engine == "uocr"
    assert result.uocr[0].confidence is None
    assert result.uocr[0].bbox_px == (12.0, 22.0, 108.0, 40.0)
    assert result.engines_answered == ("paddle", "paddle_en", "uocr")
    assert result.page_errors == ()
    assert "page_errors=0" in text
    assert not hasattr(result, "ocr_text")
    # THREE posts, two of them to the same PaddleOCR server: it hosts both the
    # Japanese and the Latin recogniser and picks between them per request.
    assert len(posted) == 3
    assert sorted(posted) == [
        "http://paddle.test/v1/ocr",
        "http://paddle.test/v1/ocr",
        "http://uocr.test/v1/parse?grounding=true",
    ]


def test_kill_switch_does_not_post_and_returns_empty_uocr(tmp_path: Path):
    posted: list[str] = []

    def post(url: str, fields: dict, png: bytes) -> dict:
        posted.append(url)
        return {
            "results": [
                {"text": "hi", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 0.5}
            ]
        }

    result = dual_read(
        _stage1(tmp_path),
        paddle_url=PADDLE,
        uocr_url=KILL,
        post=post,
    )
    assert result.uocr == ()
    assert result.engines_answered == ("paddle", "paddle_en")
    assert result.page_errors == ()
    assert all("127.0.0.1:1" not in url for url in posted)
    # Both Paddle engines post; only UOCR is killed.
    assert len(posted) == 2


def test_failed_engine_is_an_empty_set_not_a_skip(tmp_path: Path):
    def post(url: str, fields: dict, png: bytes) -> dict:
        raise ConnectionError(url)

    result = dual_read(
        _stage1(tmp_path),
        paddle_url=PADDLE,
        uocr_url=UOCR,
        post=post,
    )
    assert result.paddle == ()
    assert result.uocr == ()
    assert result.engines_answered == ()
    assert result.pages  # input still present
    assert result.page_errors[0][0] == 1
    assert result.page_errors[0][1] == "paddle"
    assert result.page_errors[0][2].startswith("ConnectionError:")
    # Three readers now, recorded in submit order: paddle, paddle_en, uocr.
    assert [item[1] for item in result.page_errors] == ["paddle", "paddle_en", "uocr"]
    assert result.page_errors[2][0] == 1
    assert result.page_errors[2][2].startswith("ConnectionError:")
    assert "grounding=true" in result.page_errors[2][2]


def test_empty_stage1_pages_still_returns_the_input(tmp_path: Path):
    missing = raster(tmp_path / "nope.pdf", tmp_path / "out")
    result = dual_read(missing, paddle_url=PADDLE, uocr_url=UOCR, post=lambda *a: {})
    assert result.pages == ()
    assert result.paddle == ()
    assert result.uocr == ()
    assert "INPUT" in result.as_text()
    assert f"source={missing.source}" in result.as_text()


def test_one_failed_page_keeps_the_other(tmp_path: Path):
    first = raster(FIXTURES / "blank.png", tmp_path / "p1")
    second = raster(FIXTURES / "blank.png", tmp_path / "p2")
    page2 = replace(second.pages[0], page_number=2)
    stage1 = RasterResult(
        source=first.source,
        sha256=first.sha256,
        pages=first.pages + (page2,),
        seconds=0.0,
    )
    boom_path = second.pages[0].image_path

    # COUNTED PER ENGINE, NOT GLOBALLY. Both Paddle recognisers post, on their
    # own threads, so a global call index no longer maps to a page -- the order
    # is whatever the pool decides. Per language it is deterministic again:
    # call 1 is page 1, call 2 is page 2, call 3 is page 2's retry.
    n: dict = {}

    def post(url: str, fields: dict, png: bytes) -> dict:
        key = fields.get("language", "?")
        n[key] = n.get(key, 0) + 1
        # page 2 is call 2, and its retry is call 3 — a page that FAILS
        # fails both attempts. (Failing only call 2 now tests the retry.)
        {2: _raise, 3: _raise}.get(n[key], lambda: None)()
        return {
            "results": [
                {"text": "keep", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 1.0}
            ]
        }

    result = dual_read(stage1, paddle_url=PADDLE, uocr_url=KILL, post=post)
    assert [item.text for item in result.paddle] == ["keep"]
    assert [item.text for item in result.paddle_en] == ["keep"], (
        "the Latin engine reads the same page and keeps the same good one"
    )
    assert result.paddle[0].page == 1
    assert result.engines_answered == ("paddle", "paddle_en")
    # a page that fails is now a page that failed TWICE, and says so
    why = "ConnectionError: page 2 (after retry; first attempt: ConnectionError: page 2)"
    assert result.page_errors == ((2, "paddle", why), (2, "paddle_en", why))
    assert "page_errors=2" in result.as_text()
    assert "page 02  paddle  ConnectionError: page 2 (after retry; first attempt: ConnectionError: page 2)" in result.as_text()
    assert boom_path == second.pages[0].image_path


def _raise() -> None:
    raise ConnectionError("page 2")


def test_out_dir_does_not_write_into_stage1(tmp_path: Path):
    stage1 = _stage1(tmp_path / "s1")
    out = tmp_path / "s2"

    def post(url: str, fields: dict, png: bytes) -> dict:
        return {
            "results": [
                {"text": "x", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 0.5}
            ]
        }

    dual_read(
        stage1,
        paddle_url=PADDLE,
        uocr_url=KILL,
        post=post,
        out_dir=out,
    )
    payload = json.loads((out / "reads.json").read_text(encoding="utf-8"))
    assert payload["page_errors"] == []
    assert not (stage1.pages[0].image_path.parent / "reads.json").exists()


def test_corpus_prints_every_engine_count_and_writes_reads_json(tmp_path: Path):
    from linear8.dual_ocr import dual_read_corpus, format_dual_report

    easy = tmp_path / "cad" / "簡単-pack" / "簡単"
    easy.mkdir(parents=True)
    copyfile(FIXTURES / "one_page.pdf", easy / "alpha.pdf")
    copyfile(FIXTURES / "one_page.pdf", easy / "beta.pdf")
    stage1_root = tmp_path / "s1"
    raster_corpus(tmp_path / "cad", stage1_root)

    def post(url: str, fields: dict, png: bytes) -> dict:
        paddle = {
            "results": [
                {"text": "3.2t", "bbox": [10.0, 20.0, 30.0, 40.0], "confidence": 0.9}
            ]
        }
        uocr = {
            "items": [
                {
                    "text": "3.2",
                    "bbox": [11.0, 21.0, 31.0, 41.0],
                    "coord_space": "norm_999",
                }
            ]
        }
        return {True: paddle, False: uocr}["/ocr" in url]

    report = dual_read_corpus(
        stage1_root,
        tmp_path / "s2",
        paddle_url=PADDLE,
        uocr_url=UOCR,
        post=post,
    )
    text = format_dual_report(report)
    assert report.files == 2
    assert report.pages == 2
    assert report.paddle_n == 2
    assert report.uocr_n == 2
    assert report.both_answered == 2
    assert report.posts == 6, "2 pages x 3 engines actually posted"
    assert report.posts_answered == 6
    assert report.page_errors == 0
    assert report.items_dropped == 0
    assert "STAGE 2 DUAL READ" in text
    assert "PADDLE_N" in text
    assert "posts_answered=6" in text
    assert "page_errors=0" in text
    assert "alpha.pdf" in text
    assert (tmp_path / "s2" / "easy" / "alpha" / "reads.json").is_file()
    assert "ocr_text" not in text


def test_uocr_without_coord_space_is_not_kept(tmp_path: Path):
    def post(url: str, fields: dict, png: bytes) -> dict:
        paddle = {
            "results": [
                {"text": "ok", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 1.0}
            ]
        }
        uocr = {
            "items": [
                {"text": "3.2t", "bbox": [12.0, 22.0, 108.0, 40.0], "page": 1}
            ]
        }
        return {True: paddle, False: uocr}["/ocr" in url]

    result = dual_read(
        _stage1(tmp_path), paddle_url=PADDLE, uocr_url=UOCR, post=post
    )
    assert result.paddle[0].text == "ok"
    assert result.uocr == ()
    assert result.engines_answered == ("paddle", "paddle_en", "uocr")


def test_uocr_wrong_coord_space_is_not_kept(tmp_path: Path):
    def post(url: str, fields: dict, png: bytes) -> dict:
        paddle = {
            "results": [
                {"text": "ok", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 1.0}
            ]
        }
        uocr = {
            "items": [
                {
                    "text": "3.2t",
                    "bbox": [12.0, 22.0, 108.0, 40.0],
                    "coord_space": "page_px",
                }
            ]
        }
        return {True: paddle, False: uocr}["/ocr" in url]

    result = dual_read(
        _stage1(tmp_path), paddle_url=PADDLE, uocr_url=UOCR, post=post
    )
    assert result.uocr == ()


def test_failed_page_is_written_into_reads_json(tmp_path: Path):
    # PER ENGINE, not a global index: both Paddle recognisers post on their own
    # threads, so "call 1" globally is whichever thread got there first.
    n: dict = {}

    def post(url: str, fields: dict, png: bytes) -> dict:
        key = fields.get("language", "?")
        n[key] = n.get(key, 0) + 1
        # page 1 is call 1, and its retry is call 2 — both must fail for the
        # page to be a genuine failure.
        {1: _raise, 2: _raise}.get(n[key], lambda: None)()
        return {
            "results": [
                {"text": "x", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 0.5}
            ]
        }

    out = tmp_path / "s2"
    dual_read(
        _stage1(tmp_path / "s1"),
        paddle_url=PADDLE,
        uocr_url=KILL,
        post=post,
        out_dir=out,
    )
    payload = json.loads((out / "reads.json").read_text(encoding="utf-8"))
    why = (
        "ConnectionError: page 2 (after retry; first attempt: "
        "ConnectionError: page 2)"
    )
    # Both Paddle engines read the same page and both fail it. UOCR is killed,
    # so it never posts and contributes no error -- which is the distinction
    # `engine_status` exists for.
    assert payload["page_errors"] == [
        {"page": 1, "engine": "paddle", "reason": why},
        {"page": 1, "engine": "paddle_en", "reason": why},
    ]


def test_uocr_url_shapes_all_post_parse_once(tmp_path: Path):
    posted: list[str] = []

    def post(url: str, fields: dict, png: bytes) -> dict:
        posted.append(url)
        return {
            "items": [
                {
                    "text": "x",
                    "bbox": [1.0, 2.0, 3.0, 4.0],
                    "coord_space": "norm_999",
                }
            ]
        }

    for base in (
        "http://uocr.test",
        "http://uocr.test/v1",
        "http://uocr.test/v1/parse",
    ):
        posted.clear()
        dual_read(
            _stage1(tmp_path / base.replace("://", "_").replace("/", "_")),
            paddle_url=KILL,
            uocr_url=base,
            post=post,
        )
        assert posted == ["http://uocr.test/v1/parse?grounding=true"]


def test_every_engine_posts_at_the_same_time(tmp_path: Path):
    """The barrier IS the assertion: it only releases when all readers are in
    it at once, so a serialised implementation times out.

    Sized to the engine count, not to 2. Left at 2 with three readers, the
    third waited alone and timed out -- reported as that engine erroring, which
    looks like an engine fault rather than a stale test."""
    import threading

    from linear8.dual_ocr import ENGINE_COUNT

    barrier = threading.Barrier(ENGINE_COUNT, timeout=5)

    def post(url: str, fields: dict, png: bytes) -> dict:
        barrier.wait()
        paddle = {
            "results": [
                {"text": "ok", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 1.0}
            ]
        }
        uocr = {
            "items": [
                {
                    "text": "ok",
                    "bbox": [1.0, 2.0, 3.0, 4.0],
                    "coord_space": "norm_999",
                }
            ]
        }
        return {True: paddle, False: uocr}["/ocr" in url]

    result = dual_read(
        _stage1(tmp_path), paddle_url=PADDLE, uocr_url=UOCR, post=post
    )
    assert result.engines_answered == ("paddle", "paddle_en", "uocr")
    assert result.page_errors == ()


def test_engine_status_tells_absent_apart_from_errored(tmp_path: Path):
    """The whole point of the field: () and () are opposite facts.

    Both engines produce an empty tuple and both drop out of engines_answered.
    One was switched off on purpose; the other broke. A 160-page run must be
    able to say which.
    """

    def post(url: str, fields: dict, png: bytes) -> dict:
        raise ConnectionError(url)

    result = dual_read(
        _stage1(tmp_path), paddle_url=PADDLE, uocr_url=KILL, post=post
    )
    assert result.paddle == ()
    assert result.uocr == ()
    assert result.engines_answered == ()
    status = dict(result.engine_status)
    assert status["paddle"] == "errored"
    assert status["paddle_en"] == "errored"
    assert status["uocr"] == "absent_by_config"
    # and the distinction survives into page_errors: the kill switch never POSTed
    assert [item[1] for item in result.page_errors] == ["paddle", "paddle_en"]


def test_engine_status_is_answered_when_both_reply(tmp_path: Path):
    def post(url: str, fields: dict, png: bytes) -> dict:
        paddle = {
            "results": [{"text": "ok", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 1.0}]
        }
        uocr = {
            "items": [
                {"text": "ok", "bbox": [1.0, 2.0, 3.0, 4.0], "coord_space": "norm_999"}
            ]
        }
        return {True: paddle, False: uocr}["/ocr" in url]

    result = dual_read(
        _stage1(tmp_path), paddle_url=PADDLE, uocr_url=UOCR, post=post
    )
    assert dict(result.engine_status) == {
        "paddle": "answered",
        "paddle_en": "answered",
        "uocr": "answered",
    }
    assert "paddle=answered" in result.as_text()
    assert "uocr=answered" in result.as_text()


def test_engine_status_reaches_reads_json(tmp_path: Path):
    def post(url: str, fields: dict, png: bytes) -> dict:
        return {
            "results": [{"text": "ok", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 1.0}]
        }

    dest = tmp_path / "out"
    dual_read(
        _stage1(tmp_path / "s1"),
        paddle_url=PADDLE,
        uocr_url=KILL,
        post=post,
        out_dir=dest,
    )
    payload = json.loads((dest / "reads.json").read_text(encoding="utf-8"))
    assert payload["engine_status"] == {
        "paddle": "answered",
        "paddle_en": "answered",
        "uocr": "absent_by_config",
    }


def test_a_schema_drift_is_not_a_blank_corpus(tmp_path: Path):
    """The one way Stage 2 could report a clean run having read nothing.

    A 200 OK whose item schema drifted raises no HTTP error, so `page_errors`
    stays 0 and `engine_status` stays `answered`. Before `items_dropped` the
    only trace was a yield of zero -- which is also exactly what a genuinely
    blank corpus looks like. That is L-018 inside the stage that owns yield.
    """
    stage1 = _stage1(tmp_path)

    def drifted(url, fields, png):
        return {"results": [{"text": "660", "bbox": [1, 2, 3, 4], "score": 0.98}]}

    result = dual_read(stage1, paddle_url=PADDLE, post=drifted, out_dir=tmp_path / "o")
    assert result.paddle == ()
    assert result.page_errors == ()
    assert dict(result.engine_status)["paddle"] == "answered"
    # Both Paddle recognisers read the same drifted body, and they are now
    # distinguishable in the record: ("paddle", ...) and ("paddle_en", ...).
    assert len(result.items_dropped) == 2
    assert [row[1] for row in result.items_dropped] == ["paddle", "paddle_en"]
    page, engine, reason = result.items_dropped[0]
    assert (page, engine) == (1, "paddle")
    assert "confidence" in reason, reason
    assert "DROPPED" in result.as_text()
    written = json.loads((tmp_path / "o" / "reads.json").read_text(encoding="utf-8"))
    assert written["items_dropped"][0]["engine"] == "paddle"


def test_a_uocr_item_in_an_unknown_space_says_so(tmp_path: Path):
    """Dropping it is right (§ one coordinate space). Dropping it quietly is not."""
    stage1 = _stage1(tmp_path)

    def other_space(url, fields, png):
        return {"items": [{"text": "660", "bbox": [1, 2, 3, 4], "coord_space": "norm_1024"}]}

    result = dual_read(stage1, uocr_url=UOCR, post=other_space, out_dir=tmp_path / "o")
    assert result.uocr == ()
    assert [item[1] for item in result.items_dropped] == ["uocr"]
    assert "norm_1024" in result.items_dropped[0][2]


def test_an_http_failure_records_which_status(monkeypatch):
    """500 is the engine choking on THIS page; 404 is a wrong endpoint; 413 is a
    page too large. They used to record the identical string -- the bare URL --
    so every HTTP failure row named a constant instead of the diagnosis.

    This drives the REAL _http_post; an earlier version of this test rebuilt the
    formatting in its own stub and passed against code that had been reverted.
    """
    import urllib.error
    import urllib.request

    from linear8 import dual_ocr

    reasons = {}
    for code, phrase in ((500, "Internal Server Error"), (404, "Not Found")):

        def boom(req, timeout=0, code=code, phrase=phrase):
            raise urllib.error.HTTPError(req.full_url, code, phrase, {}, None)

        monkeypatch.setattr(dual_ocr.urllib.request, "urlopen", boom)
        try:
            dual_ocr._http_post("http://paddle.test/ocr", {}, b"png")
        except ConnectionError as exc:
            reasons[code] = str(exc)
    assert "500" in reasons[500], reasons
    assert "404" in reasons[404], reasons
    assert reasons[500] != reasons[404], "a 500 and a 404 must not read alike"


def test_coverage_counts_posts_not_pages(tmp_path: Path):
    """With BOTH engines switched off nothing is posted, and the old metric
    ('pages with no page_errors') called every page answered."""
    from linear8.dual_ocr import dual_read_corpus, format_dual_report

    stage1_root = _stage1_corpus(tmp_path)
    report = dual_read_corpus(stage1_root, tmp_path / "s2", paddle_url="", uocr_url="")
    assert report.pages > 0
    assert report.posts == 0, "nothing was posted, so nothing can have been answered"
    assert report.posts_answered == 0
    assert "posts=0" in format_dual_report(report)


def test_parse_paddle_keeps_the_shape_the_other_tree_binds(tmp_path: Path):
    """`drawing_pipeline/ocr/paddle.py` calls `parse_paddle` and returns it whole.

    Widening this name to the (kept, dropped) pair broke that tree with nothing
    red on either side -- the pair is len 2 and `out[0].text` raises. The pair
    lives under `read_paddle`; these two names keep their original shape.
    """
    from linear8.dual_ocr import parse_paddle, parse_uocr, read_paddle, read_uocr

    page = _stage1(tmp_path).pages[0]
    p_body = {"results": [{"text": "660", "bbox": [1, 2, 3, 4], "confidence": 0.9}]}
    u_body = {"items": [{"text": "660", "bbox": [1, 2, 3, 4], "coord_space": "norm_999"}]}

    for parse, read, body in ((parse_paddle, read_paddle, p_body), (parse_uocr, read_uocr, u_body)):
        flat = parse(page, body)
        assert len(flat) == 1 and flat[0].text == "660", "flat tuple of Read, not a pair"
        kept, dropped = read(page, body)
        assert kept == flat and dropped == ()



def test_a_transient_failure_is_retried_once_and_the_page_is_kept(tmp_path: Path):
    """MEASURED: re-posting the 25 files a sweep lost recovered 22 of them,
    and one file failed, answered, then failed again on identical bytes."""
    calls = []

    def post(url: str, fields: dict, png: bytes) -> dict:
        calls.append(url)
        first_try = len([u for u in calls if u == url]) == 1
        if first_try:
            raise ConnectionError("transient")
        return {"results": [{"text": "12", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 0.9}]}

    result = dual_read(_stage1(tmp_path), paddle_url=PADDLE, uocr_url=KILL, post=post)
    assert "paddle" in result.engines_answered
    assert result.paddle, "the retry's answer must be kept"
    assert result.page_errors == ()


def test_the_post_is_attempted_exactly_twice_never_more(tmp_path: Path):
    """A retry, not a storm -- PER ENGINE.

    Counted per LANGUAGE, not in total: both Paddle recognisers live on one
    server and post to one URL, so a total would silently track the engine count
    and this would stop testing the retry at all.
    """
    calls = []

    def post(url: str, fields: dict, png: bytes) -> dict:
        calls.append(fields.get("language"))
        raise ConnectionError("still down")

    result = dual_read(_stage1(tmp_path), paddle_url=PADDLE, uocr_url=KILL, post=post)
    per_engine = Counter(calls)
    assert per_engine, "nothing was posted at all"
    for language, n in per_engine.items():
        assert n == 2, f"{language}: expected 2 attempts for 1 page, got {n}"
    assert "paddle" not in result.engines_answered


def test_a_failure_that_survives_the_retry_reports_both_attempts(tmp_path: Path):
    """A retried error must not look like a single one."""

    def post(url: str, fields: dict, png: bytes) -> dict:
        raise ConnectionError("timed out")

    result = dual_read(_stage1(tmp_path), paddle_url=PADDLE, uocr_url=KILL, post=post)
    assert result.page_errors
    why = result.page_errors[0][2]
    assert "after retry" in why
    assert "first attempt" in why


def test_a_parse_failure_is_not_retried(tmp_path: Path):
    """Deterministic: the same bytes parse the same way. Retrying buys a
    second round trip for the identical answer."""
    calls = []

    def post(url: str, fields: dict, png: bytes) -> dict:
        calls.append(fields.get("language"))
        return {"results": "not-a-list"}

    dual_read(_stage1(tmp_path), paddle_url=PADDLE, uocr_url=KILL, post=post)
    per_engine = Counter(calls)
    for language, n in per_engine.items():
        assert n == 1, f"{language}: a parse failure must not re-post; got {n}"


def test_the_timeout_exceeds_the_slowest_read_ever_measured():
    """62 real Unlimited-OCR page reads: median 41.5 s, p95 68.1 s, max 91.8 s.
    Drop this below that max and pages that were about to answer are cut off."""
    from linear8.dual_ocr import HTTP_TIMEOUT_S

    assert HTTP_TIMEOUT_S >= 92, "must clear the 91.8 s slowest observed success"
    assert HTTP_TIMEOUT_S < 180, "180 s was 91% of a 4 h sweep spent on dead requests"


def test_each_paddle_engine_is_named_in_its_own_reads(tmp_path: Path):
    """The two Paddle recognisers must be tellable apart in the output.

    `_paddle_item` stamps every Read `engine="paddle"` -- true while one Paddle
    engine existed, and silently wrong once the Latin engine was added: BOTH
    came back labelled `paddle`, so the stage's whole product was
    unattributable. Measured before the fix, `items_dropped` held two identical
    `(1, 'paddle', ...)` rows for two different readers.
    """
    def post(url: str, fields: dict, png: bytes) -> dict:
        return {
            "results": [
                {"text": "x", "bbox": [1.0, 2.0, 3.0, 4.0], "confidence": 0.5}
            ]
        }

    result = dual_read(_stage1(tmp_path), paddle_url=PADDLE, uocr_url=KILL, post=post)
    assert result.paddle and result.paddle_en
    assert {item.engine for item in result.paddle} == {"paddle"}
    assert {item.engine for item in result.paddle_en} == {"paddle_en"}


def test_the_orientation_sweep_is_the_deployment_s_to_set():
    """Each angle is another full detector pass on a CPU-bound server, so this string
    is a wall-clock multiplier. It was hardcoded to four while the deploy already
    carried FACTORY_DIRECT_OCR_ORIENTATIONS=0,90,270 and nothing read it."""
    import importlib
    import os

    import linear8.dual_ocr as mod

    previous = os.environ.get("FACTORY_DIRECT_OCR_ORIENTATIONS")
    try:
        os.environ["FACTORY_DIRECT_OCR_ORIENTATIONS"] = "0,90,270"
        importlib.reload(mod)
        assert mod.PADDLE_FIELDS["orientations"] == "0,90,270"
        assert mod.PADDLE_EN_FIELDS["orientations"] == "0,90,270", "the Latin twin follows it too"

        os.environ["FACTORY_DIRECT_OCR_ORIENTATIONS"] = "   "
        importlib.reload(mod)
        assert mod.PADDLE_FIELDS["orientations"] == mod.ORIENTATIONS_DEFAULT

        del os.environ["FACTORY_DIRECT_OCR_ORIENTATIONS"]
        importlib.reload(mod)
        assert mod.PADDLE_FIELDS["orientations"] == mod.ORIENTATIONS_DEFAULT
        assert mod.PADDLE_FIELDS["language"] == "auto"
    finally:
        os.environ.pop("FACTORY_DIRECT_OCR_ORIENTATIONS", None)
        if previous is not None:
            os.environ["FACTORY_DIRECT_OCR_ORIENTATIONS"] = previous
        importlib.reload(mod)
