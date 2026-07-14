# DEPRECATED: superseded by SHINRAI Benchmark Suite v2
# (projects/shinrai/factory/benchmark/ -- see docs/MIGRATION.md). v2's geometry_prf
# metric imports this module's score_geometry; prefer `ops/ws-factory-bench-v2.sh`.
"""FACTORY official benchmark — the reproducible, production-oriented eval framework.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Evaluates one or more vision models under IDENTICAL conditions (same prompts, drawings,
OCR, metrics) across the FULL production pipeline, and reports:
  * per-feature precision / recall / F1 (Phase 7)
  * pipeline outcomes: ready / clarify / wrong_cad / verify_fail (Phase 2)
  * Pipeline A skip rate, OCR contribution (Phase 2)
  * results split by difficulty tier (Phase 6)

TRUST is preserved end-to-end: the model only produces the EUD; SketchIR/verify/CAD are
unchanged; numbers still come from OCR. Writes per-model JSON + a comparison markdown.

Run (each model is loaded separately — the server holds one VLM at a time):
  FACTORY_GENIUS_URL=... FACTORY_VISION_BACKEND=gemma \
  uv --project api run python eval/factory_bench.py \
     --corpus <geom_dir> --eng-corpus <eng_dir> \
     --models gemma3:12b,qwen2.5vl:7b --mode full --ocr-url http://127.0.0.1:8209 \
     --eng-ocr-url http://127.0.0.1:8829 --out <report_dir>
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "vision"))
import bench_metrics as bm  # noqa: E402


def _load_golden(ir_dir: Path, stem: str) -> dict:
    return json.loads((ir_dir / f"{stem}.json").read_text(encoding="utf-8"))


def _tier_of(stem: str, golden: dict) -> str:
    """Difficulty tier — from an explicit label, else inferred from feature count."""
    t = (golden.get("meta") or {}).get("tier") or golden.get("tier")
    if t:
        return str(t)
    holes = sum(1 for f in golden.get("features") or [] if (f.get("kind") or "") == "hole")
    if holes >= 4:
        return "complex"
    if holes >= 1:
        return "standard"
    return "easy"


async def bench_model_geometry(model, corpus, mode, ocr_url):
    """Run the pipeline for one model over the geometry corpus; return per-drawing rows."""
    from factory_pipeline import run_factory_fugu_pipeline
    from extract_eud import extract_sketch_ir_via_eud
    os.environ["FACTORY_VISION_MODEL"] = model
    ir_dir, img_dir = corpus / "ir", corpus / "images"
    rows = []
    for gp in sorted(ir_dir.glob("*.json")):
        stem = gp.stem
        img = next((img_dir / f"{stem}{e}" for e in (".png", ".jpg") if (img_dir / f"{stem}{e}").is_file()), None)
        if img is None:
            continue
        golden = _load_golden(ir_dir, stem)
        try:
            if mode == "full":
                res = await run_factory_fugu_pipeline(img, tenant_id="bench", product="factory", ingest_url=ocr_url)
            else:
                res = await extract_sketch_ir_via_eud(img, ocr_markdown="")
        except Exception as exc:  # noqa: BLE001
            print(f"    [{model} {stem} pipeline error: {exc}]", file=sys.stderr)
            res = None
        pred_ir = res.ir.model_dump() if (res is not None and res.ir is not None) else {}
        geo = bm.score_geometry(golden, pred_ir)
        outcome = bm.pipeline_outcome(res, golden) if res is not None else bm.Outcome("verify_fail")
        rows.append({"stem": stem, "tier": _tier_of(stem, golden), "geo": geo, "outcome": outcome})
        print(f"  {model} {stem}: {outcome.label}", file=sys.stderr)
    return rows


async def bench_model_engineering(model, eng_corpus, eng_ocr_url):
    """Engineering layer (material/tolerance/intent) — needs the EUD + direct OCR."""
    import httpx
    from extract_eud import extract_eud
    from extract_eud_multipass import extract_eud_multipass, factory_eud_multipass_enabled
    from eng_annotations import enrich_eud_from_ocr
    os.environ["FACTORY_VISION_MODEL"] = model
    understand = extract_eud_multipass if factory_eud_multipass_enabled() else extract_eud
    ir_dir, img_dir = eng_corpus / "ir", eng_corpus / "images"

    def paddle(img):
        r = httpx.post(f"{eng_ocr_url.rstrip('/')}/ocr",
                       files={"file": (img.name, img.read_bytes(), "application/octet-stream")},
                       data={"language": "en"}, timeout=60)
        r.raise_for_status()
        return " ".join(str(x.get("text") or "") for x in r.json().get("results") or [])

    rows = []
    for gp in sorted(ir_dir.glob("*.json")):
        stem = gp.stem
        img = img_dir / f"{stem}.png"
        eng_gt = json.loads(gp.read_text(encoding="utf-8")).get("eng") or {}
        if not img.is_file() or not eng_gt:
            continue
        ocr = ""
        try:
            ocr = paddle(img)
        except Exception:  # noqa: BLE001
            pass
        eud = await understand(img, ocr_markdown=ocr)
        enrich_eud_from_ocr(eud, ocr)
        rows.append({"stem": stem, "eng": bm.score_engineering(eng_gt, eud)})
    return rows


def _fmt_rate(rows, label):
    n = len(rows) or 1
    return sum(1 for r in rows if r["outcome"].label == label) / n


def summarize(model, geo_rows, eng_rows):
    per_geo = [r["geo"] for r in geo_rows]
    agg = bm.aggregate(per_geo + [r["eng"] for r in eng_rows])
    n = len(geo_rows) or 1
    outcomes = {k: _fmt_rate(geo_rows, k) for k in ("ready", "clarify", "wrong_cad", "verify_fail")}
    pa_rate = sum(1 for r in geo_rows if r["outcome"].pipeline_a) / n
    tiers = {}
    for r in geo_rows:
        tiers.setdefault(r["tier"], []).append(r)
    tier_ready = {t: _fmt_rate(rs, "ready") for t, rs in tiers.items()}
    return {
        "model": model,
        "n_geometry": len(geo_rows), "n_engineering": len(eng_rows),
        "features": {f: {"precision": c.precision, "recall": c.recall, "f1": c.f1,
                         "tp": c.tp, "fp": c.fp, "fn": c.fn} for f, c in agg.items()},
        "macro_f1": (sum(c.f1 for c in agg.values()) / len(agg)) if agg else 0.0,
        "outcomes": outcomes, "pipeline_a_skip_rate": pa_rate, "ready_by_tier": tier_ready,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--eng-corpus")
    ap.add_argument("--models", required=True, help="comma-separated ollama model tags")
    ap.add_argument("--mode", choices=["full", "vision"], default="full")
    ap.add_argument("--ocr-url", default="http://127.0.0.1:8209")
    ap.add_argument("--eng-ocr-url", default="http://127.0.0.1:8829")
    ap.add_argument("--out", default=str(HERE / "bench_out"))
    args = ap.parse_args()

    corpus = Path(args.corpus)
    eng_corpus = Path(args.eng_corpus) if args.eng_corpus else None
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    reports = []
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        print(f"=== benchmarking {model} ===", file=sys.stderr)
        geo_rows = asyncio.run(bench_model_geometry(model, corpus, args.mode, args.ocr_url))
        eng_rows = asyncio.run(bench_model_engineering(model, eng_corpus, args.eng_ocr_url)) if eng_corpus else []
        rep = summarize(model, geo_rows, eng_rows)
        (out / f"{model.replace(':', '_').replace('/', '_')}.json").write_text(
            json.dumps(rep, indent=2), encoding="utf-8")
        reports.append(rep)

    # comparison markdown
    lines = ["# FACTORY model benchmark\n", f"corpus: {corpus.name} · mode: {args.mode}\n",
             "| model | macro-F1 | ready | clarify | wrong_cad | verify_fail | PipelineA-skip |",
             "|---|---|---|---|---|---|---|"]
    for r in reports:
        o = r["outcomes"]
        lines.append(f"| {r['model']} | {r['macro_f1']:.2f} | {o['ready']:.0%} | {o['clarify']:.0%} "
                     f"| {o['wrong_cad']:.0%} | {o['verify_fail']:.0%} | {r['pipeline_a_skip_rate']:.0%} |")
    lines.append("\n## Per-feature F1\n")
    feats = sorted({f for r in reports for f in r["features"]})
    lines.append("| feature | " + " | ".join(r["model"] for r in reports) + " |")
    lines.append("|---|" + "---|" * len(reports))
    for f in feats:
        cells = [f"{r['features'].get(f, {}).get('f1', float('nan')):.2f}" if f in r["features"] else "—" for r in reports]
        lines.append(f"| {f} | " + " | ".join(cells) + " |")
    (out / "comparison.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nreports → {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
