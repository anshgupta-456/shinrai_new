# /// script
# requires-python = ">=3.10"
# dependencies = ["requests"]
# ///
"""ndl_ocr_eval.py — OCR quality on NDL pdmocrdataset-part1 (PDM, scanned JA books).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs each staged page image through the REAL ingest sidecar (/ingest — density
gate → PaddleOCR-jpn) and scores hypothesis text against the per-box ground
truth from the LINE-format annotations.

METRIC: order-insensitive char-bigram recall/precision/F1 (the ja_eval.py
methodology). Strict CER is ill-defined here: the corpus is 1870–1940 vertical
print and the annotation boxes carry no reading order, so any linearization of
the reference is arbitrary. Recorded as a STRESS baseline (classical vertical
JA is far from the modern-document tuning of PaddleOCR-jpn) — not a gate on
modern-doc quality.

Run ON the WS:  uv run testdata/evals/ndl_ocr_eval.py [--n 80] [--dataset DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests

INGEST_URL = "http://127.0.0.1:8209/ingest"
TENANT = "eval-ndl-0001"
PRODUCT = "corporate"

_WS = re.compile(r"\s+")


def normalize(s: str) -> str:
    return _WS.sub("", s)


def bigrams(s: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in range(len(s) - 1):
        b = s[i : i + 2]
        out[b] = out.get(b, 0) + 1
    return out


def bigram_prf(ref: str, hyp: str) -> tuple[float, float, float]:
    rb, hb = bigrams(ref), bigrams(hyp)
    if not rb or not hb:
        return 0.0, 0.0, 0.0
    overlap = sum(min(c, hb.get(b, 0)) for b, c in rb.items())
    recall = overlap / sum(rb.values())
    precision = overlap / sum(hb.values())
    f1 = 0.0 if recall + precision == 0 else 2 * recall * precision / (recall + precision)
    return recall, precision, f1


def reference_text(ann_path: Path) -> str:
    d = json.loads(ann_path.read_text(encoding="utf-8"))
    return normalize("".join(b.get("text", "") for b in d.get("boxes", [])))


def ocr_hypothesis(img_path: Path) -> str:
    with img_path.open("rb") as fh:
        r = requests.post(
            INGEST_URL,
            data={"tenant_id": TENANT, "product": PRODUCT},
            files={"file": (img_path.name, fh, "image/jpeg")},
            timeout=300,
        )
    r.raise_for_status()
    payload = r.json()
    parts = [c.get("text") or c.get("content") or "" for c in payload.get("chunks", [])]
    parts += [reg.get("content", "") for reg in payload.get("regions", [])]
    return normalize("".join(parts))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="/mnt/e/ai/datasets/ndl-ocr-part1")
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--out", default="/home/dev/.shinrai/ndl-ocr-eval.json")
    args = ap.parse_args()

    root = Path(args.dataset)
    imgs = sorted(root.rglob("*.jpg"))[: args.n]
    if not imgs:
        print("no images staged — run fetch-ndl-ocr.sh first", file=sys.stderr)
        return 2

    rows = []
    t0 = time.time()
    for i, img in enumerate(imgs, 1):
        ann = Path(str(img).replace("/img/", "/json/")).with_suffix(".json")
        if not ann.exists():
            print(f"[skip] no annotation for {img.name}")
            continue
        ref = reference_text(ann)
        if len(ref) < 4:
            print(f"[skip] empty reference {ann.name}")
            continue
        try:
            hyp = ocr_hypothesis(img)
        except Exception as exc:  # noqa: BLE001 — record the failure, keep measuring
            print(f"[fail] {img.name}: {exc}")
            rows.append({"image": img.name, "error": str(exc)})
            continue
        recall, precision, f1 = bigram_prf(ref, hyp)
        rows.append(
            {
                "image": img.name,
                "ref_chars": len(ref),
                "hyp_chars": len(hyp),
                "bigram_recall": round(recall, 4),
                "bigram_precision": round(precision, 4),
                "bigram_f1": round(f1, 4),
            }
        )
        print(f"[{i}/{len(imgs)}] {img.name} R={recall:.3f} P={precision:.3f} F1={f1:.3f}")

    ok = [r for r in rows if "bigram_f1" in r]
    summary = {
        "corpus": "NDL pdmocrdataset-part1 (PDM, 1870-1940 vertical JA print — STRESS baseline)",
        "n_scored": len(ok),
        "n_failed": len(rows) - len(ok),
        "macro_bigram_recall": round(sum(r["bigram_recall"] for r in ok) / len(ok), 4) if ok else 0,
        "macro_bigram_precision": round(sum(r["bigram_precision"] for r in ok) / len(ok), 4) if ok else 0,
        "macro_bigram_f1": round(sum(r["bigram_f1"] for r in ok) / len(ok), 4) if ok else 0,
        "wall_s": round(time.time() - t0, 1),
        "rows": rows,
    }
    Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
