"""Concurrent OCR accuracy run — stdlib-only, meant to run ON THE MODEL BOX against its own ingest sidecar.

Posts several scan fixtures at the same time (one thread per file, like several users uploading together), then scores each
reading against its silver ground truth and writes a JSON report.

  python3 eval/concurrent_eval.py --url http://127.0.0.1:8209 --mode both --out report.json

Scores (order-insensitive, so reading-order differences do not count as errors; see ja_eval.py):
  recall     share of the ground truth's character pairs found in the reading
  precision  share of the reading's character pairs that exist in the ground truth (what OCR invented or garbled)
  F1         their harmonic mean
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ja_eval import char_bigrams, normalize  # noqa: E402
from run_eval import FIXTURES, post_ingest  # noqa: E402


def hyp_text(body: dict) -> str:
    """The reading as a person reads it: a table arrives as its parent chunk AND one child chunk per row (the rows exist so the Brain can
    find one row); counting both repeats the table and halves precision, so a row is left out when its parent table is in the list."""
    chunks = body["chunks"]
    shown = {(c.get("meta") or {}).get("table_id") for c in chunks if (c.get("meta") or {}).get("block_type") == "table"}
    return "".join(
        c.get("primary_content") or c["content"]
        for c in chunks
        if not ((c.get("meta") or {}).get("block_type") == "table_row" and (c.get("meta") or {}).get("table_id") in shown)
    )


def score(gt: str, hyp: str) -> dict:
    g, h = char_bigrams(gt), char_bigrams(hyp)
    hit = sum((g & h).values())
    recall = hit / sum(g.values()) if g else 1.0
    precision = hit / sum(h.values()) if h else 0.0
    f1 = 2 * recall * precision / (recall + precision) if recall + precision else 0.0
    return {
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "f1": round(f1, 4),
        "gt_chars": len(normalize(gt)),
        "read_chars": len(normalize(hyp)),
    }


def fact_scores(scan: Path, hyp: str) -> dict:
    """Exact business facts (ids, amounts, dates) from <name>.facts.json: how many are in the reading, character for character."""
    path = scan.parent / scan.name.replace(".scan.pdf", ".facts.json")
    if not path.exists():
        return {}
    facts = json.loads(path.read_text(encoding="utf-8"))
    h = normalize(hyp)
    missing = [f for f in facts if normalize(f) not in h]
    return {"facts": len(facts), "facts_found": len(facts) - len(missing), "facts_missing": missing}


def similarity(gt: str, hyp: str) -> float:
    """Ordered similarity of the two texts (1.0 = identical); unlike the pair scores it punishes a wrong reading order."""
    import difflib

    return round(difflib.SequenceMatcher(None, normalize(gt), normalize(hyp), autojunk=False).ratio(), 4)


def run_one(url: str, scan: Path, out: dict) -> None:
    t0 = time.monotonic()
    try:
        body = post_ingest(url, scan)
    except Exception as exc:  # noqa: BLE001
        out[scan.stem] = {"error": f"{type(exc).__name__}: {exc}", "seconds": round(time.monotonic() - t0, 1)}
        return
    dt = time.monotonic() - t0
    gt = (scan.parent / scan.name.replace(".scan.pdf", ".gt.txt")).read_text(encoding="utf-8")
    hyp = hyp_text(body)
    out[scan.stem] = {
        **score(gt, hyp),
        "similarity": similarity(gt, hyp),
        **fact_scores(scan, hyp),
        "seconds": round(dt, 1),
        "pages": body.get("page_count"),
        "source_kind": body.get("source_kind"),
        "ocr_used": body.get("ocr_used"),
        "chunks": len(body.get("chunks", [])),
        "quality": (body.get("parser_meta") or {}).get("ocr_page_confidence"),
        "hypothesis": hyp,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8209")
    ap.add_argument("--mode", choices=["concurrent", "sequential", "both"], default="both")
    ap.add_argument("--out", default="concurrent_report.json")
    ap.add_argument("--fixtures", default=str(FIXTURES), help="folder of <name>.scan.pdf + <name>.gt.txt [+ <name>.facts.json]")
    args = ap.parse_args()
    scans = sorted(Path(args.fixtures).glob("*.scan.pdf"))
    report: dict = {"files": [s.stem for s in scans]}

    if args.mode in ("sequential", "both"):
        seq: dict = {}
        t0 = time.monotonic()
        for scan in scans:
            run_one(args.url, scan, seq)
        report["sequential"] = {"wall_s": round(time.monotonic() - t0, 1), "files": seq}
        print(f"sequential: {report['sequential']['wall_s']}s", flush=True)

    if args.mode in ("concurrent", "both"):
        conc: dict = {}
        threads = [threading.Thread(target=run_one, args=(args.url, s, conc)) for s in scans]
        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        report["concurrent"] = {"wall_s": round(time.monotonic() - t0, 1), "files": conc}
        print(f"concurrent: {report['concurrent']['wall_s']}s", flush=True)

    for mode in ("sequential", "concurrent"):
        if mode in report:
            for name, r in report[mode]["files"].items():
                if "error" in r:
                    print(f"[{mode}] {name}: ERROR {r['error']}")
                else:
                    fact = f" facts={r['facts_found']}/{r['facts']} missing={r['facts_missing']}" if "facts" in r else ""
                    print(f"[{mode}] {name}: recall={r['recall']} precision={r['precision']} f1={r['f1']} similarity={r['similarity']} "
                          f"{r['seconds']}s pages={r['pages']} chunks={r['chunks']}{fact}")
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
