"""capability_report — aggregate dual-path results into the Capability Heatmap.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008 §5/§7. Turns per-drawing observations into the artifact that makes
the engineering roadmap write itself:

    Capability                       Overall            easy  std  cplx
    Feature Recognition · chamfer    61% [48–73%] n=42   🟢    🟡   🔴

    # every job that has run
    python eval/capability_report.py <jobs_root>

    # one difficulty slice, or a stage
    python eval/capability_report.py <jobs_root> --stage feature_recognition

    # what to label next — the grey cells
    python eval/capability_report.py <jobs_root> --grey

    # machine-readable
    python eval/capability_report.py <jobs_root> --json

**Grey means "not enough evidence to judge", not "bad".** A red cell backed by three
drawings would misdirect the roadmap this exists to produce, so cells below
``MIN_SAMPLES`` are never coloured.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_KERNEL = Path(__file__).resolve().parents[1] / "kernel"
if str(_KERNEL) not in sys.path:
    sys.path.insert(0, str(_KERNEL))

from factory_kernel.capability import (  # noqa: E402
    BAND_GLYPH,
    MIN_SAMPLES,
    CapabilitySample,
    RunKey,
    build_report,
    heatmap_rows,
)
from factory_kernel.dual_path import load as load_dual_path  # noqa: E402

DIFFS = ("easy", "standard", "complex")


def collect(jobs_root: Path) -> tuple[list[CapabilitySample], RunKey, int, int]:
    """Every capability sample across every job that ran the dual path."""
    samples: list[CapabilitySample] = []
    run = RunKey()
    jobs = skipped = 0
    for path in sorted(jobs_root.glob("*/trace/dual_path.json")):
        result = load_dual_path(path.parent.parent)
        if result is None:
            continue
        jobs += 1
        if not result.ran:
            skipped += 1
            continue
        run = result.run
        samples.extend(result.samples)
    return samples, run, jobs, skipped


def print_heatmap(report, *, stage: str | None) -> None:
    rows = heatmap_rows(report, difficulties=DIFFS)
    if stage:
        rows = [r for r in rows if r["stage"] == stage]
    if not rows:
        print("no capability cells — no drawing has produced a scored observation yet")
        return

    width = max(len(f"{r['stage']} · {r['concept']}") for r in rows) + 2
    print(f"{'CAPABILITY':<{width}}{'OVERALL':<24}{'EASY':<7}{'STD':<7}{'CPLX':<7}")
    print("-" * (width + 45))
    for r in rows:
        name = f"{r['stage']} · {r['concept']}"
        cells = "".join(
            f"{BAND_GLYPH[r[d]]}({r[f'{d}_n']})".ljust(7) for d in DIFFS
        )
        print(f"{name:<{width}}{r['overall']:<24}{cells}")


def print_grey(report) -> None:
    grey = report.grey()
    if not report.cells:
        # Empty is NOT satisfied. Reporting "all capabilities have enough samples"
        # when none exist would read as success where nothing was measured at all.
        print("no capability cells at all — nothing has been measured yet.")
        print("every drawing was skipped (no OCR text) or produced no scored observation.")
        return
    if not grey:
        print(f"every capability has at least {MIN_SAMPLES} scored samples")
        return
    print(f"INSUFFICIENT EVIDENCE — {len(grey)} capabilities under n={MIN_SAMPLES}")
    print("(this is the labeling worklist: grey tells you what to gather next)\n")
    print(f"{'CAPABILITY':<52}{'SCORED':<9}{'EXCLUDED':<10}WHY EXCLUDED")
    print("-" * 100)
    for c in sorted(grey, key=lambda x: (-x.excluded, x.concept)):
        why = ", ".join(f"{k}×{v}" for k, v in sorted(c.exclusions.items())) or "—"
        print(f"{c.stage.value + ' · ' + c.concept:<52}{c.n:<9}{c.excluded:<10}{why}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Capability heatmap from dual-path results")
    ap.add_argument("jobs_root", type=Path, help="directory containing job dirs")
    ap.add_argument("--stage", help="restrict to one stage id")
    ap.add_argument("--grey", action="store_true", help="show only insufficient-evidence cells")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    if not args.jobs_root.is_dir():
        sys.exit(f"not a directory: {args.jobs_root}")

    samples, run, jobs, skipped = collect(args.jobs_root)
    report = build_report(samples, run=run, difficulties=DIFFS)

    if args.json:
        print(json.dumps({
            "run": run.model_dump(mode="json"),
            "drawings": report.drawings,
            "min_samples": MIN_SAMPLES,
            "heatmap": heatmap_rows(report, difficulties=DIFFS),
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"jobs with dual-path results : {jobs}  ({skipped} skipped — no drawing text)")
    print(f"drawings contributing samples: {report.drawings}")
    print(f"vocab {run.vocab_version} · corpus {run.corpus_version} · "
          f"reader {run.expected_source} · measuring {run.against.upper()}")
    if run.against == "expected":
        print("NOTE: measuring AGREEMENT between two independent readings, not correctness.")
        print("      Golden labels are required before these become accuracy numbers.")
    print()

    if args.grey:
        print_grey(report)
    else:
        print_heatmap(report, stage=args.stage)
        grey = report.grey()
        if grey:
            print(f"\n⬜ {len(grey)} capability(ies) below n={MIN_SAMPLES} — run --grey for the worklist")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
