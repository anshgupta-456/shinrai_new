#!/usr/bin/env python3
"""Run the vision extraction lane over a golden-IR corpus and persist predictions.

The HITL benchmark's golden layer: every image in <corpus>/images/ goes through
the SAME extract_sketch_ir lane the product uses (backend from
FACTORY_VISION_BACKEND / --backend), and the raw predicted SketchIR is written to
<out>/<stem>.pred.json for hitl_metrics.py to score against <corpus>/ir/<stem>.json.

Controlled-comparison rule: to compare two VLMs, run this twice with only the
served model changed (same backend lane, same prompts, same parsing). The meta.json
fingerprint records backend/url/model so mismatched arms cannot be confused later.

Usage:
  python eval/run_vision_golden.py --corpus <dir> --out <dir> \
      [--backend qwen9b] [--limit 0] [--concurrency 2]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KERNEL = ROOT.parent / "kernel"
VISION = ROOT.parent / "vision"
for p in (KERNEL, VISION):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from extract_sketch import extract_sketch_ir, resolve_vision_model, resolve_vision_url, vision_backend  # noqa: E402


async def _run_one(sem: asyncio.Semaphore, image: Path, out: Path) -> dict:
    async with sem:
        t0 = time.time()
        try:
            res = await extract_sketch_ir(image)
            row = {
                "stem": image.stem,
                "ok": res.ok,
                "errors": res.errors,
                "clarify": [c.model_dump() for c in res.clarify],
                "ir": res.ir.model_dump() if res.ir else None,
                "elapsed_s": round(time.time() - t0, 2),
            }
        except Exception as exc:  # noqa: BLE001 — a dead endpoint must be visible, not scored
            row = {
                "stem": image.stem,
                "ok": False,
                "errors": [f"runner_exception: {exc}"],
                "clarify": [],
                "ir": None,
                "elapsed_s": round(time.time() - t0, 2),
            }
        (out / f"{image.stem}.pred.json").write_text(
            json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        status = "ok" if row["ok"] else ("ERR:" + (row["errors"][0][:60] if row["errors"] else "?"))
        print(f"  {image.stem}: {status} ({row['elapsed_s']}s)", flush=True)
        return row


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", type=Path, required=True, help="dir containing images/ and ir/")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--backend", default="", help="overrides FACTORY_VISION_BACKEND")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--fresh", action="store_true", help="re-run stems that already have predictions")
    args = ap.parse_args()

    if args.backend:
        os.environ["FACTORY_VISION_BACKEND"] = args.backend

    images_dir = args.corpus / "images"
    images = sorted(p for p in images_dir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    if args.limit:
        images = images[: args.limit]
    if not images:
        print(f"FATAL: no images under {images_dir}", file=sys.stderr)
        return 2

    args.out.mkdir(parents=True, exist_ok=True)
    if not args.fresh:
        images = [p for p in images if not (args.out / f"{p.stem}.pred.json").exists()]

    meta = {
        "backend": vision_backend(),
        "url": resolve_vision_url(None),
        "model": resolve_vision_model(None),
        "corpus": str(args.corpus),
        "n_images": len(images),
    }
    (args.out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"vision-golden run: {meta['backend']} model={meta['model']} url={meta['url']} n={len(images)}")

    sem = asyncio.Semaphore(args.concurrency)
    rows = await asyncio.gather(*(_run_one(sem, img, args.out) for img in images))
    n_ok = sum(1 for r in rows if r["ok"])
    print(f"done: {n_ok}/{len(rows)} ok -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
