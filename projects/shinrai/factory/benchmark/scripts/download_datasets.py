#!/usr/bin/env python3
"""download_datasets.py — fetch + normalize PUBLIC datasets into the 'prepared' layout.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Each public corpus is converted ONCE into the common on-disk shape the ``prepared``
adapter reads (``dataset.json`` + ``golden.jsonl`` + ``images/``), so a single
adapter serves them all and the raw-schema knowledge lives here, not in the runner.

    python scripts/download_datasets.py --only cord --limit 200
    python scripts/download_datasets.py --only doclaynet

Requires the 'datasets' extra (``pip install -e '.[datasets]'``) and network — hence
this runs on the WS, not a laptop. Each handler is isolated: one dataset failing
never aborts the others, and a re-run skips a prepared set unless ``--force``.

License note (verify at fetch time; per the repo license-gate discipline, NC /
research-only sets are for INTERNAL EVAL only — never redistributed / shipped):
  * DocLayNet — CDLA-Permissive-1.0 (layout regions ≈ title-block localization)
  * CORD      — CC BY 4.0 (receipt KV ≈ title-block field extraction)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench.config import load_config  # noqa: E402


def _require_load_dataset() -> Callable[..., Any]:
    try:
        from datasets import load_dataset
    except ImportError as exc:  # actionable, isolated failure
        raise RuntimeError(
            "the 'datasets' extra is required for downloads: "
            "pip install -e '.[datasets]'  (and run on a networked host / the WS)"
        ) from exc
    return load_dataset


def _write_prepared(out_dir: Path, meta: dict[str, Any],
                    records: Iterator[dict[str, Any]]) -> int:
    """Stream records into ``golden.jsonl`` (+ images/) and stamp ``dataset.json``.

    Each record: ``{sample_id, _image(PIL|None), golden, tier?, language?, metadata?}``."""
    images_dir = out_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    with (out_dir / "golden.jsonl").open("w", encoding="utf-8") as fh:
        for rec in records:
            sid = str(rec["sample_id"])
            image = rec.get("_image")
            image_name = None
            if image is not None:
                image_name = f"{sid}.png"
                try:
                    image.save(images_dir / image_name)
                except Exception as exc:  # noqa: BLE001
                    print(f"    [image save failed for {sid}: {exc}]", file=sys.stderr)
                    image_name = None
            fh.write(json.dumps({
                "sample_id": sid,
                "image": image_name,
                "golden": rec.get("golden"),
                "tier": rec.get("tier"),
                "language": rec.get("language") or meta.get("language"),
                "metadata": rec.get("metadata") or {},
            }, ensure_ascii=False) + "\n")
            n += 1
    (out_dir / "dataset.json").write_text(
        json.dumps({**meta, "count": n,
                    "prepared_at": datetime.now(timezone.utc).isoformat()},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return n


# ── per-dataset converters (raw HF schema → prepared records) ────────────────
def prep_cord(out_dir: Path, limit: int | None) -> dict[str, Any]:
    """CORD-v2 receipts → KV golden (gt_parse). Title-block field-extraction analog."""
    load = _require_load_dataset()
    ds = load("naver-clova-ix/cord-v2", split="test")

    def rows() -> Iterator[dict[str, Any]]:
        for i, ex in enumerate(ds):
            if limit and i >= limit:
                break
            gt = ex.get("ground_truth")
            golden = None
            if isinstance(gt, str):
                try:
                    golden = json.loads(gt).get("gt_parse")
                except json.JSONDecodeError:
                    golden = None
            yield {"sample_id": f"cord-{i:05d}", "_image": ex.get("image"),
                   "golden": golden, "tier": "test", "metadata": {}}

    meta = {"name": "cord", "golden_kind": "kv", "language": "en",
            "source": "naver-clova-ix/cord-v2", "license": "CC BY 4.0"}
    n = _write_prepared(out_dir, meta, rows())
    return {**meta, "count": n}


def prep_doclaynet(out_dir: Path, limit: int | None) -> dict[str, Any]:
    """DocLayNet → layout_boxes golden. Title-block / drawing-region localization.

    NOTE: DocLayNet's exact column names have varied across mirrors — this reads
    defensively; verify on the WS on first fetch and adjust the box extraction."""
    load = _require_load_dataset()
    ds = load("ds4sd/DocLayNet", split="test")

    def _boxes(ex: dict[str, Any]) -> list[dict[str, Any]]:
        objs = ex.get("objects") or ex.get("annotations") or {}
        bboxes = objs.get("bbox") or objs.get("bboxes") or []
        cats = objs.get("category_id") or objs.get("category") or []
        return [{"category": c, "bbox": b} for b, c in zip(bboxes, cats)]

    def rows() -> Iterator[dict[str, Any]]:
        for i, ex in enumerate(ds):
            if limit and i >= limit:
                break
            img = ex.get("image")
            golden = {"boxes": _boxes(ex),
                      "width": getattr(img, "width", None),
                      "height": getattr(img, "height", None)}
            yield {"sample_id": f"doclaynet-{i:05d}", "_image": img,
                   "golden": golden, "tier": ex.get("doc_category") or "test",
                   "metadata": {"doc_category": ex.get("doc_category")}}

    meta = {"name": "doclaynet", "golden_kind": "layout_boxes", "language": "en",
            "source": "ds4sd/DocLayNet", "license": "CDLA-Permissive-1.0"}
    n = _write_prepared(out_dir, meta, rows())
    return {**meta, "count": n}


_HANDLERS: dict[str, Callable[[Path, int | None], dict[str, Any]]] = {
    "cord": prep_cord,
    "doclaynet": prep_doclaynet,
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch + normalize public datasets into the 'prepared' layout.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--override", action="append", default=[])
    ap.add_argument("--only", default="", help=f"comma list (default: all handlers: {', '.join(_HANDLERS)})")
    ap.add_argument("--limit", type=int, default=None, help="cap samples per dataset (smoke)")
    ap.add_argument("--force", action="store_true", help="re-prepare even if already present")
    args = ap.parse_args(argv)

    cfg = load_config(args.config, *args.override)
    datasets_dir = cfg.path("paths.datasets_dir")
    wanted = ([k.strip() for k in args.only.split(",") if k.strip()]
              if args.only else list(_HANDLERS))

    ok, failed = [], []
    for name in wanted:
        if name not in _HANDLERS:
            print(f"skip unknown dataset '{name}' (known: {', '.join(_HANDLERS)})", file=sys.stderr)
            failed.append(name)
            continue
        out_dir = datasets_dir / name
        if (out_dir / "golden.jsonl").is_file() and not args.force:
            print(f"[ok] {name} already prepared ({out_dir}); --force to refresh")
            ok.append(name)
            continue
        print(f">> preparing {name} -> {out_dir} ...")
        try:
            info = _HANDLERS[name](out_dir, args.limit)
            print(f"[ok] {name}: {info['count']} samples ({info.get('license')})")
            ok.append(name)
        except Exception as exc:  # noqa: BLE001 — one dataset failing must not abort the rest
            print(f"[FAIL] {name} failed: {exc}", file=sys.stderr)
            failed.append(name)

    print(f"done: {len(ok)} ok, {len(failed)} failed {failed or ''}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
