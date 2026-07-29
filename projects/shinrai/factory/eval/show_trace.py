"""show_trace — inspect what each pipeline stage received, understood and produced.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The Engineering Trace (ADR-0007) records every stage's I/O. This is the terminal
view of it — the same data the debug page renders, readable without the stack up.

    # the ladder: one line per stage, what it produced, how the IR changed
    python eval/show_trace.py <job_dir>

    # everything one stage received, understood and emitted
    python eval/show_trace.py <job_dir> --stage feature_recognition

    # the declared contract vs what actually landed on the bus
    python eval/show_trace.py <job_dir> --io

    # per-stage Engineering IR deltas (IR_v1 → IR_v2 → …)
    python eval/show_trace.py <job_dir> --diff

    # newest trace under a jobs root, when you don't know the job id
    python eval/show_trace.py <jobs_root> --latest

Reads only ``trace/trace.json`` + ``trace/ir/*.json``; never contacts a service.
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

try:
    from factory_kernel.stage_graph import STAGE_SPECS
    from factory_kernel.trace import StageId
    _SPECS: dict[str, Any] = {s.value: STAGE_SPECS[s] for s in STAGE_SPECS}
except Exception:  # noqa: BLE001 — the viewer must work on a bare checkout
    _SPECS = {}

GLYPH = {"pass": "✓", "degraded": "⚠", "fail": "✕", "skipped": "○", "blocked": "⊘"}


def _fmt_ms(ms: float) -> str:
    if ms < 1000:
        return f"{ms:.0f}ms"
    if ms < 60_000:
        return f"{ms / 1000:.1f}s"
    return f"{int(ms // 60_000)}m{round((ms % 60_000) / 1000)}s"


def _short(value: Any, width: int = 88) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _resolve(target: Path, latest: bool) -> Path:
    """Accept a trace.json, a job dir, or a jobs root (with --latest)."""
    if target.is_file():
        return target
    direct = target / "trace" / "trace.json"
    if direct.is_file() and not latest:
        return direct
    candidates = sorted(
        target.rglob("trace/trace.json"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    if not candidates:
        sys.exit(f"no trace.json under {target}")
    return candidates[0]


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# ── views ─────────────────────────────────────────────────────────────────────

def view_ladder(trace: dict[str, Any]) -> None:
    """One line per stage: status, confidence, timing, and WHAT IT PRODUCED."""
    print(f"{'':2}{'STAGE':<26}{'STATUS':<10}{'CONF':<7}{'TIME':<8}{'IR':<10}PRODUCED")
    print("-" * 118)
    for st in trace.get("stages") or []:
        name = st["stage"]
        conf = f"{st['confidence']:.2f}" if st.get("confidence") is not None else "—"
        ir = f"IR_v{st['ir_version_after']}" if st.get("ir_version_after") else "—"
        delta = st.get("ir_delta") or {}
        if delta:
            d = f" {len(delta.get('added') or [])}+/{len(delta.get('removed') or [])}-"
            ir += d
        produced = ", ".join((st.get("output") or {}).get("summary", {}).keys()) or "—"
        spec = _SPECS.get(name)
        if spec is not None:
            produced = ", ".join(spec.produces) or "—"
        attempt = f"#{st['attempt']}" if st.get("attempt", 1) > 1 else ""
        print(
            f"{GLYPH.get(st['status'], '?'):<2}{name + attempt:<26}{st['status']:<10}"
            f"{conf:<7}{_fmt_ms(st.get('duration_ms', 0)):<8}{ir:<10}{_short(produced, 46)}"
        )

    versions = trace.get("ir_versions") or []
    if versions:
        print(f"\nENGINEERING IR: {len(versions)} version(s)")
        for v in versions:
            print(f"  IR_v{v['version']:<3} produced by {v['stage']:<26} sha {v['sha256'][:10]}")
    else:
        print("\nENGINEERING IR: no versions — no stage produced geometry on this run")

    report = trace.get("report") or {}
    if report:
        print()
        if report.get("earliest_root_cause"):
            print(f"ROOT CAUSE  {report['earliest_root_cause']}")
        elif report.get("blocked_by_infrastructure"):
            print(f"BLOCKED BY INFRASTRUCTURE  {report['blocked_by_infrastructure']}")
        print(f"  {_short(report.get('overall_en', ''), 110)}")


def view_io(trace: dict[str, Any]) -> None:
    """Declared contract vs what actually landed — the per-stage output question."""
    for st in trace.get("stages") or []:
        name = st["stage"]
        spec = _SPECS.get(name)
        print(f"\n{GLYPH.get(st['status'], '?')} {name}  [{st['status']}]")
        if spec is not None:
            print(f"   declared requires : {', '.join(spec.requires) or '—'}")
            print(f"   declared produces : {', '.join(spec.produces) or '—'}")
        inp = (st.get("input") or {}).get("summary") or {}
        out = (st.get("output") or {}).get("summary") or {}
        print(f"   received          : {_short(inp) if inp else '—'}")
        print(f"   emitted           : {_short(out) if out else '—'}")
        if st.get("ir_version_after"):
            print(f"   engineering IR    : IR_v{st['ir_version_after']}")


def view_stage(trace: dict[str, Any], stage: str) -> None:
    """Everything one stage recorded — the deep dive."""
    entries = [s for s in (trace.get("stages") or []) if s["stage"] == stage]
    if not entries:
        have = sorted({s["stage"] for s in (trace.get("stages") or [])})
        sys.exit(f"stage {stage!r} not in this trace. present: {', '.join(have)}")

    for st in entries:
        print("=" * 86)
        print(f"{st['stage']}  attempt {st['attempt']}  [{st['status']}]  "
              f"{_fmt_ms(st.get('duration_ms', 0))}")
        print("=" * 86)
        if st.get("confidence") is not None:
            print(f"confidence {st['confidence']:.2f}")
            print(f"  basis: {st.get('confidence_basis') or '(none recorded)'}")

        for label, block in (("RECEIVED", st.get("input")), ("EMITTED", st.get("output"))):
            block = block or {}
            print(f"\n{label}")
            if block.get("refs"):
                print(f"  refs: {', '.join(block['refs'])}")
            for k, v in (block.get("summary") or {}).items():
                print(f"  {k}: {_short(v)}")

        if st.get("understanding"):
            print("\nUNDERSTOOD")
            for k, v in st["understanding"].items():
                print(f"  {k}: {_short(v)}")

        for label, key, fields in (
            ("REASONING", "reasoning", ("kind", "text_en")),
            ("ASSUMPTIONS", "assumptions", ("code", "statement_en", "impact")),
            ("UNCERTAINTIES", "uncertainties", ("code", "statement_en", "resolution")),
            ("WARNINGS", "warnings", ("severity", "code", "message_en")),
            ("EVIDENCE", "evidence", ("kind", "text", "ref")),
        ):
            items = st.get(key) or []
            if not items:
                continue
            print(f"\n{label}")
            for it in items:
                print("  " + _short(" · ".join(str(it.get(f, "")) for f in fields if it.get(f))))

        if st.get("model"):
            m = st["model"]
            print(f"\nMODEL  backend={m.get('backend') or '—'} model={m.get('model_id') or '—'} "
                  f"prompt={m.get('prompt_version') or '—'}")
        if st.get("error"):
            print(f"\nERROR  {st['error']}")

        delta = st.get("ir_delta")
        if delta:
            print(f"\nIR DELTA  IR_v{st.get('ir_version_before') or '-'} → IR_v{st['ir_version_after']}")
            _print_delta(delta)


def _print_delta(delta: dict[str, Any]) -> None:
    for ref in delta.get("added") or []:
        print(f"  + {ref['key']:<28}{ref.get('type', '')}")
    for ref in delta.get("removed") or []:
        print(f"  - {ref['key']:<28}{ref.get('type', '')}")
    for ch in delta.get("modified") or []:
        path = f"{ch.get('key') or 'ir'}.{ch['path']}"
        print(f"  ~ {path:<28}{_short(ch.get('before'), 22)} → {_short(ch.get('after'), 22)}")
    if not any(delta.get(k) for k in ("added", "removed", "modified")):
        print("  (no change)")


def view_compare(trace: dict[str, Any], job_dir: Path) -> None:
    """Tier-1 dual-path comparison (ADR-0008): read the drawing independently, then
    diff that reading against what the pipeline produced.

    Measures AGREEMENT, not correctness — the golden corpus is still unverified.
    """
    try:
        from factory_kernel.comparator import compare, divergence_table
        from factory_kernel.reasoner import read_drawing
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"comparator unavailable: {exc}")

    ir, ocr = _final_ir_and_ocr(trace, job_dir)
    if not ocr.strip():
        print("no OCR text on this job — the independent reader has nothing to read.")
        print("(ingest was unavailable when this job ran; comparison needs drawing text)")
        return

    expected = read_drawing(ocr_text=ocr, page_count=_page_count(trace))
    result = compare(expected, ir)

    print(f"INDEPENDENT READING  ({expected.source}, vocab {expected.vocab_version})")
    print(f"  part family : {expected.part_family}")
    print(f"  process     : {expected.manufacturing_process}")
    print(f"  intent      : {_short(expected.intent_en, 90)}")
    print("  claims      :")
    for c in expected.claims:
        mark = "cited" if c.evidenced else "hypothesis"
        cnt = f" ×{c.count}" if c.count is not None else ""
        print(f"     {c.key:<22}{cnt:<6}{c.confidence:.2f}  [{mark}]  {_short(c.basis, 46)}")

    cov = result.coverage
    print(f"\nCOVERAGE (vs {cov.against})  {cov.summary()}")
    if cov.missed_concepts:
        print(f"  missed       : {', '.join(cov.missed_concepts)}")
    if cov.over_captured:
        print(f"  over-captured: {', '.join(cov.over_captured)}")

    rows = divergence_table(result)
    print(f"\nDIVERGENCES  {len(rows)}")
    if rows:
        print(f"  {'SEVERITY':<10}{'KIND':<16}{'CONCEPT':<24}{'OWNING STAGE':<26}DETAIL")
        print("  " + "-" * 104)
        for r in rows:
            detail = f"expected {r['expected']} / actual {r['actual']}"
            print(f"  {r['severity']:<10}{r['kind']:<16}{r['concept']:<24}"
                  f"{r['owner']:<26}{_short(detail, 32)}")
    owner = result.earliest_owner()
    print(f"\nEARLIEST DIVERGENCE OWNER: {owner.value if owner else 'none — the two readings agree'}")
    if result.diverged:
        print("→ Level 2 (Reviewer) would run to ask WHY.")
    else:
        print("→ No actionable divergence; the Reviewer is skipped.")


def _page_count(trace: dict[str, Any]) -> int:
    for st in trace.get("stages") or []:
        if st["stage"] == "drawing_understanding":
            return int(st.get("understanding", {}).get("pages_expected") or 1)
    return 1


def _final_ir_and_ocr(trace: dict[str, Any], job_dir: Path) -> tuple[dict[str, Any], str]:
    """Final Engineering IR + the drawing text, from the trace or the job's ir.json."""
    ir: dict[str, Any] = {}
    versions = trace.get("ir_versions") or []
    if versions:
        blob = job_dir / "trace" / "ir" / f"{versions[-1]['sha256']}.json"
        if blob.is_file():
            ir = json.loads(blob.read_text(encoding="utf-8"))
    if not ir:
        fallback = job_dir / "ir.json"
        if fallback.is_file():
            ir = json.loads(fallback.read_text(encoding="utf-8"))

    ocr = str((ir.get("metadata") or {}).get("ocr_text") or "")
    if not ocr:
        for st in trace.get("stages") or []:
            u = st.get("understanding") or {}
            if st["stage"] == "drawing_understanding" and u.get("ocr_chars"):
                break
    return ir, ocr


