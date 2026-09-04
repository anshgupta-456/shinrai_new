"""Phase 0 in one command: the STL gate under N switch configs, and the verdicts read
from the RECORDS rather than the score.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

    python eval/phase0_ab.py --pairs <folder> [--jobs-dir <FACTORY_DATA_DIR>]

WHY. `CAD-ARCHITECTURE-PLAN-2026-09-05.md` §4 Phase 0: eight switches landed unmeasured,
and the score alone cannot say which of them mattered — 0/5 with crops on and 0/5 with
crops off is not "crops do nothing", it is five drawings whose blocker was elsewhere. The
records can say: every extraction attempt carries the grammar mode it was sent with and
where the answer departed from it; every Pipeline A IR carries how its extent was bound
and whether the page was vector; every capped job carries what was dropped. This runs the
gate once per config (the API must run with ``FACTORY_ALLOW_SWITCH_OVERRIDES=1``; the
config travels on the upload header and is stored on the job) and writes the per-switch
verdicts plus the IoU distribution ``MIN_VIEW_IOU`` is calibrated from.

Default configs: the four Phase-0 passes — crops × EUD.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

_EVAL = Path(__file__).resolve().parent
_KERNEL = _EVAL.parent / "kernel"
for _p in (_EVAL, _KERNEL):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

DEFAULT_CONFIGS: dict[str, dict[str, str]] = {
    "base": {},
    "crops": {"FACTORY_VIEW_CROPS": "1"},
    "eud": {"FACTORY_EUD": "1"},
    "crops+eud": {"FACTORY_VIEW_CROPS": "1", "FACTORY_EUD": "1"},
}

VLM_LANES = ("qwen9b", "one_shot_vlm", "eud", "gemma")


def parse_configs(spec: str | None) -> dict[str, dict[str, str]]:
    """``"base=;crops=FACTORY_VIEW_CROPS=1;both=FACTORY_VIEW_CROPS=1,FACTORY_EUD=1"``."""
    if not spec:
        return dict(DEFAULT_CONFIGS)
    out: dict[str, dict[str, str]] = {}
    for entry in spec.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        name, _, rest = entry.partition("=")
        mapping: dict[str, str] = {}
        for kv in rest.split(","):
            kv = kv.strip()
            if not kv:
                continue
            k, _, v = kv.partition("=")
            mapping[k.strip().upper()] = v.strip()
        out[name.strip()] = mapping
    return out


def switch_header(mapping: dict[str, str]) -> dict[str, str]:
    if not mapping:
        return {}
    return {"x-factory-switches": ",".join(f"{k}={v}" for k, v in sorted(mapping.items()))}


# ── reading one job ─────────────────────────────────────────────────────────


def grammar_verdict(events: list[dict[str, Any]]) -> str:
    """enforced · ignored · refused · not_sent, from the VLM attempts' records."""
    sent = [e for e in events if e.get("type") == "extraction" and e.get("lane") in VLM_LANES]
    if not sent:
        return "no_vlm_attempt"
    modes = {str(e.get("grammar") or "") for e in sent}
    if "json_object_fallback" in modes:
        return "refused"
    if "json_schema" in modes:
        violated = any(e.get("schema_violations") for e in sent if e.get("grammar") == "json_schema")
        return "ignored" if violated else "enforced"
    return "not_sent"


def summarize_row(row: dict[str, Any], record: dict[str, Any] | None, events: list[dict[str, Any]]) -> dict[str, Any]:
    record = record or {}
    ir = record.get("ir") if isinstance(record.get("ir"), dict) else {}
    meta = ir.get("metadata") if isinstance(ir.get("metadata"), dict) else {}
    verify = record.get("verify_report") if isinstance(record.get("verify_report"), dict) else (
        meta.get("verify_report") if isinstance(meta.get("verify_report"), dict) else {}
    )
    reproj = verify.get("reprojection") if isinstance(verify.get("reprojection"), dict) else None
    plate = next(
        (e for e in (ir.get("entities") or []) if isinstance(e, dict) and e.get("kind") == "rect"), None
    )
    attempts = [e for e in events if e.get("type") == "extraction"]
    cap = meta.get("feature_cap") if isinstance(meta.get("feature_cap"), dict) else None
    binding = meta.get("extent_binding") if isinstance(meta.get("extent_binding"), dict) else None
    pattern = meta.get("pattern_expansion") if isinstance(meta.get("pattern_expansion"), dict) else None
    vector = meta.get("vector_pdf") if isinstance(meta.get("vector_pdf"), dict) else None
    return {
        "drawing": row.get("drawing"),
        "verdict": row.get("verdict"),
        "detail": row.get("detail"),
        "job": row.get("job"),
        "ours_mm": row.get("ours_mm"),
        "truth_mm": row.get("truth_mm"),
        "clarify": row.get("clarify") or [],
        "plate": [plate.get("width"), plate.get("height")] if plate else None,
        "extent_sources": sorted({
            str(d.get("source")) for d in (ir.get("dimensions") or [])
            if isinstance(d, dict) and str(d.get("target") or "").startswith("plate")
        }),
        "reprojection_iou": reproj.get("min_iou") if reproj else None,
        "reprojection_ok": reproj.get("ok") if reproj else None,
        "grammar": grammar_verdict(events),
        "vlm_attempts": len([e for e in attempts if e.get("lane") in VLM_LANES]),
        "crops_seen": max((int(e.get("crops") or 0) for e in attempts), default=0),
        "cap": {k: cap.get(k) for k in ("holes_before", "holes_after", "expected_holes",
                                        "dropped_duplicates", "dropped_outside", "dropped_overrun")} if cap else None,
        "extent_binding": {
            "width": (binding.get("width") or {}).get("value") if binding else None,
            "height": (binding.get("height") or {}).get("value") if binding else None,
            "candidates": binding.get("candidates") if binding else None,
        } if binding else None,
        "pattern_expansion": pattern.get("notes") if pattern else None,
        "vector_pdf": bool(vector),
        "switches": record.get("switches"),
    }


