"""§4.2 2c/2d — the full ladder over a Stage 1 corpus.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Stage 2a (`linear8.dual_ocr`) reads every page twice and fuses nothing. This is
the other half: ink clusters, regions from all three sources, the 24-treatment
grid on both engines, and consensus computed per region.

BOTH ENGINES, ALL 24 RUNGS. Measured, that is the whole cost: wall time per page
is Unlimited-OCR's serialised work, ~24 x 27 s at its generation cap, and
neither engine parallelises (speedup 1.0x at 2, 4 and 8 concurrent). No
client-side change moves it -- packing was tried twice and made it slower,
because UOCR is generative and its cost tracks the text it emits, which a page
fixes. The uniform 48-reading profile is kept deliberately: an agreement that
held under 17 of 24 treatments is a different fact from one that held once, and
dropping rungs from one engine would throw that away to save time.

THE "~28 HOURS" THIS FILE USED TO CLAIM WAS EXTRAPOLATED FROM TWO PAGES, AND
BOTH WERE EASY ONES. A census of all 160 gives 31,017 ink clusters: median 78 a
page, p90 277, max 13,090. The two pages the estimate came from hold 34 and 32.
Cost tracks clusters, so the real figure is several days, not one. Recorded
because an estimate off by an order of magnitude is what made a stalled run look
like a healthy one for hours. Time it against the census, never against page 1.

RESUMABLE, BECAUSE 28 HOURS WILL BE INTERRUPTED. Every page writes its own file
as soon as it is settled, and a page whose file already exists is skipped. A
killed run therefore resumes where it stopped instead of starting again, which
is the same reason `runtime/` has a lease and a cache.

EVERY FAILURE IS A ROW. A page that raises is recorded with its reason and the
run continues; `page_errors` in the manifest is the count. Nothing is swallowed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from drawing_pipeline.ocr.clusters import ink_clusters
from drawing_pipeline.ocr.consensus import settle
from drawing_pipeline.ocr.live import readers
from drawing_pipeline.ocr.region_refiner import ENGINES, WORKERS, run_ladder
from drawing_pipeline.ocr.regions import form_regions

#: How many times one page is attempted before it is recorded as failed.
#:
#: The box drops. A first full pass lost all 160 pages to a window of
#: `TimeoutError` / `WinError 10060` while 206 was away, and a page that fails
#: writes no file, so a resumed run retries it -- but only on the NEXT pass. A
#: 30-second blip should not cost a page for 28 hours.
ATTEMPTS = 3
#: Seconds between attempts. Long enough for a restarting sidecar to answer.
RETRY_S = 20.0


def ladder_corpus(
    stage1_root: Path,
    out_root: Path,
    *,
    paddle_url: str = "",
    uocr_url: str = "",
    workers: int = WORKERS,
    limit: int = 0,
) -> dict:
    """Run the ladder over every page Stage 1 rendered."""
    started = time.perf_counter()
    manifest = json.loads(
        (stage1_root / "stage1_manifest.json").read_text(encoding="utf-8")
    )
    jobs = _jobs(manifest, limit)
    out_root.mkdir(parents=True, exist_ok=True)
    rows = tuple(
        _page(job, out_root, paddle_url, uocr_url, workers, index, len(jobs))
        for index, job in enumerate(jobs)
    )
    report = {
        "stage1_root": str(stage1_root),
        "out_root": str(out_root),
        "pages": len(rows),
        "pages_settled": sum(1 for row in rows if not row["error"]),
        "page_errors": sum(1 for row in rows if row["error"]),
        "skipped_already_done": sum(1 for row in rows if row["skipped"]),
        "regions": sum(row["regions"] for row in rows),
        "consensus": sum(row["consensus"] for row in rows),
        "calls": sum(row["calls"] for row in rows),
        "call_errors": sum(row["call_errors"] for row in rows),
        "seconds": time.perf_counter() - started,
        "drawings": list(rows),
    }
    (out_root / "ladder_manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def _jobs(manifest: dict, limit: int) -> tuple[tuple, ...]:
    every = tuple(
        (drawing["tier"], Path(drawing["path"]), index, Path(path))
        for drawing in manifest["drawings"]
        for index, path in enumerate(drawing["image_paths"])
    )
    return _LIMIT[limit > 0](every, limit)


def _all(every, limit):
    return every


def _some(every, limit):
    return every[:limit]


_LIMIT = {True: _some, False: _all}


def _page(job, out_root, paddle_url, uocr_url, workers, index, total) -> dict:
    tier, source, page_index, png = job
    dest = out_root / tier / source.stem
    out = dest / f"page_{page_index + 1:02d}.json"
    return _RUN[out.is_file()](
        job, out, paddle_url, uocr_url, workers, index, total
    )


def _skip(job, out, paddle_url, uocr_url, workers, index, total) -> dict:
    done = json.loads(out.read_text(encoding="utf-8"))
    _say(f"[{index + 1}/{total}] skip (done) {out.parent.name}/{out.name}")
    return {
        "page": str(out),
        "skipped": True,
        "error": "",
        "regions": done.get("regions", 0),
        "consensus": done.get("consensus", 0),
        "calls": done.get("calls", 0),
        "call_errors": done.get("call_errors", 0),
        "seconds": done.get("seconds", 0.0),
    }


def _settle_page(job, out, paddle_url, uocr_url, workers, index, total) -> dict:
    tier, source, page_index, png = job
    started = time.perf_counter()
    try:
        payload = _attempted(png, page_index, source, paddle_url, uocr_url, workers)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _say(
            f"[{index + 1}/{total}] {source.stem[:38]} p{page_index + 1}  "
            f"regions={payload['regions']} consensus={payload['consensus']} "
            f"calls={payload['calls']} {payload['seconds']:.0f}s"
        )
        return {
            "page": str(out),
            "skipped": False,
            "error": "",
            **{k: payload[k] for k in ("regions", "consensus", "calls", "call_errors", "seconds")},
        }
    except Exception as exc:  # recorded, never swallowed
        reason = f"{type(exc).__name__}: {exc}"
        _say(f"[{index + 1}/{total}] ERROR {source.stem[:38]} p{page_index + 1}  {reason[:70]}")
        return {
            "page": str(out),
            "skipped": False,
            "error": reason,
            "regions": 0,
            "consensus": 0,
            "calls": 0,
            "call_errors": 0,
            "seconds": time.perf_counter() - started,
        }


_RUN = {True: _skip, False: _settle_page}


def _attempted(png, page_index, source, paddle_url, uocr_url, workers) -> dict:
    """One page, retried on a transient failure, then raised.

    `next(filter(...))` stops at the first success, so a healthy page costs one
    attempt. The last failure is re-raised so the reason recorded is the real
    one and not a generic "gave up".
    """
    # LAZY, and that is the whole point. Written as `tuple(...)` first, which is
    # EAGER: a page that succeeded on attempt 1 still ran attempts 2 and 3 and
    # slept through both, so the test suite hung. A generator stops at the first
    # success, so a healthy page costs exactly one attempt and no sleep.
    seen: list = []

    def attempts():
        for attempt in range(ATTEMPTS):
            outcome = _try_once(
                png, page_index, source, paddle_url, uocr_url, workers, attempt
            )
            seen.append(outcome)
            yield outcome

    done = next(filter(lambda outcome: outcome[0] is not None, attempts()), None)
    return _OUTCOME[done is not None](done, seen)


def _try_once(png, page_index, source, paddle_url, uocr_url, workers, attempt):
    """(payload, error). Sleeps before every attempt after the first."""
    time.sleep(RETRY_S * min(attempt, 1) * attempt)
    try:
        return _read_page(png, page_index, source, paddle_url, uocr_url, workers), None
    except Exception as exc:
        return None, exc


def _won(done, tries) -> dict:
    return done[0]


def _lost(done, tries) -> dict:
    raise tries[-1][1]


_OUTCOME = {True: _won, False: _lost}


def _read_page(png, page_index, source, paddle_url, uocr_url, workers) -> dict:
    """One page, end to end: clusters -> regions -> ladder -> consensus."""
    import cv2
    import numpy as np

    from linear8.dual_ocr import (
        PADDLE_FIELDS,
        _http_post,
        _paddle_endpoint,
        _uocr_endpoint,
        parse_paddle,
        parse_uocr,
    )
    from linear8.preprocess import preprocess
    from linear8.types import PageRaster

    started = time.perf_counter()
    gray = cv2.imdecode(np.fromfile(str(png), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    page = PageRaster(
        page_id=f"page_{page_index + 1:03d}",
        source_file=source,
        page_number=page_index + 1,
        image_path=png,
        width_px=int(gray.shape[1]),
        height_px=int(gray.shape[0]),
        dpi=200.0,
        vector_segments=(),
        rendered=True,
        native_dpi_x=0.0,
        native_dpi_y=0.0,
        pixel_aspect_source=0.0,
        page_rotate=0,
        upright_applied=False,
    )
    variants = preprocess(page)
    clusters = ink_clusters(variants.get("binary"))

    # §2d: three sources always. The whole-page reads are what merge clusters an
    # engine read as one string, so a wide read corresponds to one region.
    raw = png.read_bytes()
    paddle = _boxes(parse_paddle(page, _http_post(_paddle_endpoint(paddle_url), PADDLE_FIELDS, raw)))
    # The Latin engine proposes positions the Japanese one drops outright --
    # measured, 7 of its 29 boxes on page 1 have no JA counterpart. One extra
    # ~1 s call so those become regions instead of depending on the ink lane.
    paddle_en = _boxes(
        parse_paddle(
            page,
            _http_post(
                _paddle_endpoint(paddle_url), {**PADDLE_FIELDS, "language": "en"}, raw
            ),
        )
    )
    uocr = _boxes(parse_uocr(page, _http_post(_uocr_endpoint(uocr_url), {}, raw)))
    regions = form_regions(
        paddle=paddle, paddle_en=paddle_en, uocr=uocr, clusters=clusters
    )

    reader = readers(page, paddle_url=paddle_url, uocr_url=uocr_url)
    laddered = run_ladder(
        regions,
        read_page=reader.read_page,
        read_sheet=reader.read_sheet,
        variants=variants,
        clusters=clusters,
        workers=workers,
    )
    settled = tuple(settle(row["readings"]) for row in laddered)
    return {
        "source": str(source),
        "page_id": page.page_id,
        "clusters": len(clusters),
        "regions": len(regions),
        "consensus": sum(1 for s in settled if s["consensus"]),
        "calls": len(reader.calls),
        "call_errors": sum(1 for c in reader.calls if c["error"]),
        "seconds": time.perf_counter() - started,
        "results": [
            {
                "id": region["id"],
                "final_bbox": list(region["final_bbox"]),
                "region_sources": list(region["region_sources"]),
                "text": s["text"],
                "consensus": s["consensus"],
                "agreement": s["agreement"],
                "agreement_support": s["agreement_support"],
                "treatments_run": s["treatments_run"],
                "not_run": list(s["not_run"]),
                "dissenting": s["dissenting"],
                # The per-engine profile, because the cross-engine vote is
                # silent on most regions and this is what is left to rank them
                # by. Dropped here, a multi-day pass writes 160 pages that
                # cannot answer "which engine read this right".
                #
                # DRIVEN BY `ENGINES`, NEVER A LITERAL. This was written as the
                # pair ("paddle", "uocr"), which was true when it was written and
                # silently wrong the moment a third reader was added: the Latin
                # engine ran on all 24 rungs, answered 29 items a page, and every
                # one of its readings was dropped on the way to disk. The engine
                # looked inert when it was working perfectly.
                **{
                    key: s[key]
                    for engine in ENGINES
                    for key in (f"{engine}_text", f"{engine}_support", f"{engine}_ran")
                },
            }
            for region, s in zip(regions, settled)
        ],
    }


def _boxes(reads) -> tuple[dict, ...]:
    return tuple({"text": r.text, "bbox": r.bbox_px} for r in reads)


def _say(text: str) -> None:
    sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))
    sys.stdout.buffer.flush()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Stage 2c ladder over a Stage 1 corpus")
    parser.add_argument("--from", dest="from_dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--paddle-url", default="")
    parser.add_argument("--uocr-url", default="")
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    report = ladder_corpus(
        args.from_dir,
        args.out,
        paddle_url=args.paddle_url,
        uocr_url=args.uocr_url,
        workers=args.workers,
        limit=args.limit,
    )
    _say(
        f"\nLADDER CORPUS  pages={report['pages']} settled={report['pages_settled']} "
        f"errors={report['page_errors']} skipped={report['skipped_already_done']}\n"
        f"  regions={report['regions']} consensus={report['consensus']} "
        f"calls={report['calls']} call_errors={report['call_errors']} "
        f"seconds={report['seconds']:.0f}"
    )


if __name__ == "__main__":
    main()
