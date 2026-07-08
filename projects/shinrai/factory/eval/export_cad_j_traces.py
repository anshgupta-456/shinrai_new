#!/usr/bin/env python3
"""Export CAD-J counterfactual-reflection training records from eval reports.

Usage:
  uv run python export_cad_j_traces.py \\
    --report /mnt/e/ai/datasets/factory/complex-eval-20260708-1015/ai_test_report.json \\
    --out /mnt/e/ai/datasets/factory/cad-j-traces/complex-20260708.jsonl

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VISION = ROOT.parent / "vision"
KERNEL = ROOT.parent / "kernel"
for p in (KERNEL, VISION):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from cad_j_planner import (  # noqa: E402
    build_cad_j_output,
    build_cad_j_reflection,
    reflection_training_record,
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    report = json.loads(args.report.read_text(encoding="utf-8"))
    rows = report.get("results") or []
    args.out.parent.mkdir(parents=True, exist_ok=True)

    n = 0
    with args.out.open("w", encoding="utf-8") as fh:
        for row in rows:
            ir = row.get("ir") or {}
            if not isinstance(ir, dict):
                continue
            meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
            cad_j = meta.get("cad_j") if isinstance(meta.get("cad_j"), dict) else {}
            if cad_j.get("reflection"):
                reflection = cad_j["reflection"]
                output = cad_j.get("output")
            else:
                vr = meta.get("verify_report") if isinstance(meta.get("verify_report"), dict) else {}
                reflection = build_cad_j_reflection(
                    ocr_text=str(meta.get("ocr_text") or ""),
                    part_family=str(vr.get("part_family") or "unknown"),
                    ir_dict=ir,
                    verify_ok=vr.get("ok"),
                    confidence=float(vr.get("score") or 0),
                )
                output = build_cad_j_output(ir, verify_report=vr)
            rec = reflection_training_record(
                sample_id=str(row.get("id") or row.get("job_id") or n),
                source_path=str(row.get("filename") or ""),
                ocr_text=str(meta.get("ocr_text") or ""),
                reflection=reflection,
                ir_dict=ir if row.get("status") == "ready" else None,
                output=output,
                status=str(row.get("status") or "unknown"),
            )
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1

    print(f"wrote {n} records → {args.out}")


if __name__ == "__main__":
    main()