# ── the report ──────────────────────────────────────────────────────────────


def build_report(results: dict[str, list[dict[str, Any]]], *, tol: float = 0.02) -> dict[str, Any]:
    """``results``: config name → summarised rows. Aggregates the per-switch verdicts."""
    configs: dict[str, Any] = {}
    grammar_counts: dict[str, int] = {}
    ious: list[dict[str, Any]] = []
    for name, rows in results.items():
        passed = sum(1 for r in rows if r.get("verdict") == "PASS")
        configs[name] = {"passed": passed, "total": len(rows), "rows": rows}
        for r in rows:
            grammar_counts[r.get("grammar", "?")] = grammar_counts.get(r.get("grammar", "?"), 0) + 1
            if isinstance(r.get("reprojection_iou"), (int, float)):
                ious.append({"config": name, "drawing": r["drawing"], "verdict": r["verdict"],
                             "iou": float(r["reprojection_iou"])})
    pass_ious = sorted(x["iou"] for x in ious if x["verdict"] == "PASS")
    fail_ious = sorted(x["iou"] for x in ious if x["verdict"] in ("FAIL", "NO-CAD", "SCORE-FAIL"))
    if pass_ious and fail_ious and min(pass_ious) > max(fail_ious):
        suggested = round((min(pass_ious) + max(fail_ious)) / 2, 3)
        separable = True
    else:
        suggested, separable = None, False

    crops_effect: list[dict[str, Any]] = []
    base_rows = {r["drawing"]: r for r in results.get("base", [])}
    for name, rows in results.items():
        if name == "base":
            continue
        for r in rows:
            b = base_rows.get(r["drawing"])
            if not b:
                continue
            crops_effect.append({
                "config": name, "drawing": r["drawing"],
                "verdict": f"{b.get('verdict')} -> {r.get('verdict')}",
                "iou": f"{b.get('reprojection_iou')} -> {r.get('reprojection_iou')}",
                "duplicates_dropped": (r.get("cap") or {}).get("dropped_duplicates"),
                "already_enumerated": any("already_enumerated" in n for n in (r.get("pattern_expansion") or [])),
            })
    return {
        "tolerance": tol,
        "configs": configs,
        "grammar": grammar_counts,
        "reprojection": {
            "n": len(ious),
            "pass_ious": pass_ious,
            "fail_ious": fail_ious,
            "separable": separable,
            "suggested_min_view_iou": suggested,
            "rows": ious,
        },
        "config_effect_vs_base": crops_effect,
    }


