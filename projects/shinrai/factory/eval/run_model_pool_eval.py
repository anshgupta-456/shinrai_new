#!/usr/bin/env python3
"""Run the sequential Factory model pool on the first complex corpus samples.

This is a model-layer gate: every model sees the same rendered pages and the
same SketchIR contract. The full ingest/QA/API gate remains a separate test.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
KERNEL = ROOT.parent / "kernel"
VISION = ROOT.parent / "vision"
for path in (KERNEL, VISION):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from factory_kernel.emit_openscad import emit_openscad  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.verify import verify_sketch_ir  # noqa: E402
from factory_model_policy import model_spec, model_pool_turns, normalize_model_key  # noqa: E402
from extract_sketch import (  # noqa: E402
    SYSTEM_PROMPT,
    USER_PROMPT,
    _extract_assistant_text,
    _normalize_vision_ir,
    _parse_json_content,
    _vision_content,
)


def render_pages(pdf: Path, out_dir: Path, max_pages: int) -> list[Path]:
    import pypdfium2 as pdfium  # type: ignore[import-untyped]

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(pdf.read_bytes())
    paths: list[Path] = []
    try:
        for index in range(min(len(doc), max_pages)):
            image = doc[index].render(scale=200 / 72).to_pil().convert("RGB")
            path = out_dir / f"page-{index + 1}.png"
            image.save(path, format="PNG")
            paths.append(path)
    finally:
        doc.close()
    return paths


async def call_model(
    pages: list[Path],
    *,
    backend: str,
    url: str,
    model: str,
    timeout_s: float,
) -> dict[str, Any]:
    content = _vision_content(USER_PROMPT, pages)
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 2048,
    }
    # Compact evidence extraction is the fast turn. Deep reasoning is reserved
    # for the 26B escalation turn and must never be required for JSON emission.
    if backend in {"gemma12b", "gemma26b"}:
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            response = await client.post(f"{url.rstrip('/')}/chat/completions", json=payload)
            response.raise_for_status()
            body = response.json()
        choice = (body.get("choices") or [{}])[0]
        text = _extract_assistant_text(choice.get("message") or {})
        data = _normalize_vision_ir(_parse_json_content(text))
        parsed = parse_sketch_ir(data)
        if parsed.ir is None:
            return {
                "model": backend,
                "ok": False,
                "status": "parse_failed",
                "elapsed_s": round(time.monotonic() - started, 2),
                "errors": parsed.errors,
            }
        report = verify_sketch_ir(parsed.ir, ocr_text="")
        scad_bytes = 0
        if parsed.ok:
            try:
                scad_bytes = len(emit_openscad(parsed.ir))
            except Exception as exc:  # noqa: BLE001
                return {
                    "model": backend,
                    "ok": False,
                    "status": "emit_failed",
                    "elapsed_s": round(time.monotonic() - started, 2),
                    "part_family": report.part_family,
                    "verify_score": report.score,
                    "errors": [str(exc)],
                }
        return {
            "model": backend,
            "ok": bool(parsed.ok and report.ok and scad_bytes >= 40),
            "status": "ready" if parsed.ok and report.ok else "needs_review",
            "elapsed_s": round(time.monotonic() - started, 2),
            "part_family": report.part_family,
            "verify_score": round(report.score, 3),
            "scad_bytes": scad_bytes,
            "entities": len(parsed.ir.entities),
            "features": len(parsed.ir.features),
            "ops": len(parsed.ir.ops),
            "clarify_codes": [item.code for item in parsed.ir.clarify],
            "errors": [issue.code for issue in report.issues if issue.severity == "error"],
        }
    except httpx.HTTPStatusError as exc:
        return {
            "model": backend,
            "ok": False,
            "status": "unavailable",
            "elapsed_s": round(time.monotonic() - started, 2),
            "errors": [f"http_{exc.response.status_code}"],
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "model": backend,
            "ok": False,
            "status": "unavailable",
            "elapsed_s": round(time.monotonic() - started, 2),
            "errors": [str(exc)[:300]],
        }


async def main_async(args: argparse.Namespace) -> int:
    dataset = args.dataset.expanduser().resolve()
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    samples = [sample for sample in manifest.get("samples", []) if sample.get("tier") == "complex"][: args.limit]
    backends = [normalize_model_key(item) for item in args.backends.split(",") if item.strip()]
    report: dict[str, Any] = {
        "dataset": str(dataset),
        "tier": "complex",
        "sample_count": len(samples),
        "requested_models": backends,
        "turn_order": model_pool_turns(page_count=2, complexity="complex", available=set(backends)),
        "results": [],
    }
    for sample in samples:
        pdf = dataset / str(sample.get("path") or "")
        if not pdf.is_file():
            report["results"].append({"id": sample.get("id"), "status": "missing_pdf"})
            continue
        pages = render_pages(pdf, args.work_dir / "pages" / str(sample["id"]), args.max_pages)
        for backend in backends:
            if backend not in {"gemma12b", "gemma26b", "supernova7b"}:
                row = {"model": backend, "status": "unsupported_backend", "ok": False}
            else:
                spec = model_spec(backend)
                row = await call_model(
                    pages,
                    backend=backend,
                    url=os.environ.get(spec.url_env, spec.default_url),
                    model=os.environ.get(spec.model_env, spec.default_model),
                    timeout_s=args.timeout,
                )
            report["results"].append({"id": sample["id"], "filename": sample["filename"], **row})
            print(f"[{backend}] {sample['filename'][:48]} -> {row.get('status')} {row.get('elapsed_s', 0)}s", flush=True)

    summaries: dict[str, Any] = {}
    for backend in backends:
        rows = [row for row in report["results"] if row.get("model") == backend]
        usable = [row for row in rows if row.get("status") != "unavailable"]
        summaries[backend] = {
            "total": len(rows),
            "available": len(usable),
            "ready": sum(1 for row in usable if row.get("ok")),
            "avg_latency_s": round(sum(float(row.get("elapsed_s") or 0) for row in usable) / len(usable), 2) if usable else None,
            "avg_verify_score": round(sum(float(row.get("verify_score") or 0) for row in usable) / len(usable), 3) if usable else None,
        }
    report["summary"] = summaries
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    print(f"wrote {args.output}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=Path("/tmp/factory-model-pool"))
    parser.add_argument("--output", type=Path, default=Path("/tmp/factory-model-pool/model_pool_report.json"))
    parser.add_argument("--backends", default="gemma12b,supernova7b,gemma26b")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--max-pages", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=600.0)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
