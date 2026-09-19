"""§4.2 2c — the corpus runner, which must survive being interrupted.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A full pass is ~28 hours against this box, so "it will be interrupted" is a
design input, not a risk. These pin the two properties that follow from that:
a finished page is never redone, and a failed page never stops the run.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from drawing_pipeline import ladder_corpus as lc


@pytest.fixture(autouse=True)
def _no_retry_sleep(monkeypatch):
    """Retries are real; their 20 s backoff is not, in a unit test."""
    monkeypatch.setattr(lc, "RETRY_S", 0.0)


def _corpus(tmp_path: Path, pages: int = 2) -> Path:
    """A Stage 1 root with real PNGs and a manifest shaped like Stage 1's."""
    import cv2

    root = tmp_path / "s1"
    job = root / "easy" / "alpha"
    job.mkdir(parents=True)
    paths = []
    for index in range(pages):
        page = np.full((120, 200), 255, dtype=np.uint8)
        cv2.putText(page, "660", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 3)
        path = job / f"page_{index + 1:02d}.png"
        path.write_bytes(cv2.imencode(".png", page)[1].tobytes())
        paths.append(str(path))
    root.mkdir(parents=True, exist_ok=True)
    (root / "stage1_manifest.json").write_text(
        json.dumps(
            {
                "drawings": [
                    {
                        "tier": "easy",
                        "path": str(tmp_path / "alpha.pdf"),
                        "pages": pages,
                        "image_paths": paths,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return root


def _stub_reads(monkeypatch, text: str = "660"):
    """Both engines answer, identically, without a network."""

    def post(url, fields, png):
        return {
            "results": [{"text": text, "bbox": [10.0, 20.0, 90.0, 70.0], "confidence": 0.9}],
            "items": [
                {"text": text, "bbox": [10.0, 20.0, 90.0, 70.0], "coord_space": "norm_999"}
            ],
        }

    import linear8.dual_ocr as dual

    monkeypatch.setattr(dual, "_http_post", post)
    monkeypatch.setattr(lc, "readers", lambda page, **kw: _FakeReaders(text))


class _FakeReaders:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[dict] = []

    def read_page(self, treatment, engine, image):
        self.calls.append({"treatment": treatment, "engine": engine, "error": None})
        return ({"text": self.text, "bbox": (0.0, 0.0, 1e6, 1e6)},)

    def read_sheet(self, treatment, engine, sheet):
        self.calls.append({"treatment": treatment, "engine": engine, "error": None})
        return {tile["index"]: self.text for tile in sheet.get("tiles", ())}


def test_it_settles_every_page_and_writes_one_file_each(tmp_path, monkeypatch):
    _stub_reads(monkeypatch)
    report = lc.ladder_corpus(_corpus(tmp_path), tmp_path / "out", paddle_url="p", uocr_url="u")

    assert report["pages"] == 2
    assert report["pages_settled"] == 2
    assert report["page_errors"] == 0
    assert report["consensus"] > 0, "both engines said the same thing"
    for index in (1, 2):
        written = tmp_path / "out" / "easy" / "alpha" / f"page_{index:02d}.json"
        assert written.is_file()
        assert json.loads(written.read_text(encoding="utf-8"))["regions"] > 0


def test_a_finished_page_is_never_redone(tmp_path, monkeypatch):
    """28 hours WILL be interrupted; a resumed run must not start again."""
    _stub_reads(monkeypatch)
    root = _corpus(tmp_path)
    out = tmp_path / "out"
    first = lc.ladder_corpus(root, out, paddle_url="p", uocr_url="u")
    assert first["skipped_already_done"] == 0

    def explode(*args, **kwargs):
        raise AssertionError("a finished page was read again")

    monkeypatch.setattr(lc, "_read_page", explode)
    second = lc.ladder_corpus(root, out, paddle_url="p", uocr_url="u")

    assert second["skipped_already_done"] == 2
    assert second["page_errors"] == 0
    assert second["regions"] == first["regions"], "the earlier numbers are carried"


def test_a_failed_page_is_a_row_and_the_run_continues(tmp_path, monkeypatch):
    """§7A.4: recorded, never swallowed -- and never fatal to the other 159."""
    _stub_reads(monkeypatch)
    calls = {"n": 0}
    real = lc._read_page

    def flaky(png, page_index, source, paddle_url, uocr_url, workers):
        """Page 1 fails EVERY attempt; page 2 is healthy.

        It must exhaust the retries, otherwise the retry rescues it and this
        stops testing what it is named for -- which is exactly what happened
        when retries were added.
        """
        calls["n"] += 1
        return {True: _boom, False: real}[calls["n"] <= lc.ATTEMPTS](
            png, page_index, source, paddle_url, uocr_url, workers
        )

    def _boom(*args, **kwargs):
        raise ConnectionError("engine went away")

    monkeypatch.setattr(lc, "_read_page", flaky)
    report = lc.ladder_corpus(_corpus(tmp_path), tmp_path / "out", paddle_url="p", uocr_url="u")

    assert report["pages"] == 2
    assert report["page_errors"] == 1
    assert report["pages_settled"] == 1
    failed = [d for d in report["drawings"] if d["error"]]
    assert "ConnectionError" in failed[0]["error"]
    assert "engine went away" in failed[0]["error"]


def test_limit_takes_a_prefix_so_a_smoke_run_is_cheap(tmp_path, monkeypatch):
    _stub_reads(monkeypatch)
    report = lc.ladder_corpus(
        _corpus(tmp_path, pages=4), tmp_path / "out", paddle_url="p", uocr_url="u", limit=2
    )
    assert report["pages"] == 2


def test_the_manifest_records_what_a_reader_would_need(tmp_path, monkeypatch):
    _stub_reads(monkeypatch)
    lc.ladder_corpus(_corpus(tmp_path), tmp_path / "out", paddle_url="p", uocr_url="u")
    report = json.loads(
        (tmp_path / "out" / "ladder_manifest.json").read_text(encoding="utf-8")
    )
    for key in (
        "pages",
        "pages_settled",
        "page_errors",
        "skipped_already_done",
        "regions",
        "consensus",
        "calls",
        "call_errors",
        "seconds",
    ):
        assert key in report, key


def test_a_settled_page_keeps_its_dissent_and_not_run(tmp_path, monkeypatch):
    """The agreement PROFILE is the point of running every rung; a result that
    kept only the winning text would throw away what the run was for."""
    _stub_reads(monkeypatch)
    lc.ladder_corpus(_corpus(tmp_path, pages=1), tmp_path / "out", paddle_url="p", uocr_url="u")
    page = json.loads(
        (tmp_path / "out" / "easy" / "alpha" / "page_01.json").read_text(encoding="utf-8")
    )
    result = page["results"][0]
    for key in ("agreement", "agreement_support", "treatments_run", "not_run", "dissenting"):
        assert key in result, key


def test_a_healthy_page_costs_exactly_one_attempt(tmp_path, monkeypatch):
    """The retry must be LAZY.

    Written eagerly first (`tuple(...)`), every page ran all three attempts and
    slept through two of them -- the suite hung. A success must stop the loop.
    """
    _stub_reads(monkeypatch)
    calls = {"n": 0}
    real = lc._read_page

    def counted(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(lc, "_read_page", counted)
    lc.ladder_corpus(_corpus(tmp_path, pages=1), tmp_path / "out", paddle_url="p", uocr_url="u")
    assert calls["n"] == 1, f"a healthy page took {calls['n']} attempts"


def test_a_transient_failure_is_retried_and_then_succeeds(tmp_path, monkeypatch):
    """The box drops. A 30 s blip must not cost a page for the whole pass."""
    _stub_reads(monkeypatch)
    calls = {"n": 0}
    real = lc._read_page

    def flaky(*args, **kwargs):
        calls["n"] += 1
        return {1: _drop, 2: _drop}.get(calls["n"], real)(*args, **kwargs)

    def _drop(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(lc, "_read_page", flaky)
    report = lc.ladder_corpus(
        _corpus(tmp_path, pages=1), tmp_path / "out", paddle_url="p", uocr_url="u"
    )
    assert calls["n"] == 3
    assert report["page_errors"] == 0
    assert report["pages_settled"] == 1


def test_the_recorded_reason_is_the_real_last_failure(tmp_path, monkeypatch):
    """Not a generic "gave up" -- the operator needs to know it was the network."""
    _stub_reads(monkeypatch)

    def always_drop(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(lc, "_read_page", always_drop)
    report = lc.ladder_corpus(
        _corpus(tmp_path, pages=1), tmp_path / "out", paddle_url="p", uocr_url="u"
    )
    assert report["page_errors"] == 1
    assert "TimeoutError: timed out" in report["drawings"][0]["error"]


def test_a_settled_page_carries_the_per_engine_profile(tmp_path, monkeypatch):
    """An 11-hour pass must not write 160 pages that cannot answer
    "which engine read this right".

    The cross-engine vote is silent on most real regions, so the per-engine
    self-consistency is what is left to rank them by. It is computed in
    `settle`; if the corpus writer drops it on the way to disk, it may as well
    not exist.
    """
    _stub_reads(monkeypatch)
    lc.ladder_corpus(_corpus(tmp_path, pages=1), tmp_path / "out", paddle_url="p", uocr_url="u")
    page = json.loads(
        (tmp_path / "out" / "easy" / "alpha" / "page_01.json").read_text(encoding="utf-8")
    )
    result = page["results"][0]
    # EVERY engine in the grid, not a hardcoded pair. Written as the literal
    # ("paddle", "uocr") this passed while the Latin engine's readings were
    # being silently dropped on the way to disk.
    from drawing_pipeline.ocr.region_refiner import ENGINES

    assert len(ENGINES) >= 3, "the grid has more than the original pair"
    for engine in ENGINES:
        for field in ("text", "support", "ran"):
            assert f"{engine}_{field}" in result, f"{engine}_{field}"
    assert result["paddle_support"] > 0, "the stub engine agreed with itself"
