#!/usr/bin/env python3
"""Build golden-label STUBS for the customer corpus (R-2).

Picks a tier-stratified, deterministic sample of drawings from a run work dir and
writes one editable golden stub per drawing, pre-filled with the CURRENT pipeline
extraction — correcting a mostly-right form is several times faster than
transcribing a drawing from scratch, and the diff between stub and verified golden
is itself a measurement (the real per-drawing edit distance).

The annotator: opens images/<id>.png beside ir-stub/<id>.json, fixes every value
to match the drawing (entities / dimensions / features / ops / eng), then sets
"_labeling.status": "verified". hitl_metrics golden mode scores only verified files.

Usage:
  python eval/make_label_stubs.py --work-dir <run work dir> \
      --out eval/corpus/customer-golden [--per-tier easy=11,standard=9,complex=5]
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

DEFAULT_QUOTA = {"easy": 11, "standard": 9, "complex": 5}

STUB_INSTRUCTIONS = (
    "Correct every value to match the DRAWING, not the extraction. Add missed "
    "holes/dims, delete phantoms, fix wrong numbers. Positions in mm from the "
    "plate's bottom-left corner. When a value is genuinely unreadable, write null "
    "and add its id to _labeling.unreadable. Then set _labeling.status='verified'."
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--per-tier", default="")
    args = ap.parse_args()

    quota = dict(DEFAULT_QUOTA)
    if args.per_tier:
        quota = {k: int(v) for k, v in (kv.split("=") for kv in args.per_tier.split(","))}

    report_file = next(iter(sorted(args.work_dir.glob("ai_test_report*.json"))), None)
    if report_file is None:
        raise SystemExit(f"no ai_test_report*.json under {args.work_dir}")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    rows = report.get("results", report if isinstance(report, list) else [])
    by_tier: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("tier") in quota:
            by_tier.setdefault(r["tier"], []).append(r)

    stub_dir = args.out / "ir-stub"
    img_dir = args.out / "images"
    stub_dir.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)

    manifest = []
    for tier, want in quota.items():
        picked = sorted(by_tier.get(tier, []), key=lambda r: str(r["id"]))[:want]
        if len(picked) < want:
            print(f"WARN: tier {tier} has only {len(picked)}/{want} candidates")
        for r in picked:
            sid = str(r["id"])
            job = args.work_dir / sid
            ir_file = job / "ir.json"
            if not ir_file.exists():
                print(f"WARN: {sid} has no ir.json — writing empty stub")
                ir = {"units": "mm", "view": "front", "entities": [], "dimensions": [],
                      "features": [], "ops": []}
            else:
                full = json.loads(ir_file.read_text(encoding="utf-8"))
                ir = {k: full.get(k) for k in ("units", "view", "entities", "dimensions",
                                               "features", "ops")}
            meta = {}
            if ir_file.exists():
                meta = (json.loads(ir_file.read_text(encoding="utf-8")).get("metadata") or {})
            stub = {
                **ir,
                "eng": {
                    "material": meta.get("material") or None,
                    "thickness_mm": meta.get("sheet_thickness_mm") or meta.get("thickness_mm") or None,
                    "quantity": meta.get("quantity") or None,
                    "tolerance": None,
                    "notes": None,
                },
                "_labeling": {
                    "status": "unverified",
                    "instructions": STUB_INSTRUCTIONS,
                    "unreadable": [],
                    "tier": tier,
                    "source_pdf": r.get("filename"),
                    "prefill_from": f"{report_file.name} ({r.get('vision_backend')})",
                },
            }
            (stub_dir / f"{sid}.json").write_text(
                json.dumps(stub, ensure_ascii=False, indent=2), encoding="utf-8")
            pages = sorted((job / "pages").glob("*.png")) if (job / "pages").exists() else []
            for i, page in enumerate(pages[:3], 1):
                shutil.copy2(page, img_dir / f"{sid}-p{i}.png")
            manifest.append({"id": sid, "tier": tier, "pages_copied": min(len(pages), 3)})

    (args.out / "manifest.json").write_text(
        json.dumps({"quota": quota, "samples": manifest}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"wrote {len(manifest)} stubs -> {args.out}")
    for tier in quota:
        print(f"  {tier}: {sum(1 for m in manifest if m['tier'] == tier)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
