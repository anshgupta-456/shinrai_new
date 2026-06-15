#!/usr/bin/env python3
"""doclaynet_bbox_eval.py — citation bbox-accuracy eval (P10·B1).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Measures how tightly SHINRAI's extracted text-region bboxes (the rectangles a
citation highlights) cover the TRUE source region, via IoU against ground truth.

Dataset: docling-project/DocLayNet-v1.2 (CDLA-Permissive-1.0 — commercial-OK).
Each page carries the ORIGINAL `pdf` bytes (→ run OUR ingest) + `pdf_cells`
(text + bbox per cell → text-anchored GT). EN-only (the only commercial-clean
layout-bbox set; a JA spot-check via XFUND is research-only, never shipped).

Pipeline per page:
  pdf bytes → POST /ingest → regions[] (bbox in PDF points, TOP-LEFT) →
  for each region, text-anchor to the pdf_cells whose text is inside it →
  GT box = union of matched cell boxes (converted to points) → IoU.

Coordinate gotcha (research-flagged): pdf_cells are in the COCO image space
(coco_w×coco_h, e.g. 1025²); our ingest emits PDF points. We scale GT by
original_size/coco_size. Origin: both top-left. We SELF-CALIBRATE (try the
coco-scaled vs identity interpretation, keep the one with higher median IoU)
and DUMP a one-page diagnostic so the alignment is verified before the numbers
are trusted — the golden-overlay discipline, in eval form.

Run ON the WS (needs the ingest sidecar + `datasets`):
  /home/dev/doclaynet-eval/.venv/bin/python doclaynet_bbox_eval.py --n 40
"""
from __future__ import annotations

import argparse
import gc
import io
import json
import os
import re
import sys

INGEST_URL = os.environ.get("SHINRAI_INGEST_URL", "http://127.0.0.1:8209/ingest")
TENANT = os.environ.get("SHINRAI_EVAL_TENANT", "tenant-corp-0001")
PRODUCT = os.environ.get("SHINRAI_EVAL_PRODUCT", "corporate")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def collect_examples(n: int) -> list[dict]:
    """Stream the test split, materialize n examples, then drop the generator
    (the streaming parquet reader segfaults at interpreter teardown otherwise)."""
    from datasets import load_dataset

    ds = load_dataset("docling-project/DocLayNet-v1.2", split="test", streaming=True)
    out = []
    for ex in ds:
        cells = []
        for group in (ex.get("pdf_cells") or []):
            for c in (group if isinstance(group, list) else [group]):
                t = _norm(c.get("text", ""))
                b = c.get("bbox")
                if t and b and len(b) == 4:
                    cells.append((t, [float(x) for x in b]))  # [x,y,w,h]
        md = ex.get("metadata") or {}
        out.append({
            "pdf": bytes(ex["pdf"]),
            "cells": cells,
            "coco_w": float(md.get("coco_width") or 1025.0),
            "coco_h": float(md.get("coco_height") or 1025.0),
            "orig_w": float(md.get("original_width") or md.get("coco_width") or 1025.0),
            "orig_h": float(md.get("original_height") or md.get("coco_height") or 1025.0),
            "category": md.get("doc_category", "?"),
        })
        if len(out) >= n:
            break
    del ds
    gc.collect()
    return out


def ingest_regions(pdf: bytes) -> list[dict]:
    import requests

    r = requests.post(
        INGEST_URL,
        files={"file": ("page.pdf", io.BytesIO(pdf), "application/pdf")},
        data={"tenant_id": TENANT, "product": PRODUCT},
        timeout=120,
    )
    r.raise_for_status()
    body = r.json()
    regions = []
    for rg in body.get("regions", []):
        bbox = rg.get("bbox")
        text = rg.get("text") or rg.get("content") or ""
        if bbox and len(bbox) == 4:
            regions.append({"bbox": [float(x) for x in bbox], "text": _norm(text)})
    return regions, body


