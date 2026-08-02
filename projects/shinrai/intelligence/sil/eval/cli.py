"""CLI: sil-eval run --profile cpu|gpu_spark (P4-M9)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from sil.eval.runner import run_suite


def main(argv: Sequence[str] | None = None) -> int:
    # The score table prints Δ, and Windows' default console encoding is cp1252, which cannot
    # encode it. The harness therefore *finished the run, decided PASS, printed it* — and then
    # died with a UnicodeEncodeError while formatting the very next line, exiting non-zero on a
    # green result. A gate that reports failure for a green run is worse than one that is merely
    # unreadable, so the stream is widened rather than the character narrowed.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:  # pragma: no cover — absent only on exotic stream objects
            reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="sil-eval", description="SIL evaluation harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run_p = sub.add_parser("run", help="Run eval suite for a profile")
    run_p.add_argument(
        "--profile",
        default="cpu",
        choices=("cpu", "gpu_spark"),
        help="Eval profile (default: cpu)",
    )
    run_p.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report on stdout",
    )

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.cmd != "run":
        parser.error(f"unknown command: {args.cmd}")

    report = run_suite(args.profile)
    if args.json:
        payload = {
            "profile": report.profile,
            "ok": report.ok,
            "scores": report.scores,
            "baseline_delta": report.baseline_delta,
            "regressions": list(report.regressions),
            "free_form_still_blocked": report.free_form_still_blocked,
            "results": [
                {
                    "case_id": r.case_id,
                    "suite": r.suite,
                    "passed": r.passed,
                    "scores": r.scores,
                    "detail": r.detail,
                    "actual": r.actual,
                }
                for r in report.results
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report.ok else "FAIL"
        print(f"sil-eval [{report.profile}] {status}")
        for key, val in sorted(report.scores.items()):
            delta = report.baseline_delta.get(key, 0.0)
            print(f"  {key}: {val:.4f} (Δ {delta:+.4f})")
        if report.regressions:
            print("regressions:")
            for reg in report.regressions:
                print(f"  - {reg}")
        failed = [r for r in report.results if not r.passed]
        if failed:
            print("failed cases:")
            for r in failed:
                print(f"  - {r.case_id} [{r.suite}] {r.detail}")
        print(f"free_form_still_blocked={report.free_form_still_blocked}")

    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
