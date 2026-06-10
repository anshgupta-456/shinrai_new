"""THE step-10 quality gate runner — stdlib-only (runs on the WS host).

POSTs every eval fixture through the LIVE sidecar (real LiteParse → real
PaddleOCR-jpn → real ODL when enabled) and scores JA char-bigram recall
against the silver GT. Also times per-page OCR (budget ≤15s/page) and runs
the born-digital fast path as a sanity check.

  python3 eval/run_eval.py --url http://127.0.0.1:8209 [--gate 0.907]

Exit 0 only if every scan fixture clears the gate. Per INGEST-PLAN: a
failing gate is a FOUNDER decision point — do not improvise a fallback lane.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ja_eval import bigram_recall  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TESTS_FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def post_ingest(url: str, pdf: Path, tenant="eval-tenant", product="corporate") -> dict:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("tenant_id", tenant), ("product", product)):
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"{pdf.name}\"\r\nContent-Type: application/pdf\r\n\r\n"
        ).encode()
        + pdf.read_bytes()
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{url}/ingest",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=1800) as resp:
        return json.loads(resp.read().decode("utf-8"))


def hyp_text(body: dict) -> str:
    # reconstruct from primary_content (no overlap double-count)
    return "".join(c.get("primary_content") or c["content"] for c in body["chunks"])


def page_count(pdf: Path) -> int:
    # cheap page count: count /Type /Page (not /Pages) markers
    data = pdf.read_bytes()
    return max(data.count(b"/Type /Page") - data.count(b"/Type /Pages"), 1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8209")
    ap.add_argument("--gate", type=float, default=0.907)
    ap.add_argument("--ocr-budget-s-per-page", type=float, default=15.0)
    args = ap.parse_args()

    failures: list[str] = []
    report: dict = {"gate": args.gate, "scans": {}, "born_digital": {}}

    # ── scan fixtures: the OCR path + THE recall gate ────────────────────────
    scans = sorted(FIXTURES.glob("*.scan.pdf"))
    if not scans:
        print("NO scan fixtures — run make_scan_fixture.py first", file=sys.stderr)
        return 2
    for scan in scans:
        gt = (scan.parent / scan.name.replace(".scan.pdf", ".gt.txt")).read_text(encoding="utf-8")
        t0 = time.monotonic()
        body = post_ingest(args.url, scan)
        dt = time.monotonic() - t0
        pages = body.get("page_count") or page_count(scan)
        recall = bigram_recall(gt, hyp_text(body))
        per_page = dt / max(pages, 1)
        report["scans"][scan.stem] = {
            "recall": round(recall, 4),
            "pages": pages,
            "s_per_page": round(per_page, 2),
            "source_kind": body["source_kind"],
            "ocr_used": body["ocr_used"],
        }
        status = "PASS" if recall >= args.gate else "FAIL"
        print(f"[{status}] {scan.stem}: recall={recall:.4f} (gate {args.gate}) "
              f"pages={pages} {per_page:.1f}s/page kind={body['source_kind']}")
        if recall < args.gate:
            failures.append(f"{scan.stem} recall {recall:.4f} < {args.gate}")
        if per_page > args.ocr_budget_s_per_page:
            failures.append(f"{scan.stem} {per_page:.1f}s/page > {args.ocr_budget_s_per_page}")
        if not body["ocr_used"]:
            failures.append(f"{scan.stem} did not exercise OCR (scan path broken?)")

    # ── born-digital fast path sanity ────────────────────────────────────────
    bd = TESTS_FIXTURES / "ja_born_digital.pdf"
    if bd.exists():
        t0 = time.monotonic()
        body = post_ingest(args.url, bd)
        dt = time.monotonic() - t0
        report["born_digital"] = {
            "s": round(dt, 2),
            "source_kind": body["source_kind"],
            "chunks": len(body["chunks"]),
        }
        print(f"[info] born-digital: {dt:.2f}s kind={body['source_kind']} chunks={len(body['chunks'])}")
        if body["source_kind"] != "born_digital":
            failures.append("born-digital fixture did not take the fast path")
        if dt > 10.0:
            failures.append(f"born-digital path took {dt:.1f}s (sanity bound 10s)")

    out = Path(__file__).resolve().parent / "last_eval_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"report → {out}")

    if failures:
        print("GATE FAILURES:\n  - " + "\n  - ".join(failures), file=sys.stderr)
        return 1
    print("ALL GATES GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