def gt_box(cell_xywh: list[float], sx: float, sy: float) -> list[float]:
    """COCO [x,y,w,h] → points TOP-LEFT [x0,y0,x1,y1] via per-axis scale."""
    x, y, w, h = cell_xywh
    return [x * sx, y * sy, (x + w) * sx, (y + h) * sy]


def iou(a: list[float], b: list[float]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix1 - ix0), max(0.0, iy1 - iy0)
    inter = iw * ih
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def union(boxes: list[list[float]]) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def score_page(regions: list[dict], cells: list[tuple], sx: float, sy: float) -> list[float]:
    """For each ingest region, GT = union of cells whose text is inside the region
    text; IoU(region.bbox, GT). Skips regions with no text anchor."""
    ious = []
    for rg in regions:
        rtext = rg["text"]
        if not rtext:
            continue
        matched = [gt_box(b, sx, sy) for (t, b) in cells if t and t in rtext]
        if not matched:
            continue
        ious.append(iou(rg["bbox"], union(matched)))
    return ious


def pct(v: list[float], p: float) -> float:
    if not v:
        return 0.0
    s = sorted(v)
    return s[min(len(s) - 1, int(p * len(s)))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "doclaynet_bbox_result.json"))
    args = ap.parse_args()

    print(f"[doclaynet-bbox] collecting {args.n} pages…", flush=True)
    exs = collect_examples(args.n)
    print(f"[doclaynet-bbox] got {len(exs)} pages; running ingest…", flush=True)

    # accumulate IoUs under two coordinate interpretations → self-calibrate
    by_scale: dict[str, list[float]] = {"coco_scaled": [], "identity": []}
    pages_ok = 0
    diag = None
    for i, ex in enumerate(exs):
        try:
            regions, body = ingest_regions(ex["pdf"])
        except Exception as e:  # noqa: BLE001
            print(f"  page {i}: ingest failed: {e}", flush=True)
            continue
        if not regions:
            continue
        pages_ok += 1
        sx_c, sy_c = ex["orig_w"] / ex["coco_w"], ex["orig_h"] / ex["coco_h"]
        by_scale["coco_scaled"] += score_page(regions, ex["cells"], sx_c, sy_c)
        by_scale["identity"] += score_page(regions, ex["cells"], 1.0, 1.0)
        if diag is None and regions:
            diag = {
                "region_keys": sorted(body["regions"][0].keys()) if body.get("regions") else [],
                "n_regions": len(regions), "n_cells": len(ex["cells"]),
                "sample_region_bbox": regions[0]["bbox"],
                "coco_wh": [ex["coco_w"], ex["coco_h"]], "orig_wh": [ex["orig_w"], ex["orig_h"]],
            }

    # pick the interpretation with the higher median IoU (calibration)
    best = max(by_scale, key=lambda k: pct(by_scale[k], 0.5))
    ious = by_scale[best]
    n = len(ious)
    result = {
        "dataset": "docling-project/DocLayNet-v1.2 (test)",
        "pages_evaluated": pages_ok, "matched_regions": n,
        "coordinate_interpretation": best,
        "calibration": {k: {"median_iou": round(pct(v, 0.5), 3), "n": len(v)} for k, v in by_scale.items()},
        "iou_mean": round(sum(ious) / n, 3) if n else 0.0,
        "iou_median": round(pct(ious, 0.5), 3),
        "iou_p10": round(pct(ious, 0.10), 3), "iou_p90": round(pct(ious, 0.90), 3),
        "hit@0.5": round(sum(1 for x in ious if x >= 0.5) / n, 3) if n else 0.0,
        "hit@0.7": round(sum(1 for x in ious if x >= 0.7) / n, 3) if n else 0.0,
        "hit@0.9": round(sum(1 for x in ious if x >= 0.9) / n, 3) if n else 0.0,
        "miss@0 (IoU==0)": round(sum(1 for x in ious if x == 0.0) / n, 3) if n else 0.0,
        "diagnostic_first_page": diag,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"[doclaynet-bbox] wrote {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