def view_diff(trace: dict[str, Any]) -> None:
    """Every IR revision in order — where geometry entered, changed or was lost."""
    any_delta = False
    for st in trace.get("stages") or []:
        delta = st.get("ir_delta")
        if not delta:
            continue
        any_delta = True
        print(f"\n{st['stage']}  IR_v{st.get('ir_version_before') or '-'} → "
              f"IR_v{st['ir_version_after']}")
        _print_delta(delta)
    if not any_delta:
        print("no IR deltas recorded — no stage produced or modified geometry on this run")


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect per-stage output in an Engineering Trace")
    ap.add_argument("target", type=Path, help="job dir, jobs root, or a trace.json")
    ap.add_argument("--stage", help="deep dive on one stage id")
    ap.add_argument("--io", action="store_true", help="declared contract vs actual per stage")
    ap.add_argument("--diff", action="store_true", help="per-stage Engineering IR deltas")
    ap.add_argument("--compare", action="store_true",
                    help="Tier-1 dual-path comparison: independent reading vs the pipeline IR")
    ap.add_argument("--latest", action="store_true", help="newest trace under the target")
    ap.add_argument("--json", action="store_true", help="dump the raw trace")
    args = ap.parse_args()

    path = _resolve(args.target, args.latest)
    trace = _load(path)

    if args.json:
        print(json.dumps(trace, ensure_ascii=False, indent=2))
        return 0

    print(f"job {trace.get('job_id')}   trace {trace.get('trace_id', '')[:12]}   {path}")
    if trace.get("pipeline_sha"):
        print(f"pipeline {trace['pipeline_sha']}")
    print()

    if args.stage:
        view_stage(trace, args.stage)
    elif args.io:
        view_io(trace)
    elif args.compare:
        view_compare(trace, path.parent.parent)
    elif args.diff:
        view_diff(trace)
    else:
        view_ladder(trace)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