def render_markdown(report: dict[str, Any]) -> str:
    out = ["# Phase 0 — STL gate under switch configs", ""]
    for name, cfg in report["configs"].items():
        out.append(f"## {name} — {cfg['passed']}/{cfg['total']} PASS")
        out.append("")
        out.append("| drawing | verdict | plate | sources | IoU | grammar | crops | cap | binding | vector |")
        out.append("|---|---|---|---|---|---|---|---|---|---|")
        for r in cfg["rows"]:
            cap = r.get("cap") or {}
            cap_s = (
                f"{cap.get('holes_before')}→{cap.get('holes_after')} (sheet {cap.get('expected_holes')})"
                if cap else "—"
            )
            b = r.get("extent_binding") or {}
            b_s = f"w={b.get('width')} h={b.get('height')}" if b else "—"
            out.append(
                f"| {r.get('drawing')} | {r.get('verdict')} | {r.get('plate')} | "
                f"{','.join(r.get('extent_sources') or [])} | {r.get('reprojection_iou')} | "
                f"{r.get('grammar')} | {r.get('crops_seen')} | {cap_s} | {b_s} | {r.get('vector_pdf')} |"
            )
        out.append("")
    out.append("## Grammar (per job, VLM attempts)")
    out.append("")
    for k, v in sorted(report["grammar"].items()):
        out.append(f"- {k}: {v}")
    out.append("")
    rp = report["reprojection"]
    out.append(f"## Re-projection IoU (n={rp['n']})")
    out.append("")
    out.append(f"- PASS rows: {rp['pass_ious']}")
    out.append(f"- FAIL/NO-CAD rows: {rp['fail_ious']}")
    if rp["separable"]:
        out.append(f"- separable: **yes** — suggested MIN_VIEW_IOU {rp['suggested_min_view_iou']} (n={rp['n']}; do not flip to hard below n=10)")
    else:
        out.append("- separable: **no** at this n — keep the gate advisory, get more pairs")
    out.append("")
    if report["config_effect_vs_base"]:
        out.append("## Effect of each config vs base")
        out.append("")
        out.append("| config | drawing | verdict | IoU | duplicates dropped | pattern already enumerated |")
        out.append("|---|---|---|---|---|---|")
        for e in report["config_effect_vs_base"]:
            out.append(
                f"| {e['config']} | {e['drawing']} | {e['verdict']} | {e['iou']} | "
                f"{e['duplicates_dropped']} | {e['already_enumerated']} |"
            )
        out.append("")
    return "\n".join(out)


# ── running it ──────────────────────────────────────────────────────────────


def _read_events(jobs_dir: Path | None, job_id: str | None) -> list[dict[str, Any]]:
    if not jobs_dir or not job_id:
        return []
    try:
        from factory_kernel.trace_store import read_events

        return read_events(jobs_dir / job_id)
    except Exception:  # noqa: BLE001
        return []


def main(argv: list[str] | None = None) -> int:
    import httpx

    from run_stl_gate import find_pairs, run_one

    ap = argparse.ArgumentParser(description="STL gate under switch configs, verdicts from the records")
    ap.add_argument("--pairs", type=Path, required=True)
    ap.add_argument("--api", default="http://127.0.0.1:8420")
    ap.add_argument("--tenant", default="stl-gate")
    ap.add_argument("--jobs-dir", type=Path, default=Path(os.environ.get("FACTORY_DATA_DIR", "/tmp/factory-jobs")))
    ap.add_argument("--configs", default=None, help="name=K=V,K=V;name2=...  (default: the four Phase-0 passes)")
    ap.add_argument("--tol", type=float, default=0.02)
    ap.add_argument("--timeout", type=float, default=900.0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    pairs, unpaired = find_pairs(args.pairs)
    if not pairs:
        print(f"no pairs under {args.pairs}")
        return 2
    for p in unpaired:
        print(f"  UNPAIRED (skipped): {p.name}")
    configs = parse_configs(args.configs)
    out_root = args.out or (args.pairs / "_phase0_out")
    out_root.mkdir(parents=True, exist_ok=True)
    api = args.api.rstrip("/")

    results: dict[str, list[dict[str, Any]]] = {}
    with httpx.Client() as client:
        for name, mapping in configs.items():
            print(f"\n=== config {name}: {mapping or 'defaults'}")
            cfg_dir = out_root / name
            cfg_dir.mkdir(parents=True, exist_ok=True)
            rows: list[dict[str, Any]] = []
            for drawing, truth in pairs:
                row = run_one(
                    client, drawing, truth, api=api, tenant=args.tenant, tol=args.tol,
                    timeout_s=args.timeout, out_dir=cfg_dir, extra_headers=switch_header(mapping),
                )
                record = None
                if row.get("job"):
                    try:
                        record = client.get(
                            f"{api}/jobs/{row['job']}", headers={"x-shinrai-tenant": args.tenant}, timeout=60.0
                        ).json()
                    except Exception:  # noqa: BLE001
                        record = None
                summary = summarize_row(row, record, _read_events(args.jobs_dir, row.get("job")))
                rows.append(summary)
                print(
                    f"  {summary['verdict']:<9} {str(summary['drawing'])[:36]:<36} plate={summary['plate']} "
                    f"iou={summary['reprojection_iou']} grammar={summary['grammar']} crops={summary['crops_seen']}"
                )
            results[name] = rows

    report = build_report(results, tol=args.tol)
    (out_root / "phase0_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md = render_markdown(report)
    (out_root / "phase0_report.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    print(f"\nreport: {out_root / 'phase0_report.md'}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
