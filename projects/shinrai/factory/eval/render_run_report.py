#!/usr/bin/env python3
"""Render an AIテストデータ eval run into the MkDocs results page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Reads the `ai_test_report.json` files a run writes (one per tier, or a single
combined report) and regenerates the results section of
`docs/evaluation/ai-test-run.md` in place. Re-runnable while a run is still in
flight: whatever has landed so far is what gets rendered.

Usage:
  python3 render_run_report.py --work-dir D:/datasets/factory/eval-run-full \
      --out docs/evaluation/ai-test-run.md [--label "2026-07-20 qwen9b lane"]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

TIERS = ("easy", "standard", "complex")
# Release floors from ops/ws-factory-pixelrag-tier-eval.sh.
FLOORS = {"easy": 0.80, "standard": 0.60, "complex": 0.40}

BEGIN = "<!-- BEGIN GENERATED RESULTS -->"
END = "<!-- END GENERATED RESULTS -->"


def _load_reports(work_dir: Path) -> list[dict[str, Any]]:
    """Collect every ai_test_report.json under the work dir (tiered or flat)."""
    paths = sorted(work_dir.glob("**/ai_test_report.json"))
    out = []
    for p in paths:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            continue
    return out


def _results(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for rep in reports:
        for r in rep.get("results", []) or []:
            # Key on (tier, id): the corpus contains genuine same-name drawings in
            # different tiers, and keying on id alone silently drops them.
            # Later reports win: a re-run of the same sample supersedes the old row.
            seen[(str(r.get("tier")), str(r.get("id")))] = r
    return list(seen.values())


def _tier_rows(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for tier in TIERS:
        rs = [r for r in results if r.get("tier") == tier]
        if not rs:
            continue
        ready = sum(1 for r in rs if r.get("status") == "ready")
        clarify = sum(1 for r in rs if r.get("status") == "needs_clarify")
        verify_failed = sum(1 for r in rs if r.get("status") == "verify_failed")
        failed = sum(1 for r in rs if r.get("status") == "failed")
        false_ready = sum(
            1 for r in rs if (r.get("geometry_honesty") or {}).get("false_ready")
        )
        scores = [float(r.get("verify_score") or 0.0) for r in rs]
        elapsed = [float(r.get("elapsed_s") or 0.0) for r in rs]
        rows[tier] = {
            "total": len(rs),
            "ready": ready,
            "clarify": clarify,
            "verify_failed": verify_failed,
            "failed": failed,
            "false_ready": false_ready,
            "ready_rate": ready / len(rs) if rs else 0.0,
            "avg_verify": sum(scores) / len(scores) if scores else 0.0,
            "avg_elapsed": sum(elapsed) / len(elapsed) if elapsed else 0.0,
        }
    return rows


def _clarify_histogram(results: list[dict[str, Any]]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for r in results:
        for note in r.get("notes") or []:
            s = str(note)
            if s.startswith("clarify:"):
                code = s.split(":", 1)[1]
                counts[code] = counts.get(code, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def _fmt_pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def render(work_dir: Path, label: str, expected_total: int) -> str:
    reports = _load_reports(work_dir)
    results = _results(reports)
    rows = _tier_rows(results)
    done = len(results)

    L: list[str] = []
    L.append(BEGIN)
    L.append("")

    if not results:
        L.append("!!! warning \"No results yet\"")
        L.append(f"    No `ai_test_report.json` found under `{work_dir}`. The run has not")
        L.append("    written its first tier report yet — re-run this generator once it has.")
        L.append("")
        L.append(END)
        return "\n".join(L)

    pct = done / expected_total if expected_total else 0.0
    state = "complete" if done >= expected_total else f"in flight — {done}/{expected_total} samples ({_fmt_pct(pct)})"
    L.append(f"**Run:** {label} · **coverage:** {state}")
    L.append("")

    # ── tier table ──────────────────────────────────────────────────────────
    L.append("### Per-tier outcomes")
    L.append("")
    L.append("| Tier | Samples | Ready | Clarify | Verify-failed | Failed | Ready rate | Floor | Gate | Avg verify | Avg time |")
    L.append("|------|--------:|------:|--------:|--------------:|-------:|-----------:|------:|:----:|-----------:|---------:|")
    for tier in TIERS:
        r = rows.get(tier)
        if not r:
            L.append(f"| {tier} | — | — | — | — | — | — | {_fmt_pct(FLOORS[tier])} | ⏳ | — | — |")
            continue
        gate = "✅" if r["ready_rate"] >= FLOORS[tier] else "❌"
        L.append(
            f"| {tier} | {r['total']} | {r['ready']} | {r['clarify']} | {r['verify_failed']} | "
            f"{r['failed']} | {_fmt_pct(r['ready_rate'])} | {_fmt_pct(FLOORS[tier])} | {gate} | "
            f"{r['avg_verify']:.2f} | {r['avg_elapsed']:.0f}s |"
        )
    L.append("")

    total_ready = sum(r["ready"] for r in rows.values())
    total_false = sum(r["false_ready"] for r in rows.values())
    L.append(
        f"**Totals:** {total_ready}/{done} quote-ready · "
        f"**false-ready (wrong CAD claimed ready): {total_false}** "
        + ("✅ none" if total_false == 0 else "❌ release-blocking")
    )
    L.append("")

    # ── clarify histogram ───────────────────────────────────────────────────
    hist = _clarify_histogram(results)
    if hist:
        L.append("### Why samples stopped (clarify codes)")
        L.append("")
        L.append("| Clarify code | Count | Share of samples |")
        L.append("|--------------|------:|-----------------:|")
        for code, n in hist[:15]:
            L.append(f"| `{code}` | {n} | {_fmt_pct(n / done)} |")
        L.append("")

    # ── part families ───────────────────────────────────────────────────────
    fams: dict[str, int] = {}
    for r in results:
        fams[str(r.get("part_family") or "unknown")] = fams.get(str(r.get("part_family") or "unknown"), 0) + 1
    if fams:
        L.append("### Part families resolved")
        L.append("")
        L.append("| Part family | Samples |")
        L.append("|-------------|--------:|")
        for fam, n in sorted(fams.items(), key=lambda kv: (-kv[1], kv[0])):
            L.append(f"| `{fam}` | {n} |")
        L.append("")

    # ── doc-level extraction fill rate ──────────────────────────────────────
    filled = {
        "material": sum(1 for r in results if r.get("material")),
        "thickness_mm": sum(1 for r in results if r.get("thickness_mm") is not None),
        "part_name": sum(1 for r in results if r.get("part_name")),
        "doc_kind resolved": sum(1 for r in results if r.get("doc_kind") not in (None, "", "unknown")),
    }
    L.append("### Doc-level field extraction")
    L.append("")
    L.append("How often `document_context` populated each field from the OCR text.")
    L.append("")
    L.append("| Field | Populated | Fill rate |")
    L.append("|-------|----------:|----------:|")
    for k, n in filled.items():
        L.append(f"| {k} | {n}/{done} | {_fmt_pct(n / done)} |")
    L.append("")

    L.append(END)
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Render AIテストデータ eval run into MkDocs")
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="unlabelled run")
    ap.add_argument("--expected-total", type=int, default=69)
    args = ap.parse_args()

    block = render(args.work_dir.expanduser(), args.label, args.expected_total)
    page = args.out.expanduser()
    if not page.is_file():
        print(f"missing page: {page} — create it with the marker block first")
        return 1
    text = page.read_text(encoding="utf-8")
    if BEGIN not in text or END not in text:
        print(f"markers not found in {page}")
        return 1
    head, _, rest = text.partition(BEGIN)
    _, _, tail = rest.partition(END)
    page.write_text(head + block + tail, encoding="utf-8")
    print(f"updated {page}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
