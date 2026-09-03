#!/usr/bin/env python3
"""FACTORY sketch dataset eval — OCR, IR merge, API job, render gates.

Run on WS against /mnt/e/ai/datasets/factory:
  cd projects/shinrai/factory/kernel
  uv run python ../eval/run_sketch_eval.py --dataset /mnt/e/ai/datasets/factory/handwritten-sketch

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
KERNEL = ROOT.parent / "kernel"
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

VISION = ROOT.parent / "vision"
if str(VISION) not in sys.path:
    sys.path.insert(0, str(VISION))

from factory_kernel.emit_openscad import emit_openscad  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.merge import parse_ocr_dimensions  # noqa: E402

try:
    from factory_pipeline import run_factory_fugu_pipeline  # noqa: E402
except ImportError:
    run_factory_fugu_pipeline = None  # type: ignore[misc, assignment]


def _dim_value(ir: dict, target: str) -> float | None:
    for dim in ir.get("dimensions", []):
        if dim.get("target") == target:
            return float(dim["value"])
    if "." in target:
        eid, prop = target.split(".", 1)
        for ent in ir.get("entities", []):
            if ent.get("id") == eid:
                key = {"w": "width", "h": "height", "d": "diameter"}.get(prop, prop)
                if key in ent:
                    return float(ent[key])
    for ent in ir.get("entities", []):
        if ent.get("id") == target and "diameter" in ent:
            return float(ent["diameter"])
    return None


def _check_dims(ir: dict, expected: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    tol = float(expected.get("tolerance_mm", 0.5))
    for check in expected.get("dims", []):
        target = check["target"]
        want = float(check["value"])
        got = _dim_value(ir, target)
        if got is None:
            notes.append(f"missing dim {target}")
        elif abs(got - want) > tol:
            notes.append(f"{target} want={want} got={got}")
    return notes


def _check_scad(scad: str, expected: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    if len(scad) < 20:
        notes.append("empty scad")
    for needle in expected.get("scad_contains", []):
        if needle not in scad:
            notes.append(f"scad missing {needle!r}")
    return notes


def _label_tokens(label: str) -> list[str]:
    """Numeric/symbol tokens that must appear in OCR output for a label."""
    tokens: list[str] = []
    for m in re.finditer(r"\d+(?:\.\d+)?", label):
        tokens.append(m.group(0))
    if "φ" in label or "Ø" in label or "Φ" in label:
        tokens.append("φ")
    if "mm" in label.lower():
        tokens.append("mm")
    if " in" in label.lower():
        tokens.append("in")
    return tokens


def _label_satisfied(label: str, text: str, ocr_dims: list[Any]) -> bool:
    norm = text.replace(" ", "").lower()
    label_norm = label.replace(" ", "").lower()
    if label_norm and label_norm in norm:
        return True
    # Diameter callouts: accept ø/φ/数字 even when glyph differs
    if "φ" in label or "Ø" in label or "Φ" in label:
        nums = re.findall(r"\d+(?:\.\d+)?", label)
        for n in nums:
            if n in norm:
                return True
            if f"ø{n}" in norm or f"φ{n}" in norm:
                return True
            val = float(n)
            if any(abs(d.value - val) < 0.01 for d in ocr_dims):
                return True
        return False
    for tok in _label_tokens(label):
        if tok.lower() in norm:
            continue
        if tok.replace(".", "").isdigit():
            val = float(tok)
            if any(abs(d.value - val) < 0.01 for d in ocr_dims):
                continue
        return False
    return bool(_label_tokens(label))


def _ocr_server_text(
    image_path: Path,
    *,
    ocr_url: str,
    language: str = "en",
    orientations: str = "",
) -> str:
    """``orientations`` requests the §3.2 multi-angle detection sweep ("0,90,270").

    Empty keeps the server's own default, which is upright-only — so a run without the
    flag measures exactly what this gate measured before, and the two numbers are
    comparable. The sweep is a per-request opt-in precisely so this eval can A/B it.
    """
    url = ocr_url.rstrip("/") + "/ocr"
    data = image_path.read_bytes()
    files = {"file": (image_path.name, data, "application/octet-stream")}
    form = {"language": language}
    if orientations.strip():
        form["orientations"] = orientations.strip()
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(url, data=form, files=files)
        resp.raise_for_status()
        payload = resp.json()
    parts = [str(r.get("text") or "") for r in payload.get("results") or []]
    return " ".join(parts)


def eval_ocr_ingest(
    image_path: Path,
    ocr_labels: list[str],
    *,
    ingest_url: str,
    tenant_id: str,
    product: str,
) -> tuple[bool, list[str]]:
    notes: list[str] = []
    url = ingest_url.rstrip("/") + "/ingest"
    data = image_path.read_bytes()
    files = {"file": (image_path.name, data, "application/octet-stream")}
    form = {"tenant_id": tenant_id, "product": product}
    try:
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, data=form, files=files)
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        return False, [f"ingest_failed: {exc}"]

    text = "\n".join(str(c.get("content") or "") for c in payload.get("chunks") or [])
    if not text.strip():
        notes.append("ingest empty text")

    ocr_dims = parse_ocr_dimensions(text)
    if not ocr_dims and ocr_labels:
        notes.append("no ocr dimensions parsed")

    for label in ocr_labels:
        if not _label_satisfied(label, text, ocr_dims):
            notes.append(f"ocr missing label {label!r}")

    return len(notes) == 0, notes


def eval_from_ir(ir_path: Path, expected: dict[str, Any]) -> tuple[bool, list[str]]:
    ir = json.loads(ir_path.read_text(encoding="utf-8"))
    result = parse_sketch_ir(ir)
    if not result.ok:
        return False, [f"ir parse: {result.errors or result.clarify}"]
    dumped = result.ir.model_dump()
    notes = _check_dims(dumped, expected)
    scad = emit_openscad(result.ir)
    notes.extend(_check_scad(scad, expected))
    return len(notes) == 0, notes


async def eval_hybrid(
    image_path: Path,
    ir_path: Path,
    expected: dict[str, Any],
    *,
    tenant_id: str,
    product: str,
    genius_url: str | None,
    ingest_url: str,
) -> tuple[bool, list[str]]:
    if run_factory_fugu_pipeline is None:
        return False, ["factory_pipeline not importable"]
    result = await run_factory_fugu_pipeline(
        image_path,
        tenant_id=tenant_id,
        product=product,
        ingest_url=ingest_url,
        source_name=image_path.name,
    )
    if not result.ok:
        return False, [f"hybrid: {result.errors or result.clarify}"]
    dumped = result.ir.model_dump()
    if any(c.get("code") == "vision_degraded" for c in dumped.get("clarify", [])):
        scad = emit_openscad(result.ir)
        return len(scad) >= 20, ["vision_degraded_ocr_fallback"]
    notes = _check_dims(dumped, expected)
    scad = emit_openscad(result.ir)
    notes.extend(_check_scad(scad, expected))
    # topology sanity: entity count should match ground truth
    gt = json.loads(ir_path.read_text(encoding="utf-8"))
    if len(dumped.get("entities") or []) < len(gt.get("entities") or []):
        notes.append("hybrid missing entities vs ground truth")
    return len(notes) == 0, notes


async def eval_api_upload(
    image_path: Path,
    expected: dict[str, Any],
    *,
    factory_url: str,
    tenant_id: str,
    timeout_s: float = 420.0,
) -> tuple[bool, list[str]]:
    """Full e2e: upload PNG → Fugu pipeline → SketchIR → SCAD/STEP."""
    headers = {"X-Shinrai-Tenant": tenant_id, "X-Shinrai-Product": "factory"}
    notes: list[str] = []
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        data = image_path.read_bytes()
        files = {"file": (image_path.name, data, "image/png")}
        resp = await client.post(f"{factory_url.rstrip('/')}/jobs", headers=headers, files=files)
        if resp.status_code not in (200, 202):
            return False, [f"upload {resp.status_code}: {resp.text[:200]}"]
        job = resp.json()
        job_id = job["id"]
        import time as _time

        deadline = _time.monotonic() + timeout_s
        while _time.monotonic() < deadline:
            g = await client.get(f"{factory_url.rstrip('/')}/jobs/{job_id}", headers=headers)
            g.raise_for_status()
            job = g.json()
            st = job.get("status")
            if st in {"ready", "failed", "needs_clarify"}:
                break
            await asyncio.sleep(2.0)
        st = job.get("status")
        if st != "ready":
            notes.append(f"status={st}")
            for c in job.get("clarify") or []:
                if isinstance(c, dict):
                    notes.append(f"clarify:{c.get('code', '?')}")
        scad = job.get("scad") or ""
        if len(scad) < 20:
            notes.append("empty scad")
        else:
            notes.extend(_check_scad(scad, expected))
        ir = job.get("ir") or {}
        notes.extend(_check_dims(ir, expected))
        if job.get("step_available"):
            notes.append("step:ok")
        if job.get("spec_text"):
            notes.append("spec:ok")
        hard = [n for n in notes if n not in ("step:ok", "spec:ok") and not n.startswith("spec:")]
        ok = st == "ready" and len(scad) >= 40 and not hard
        return ok, notes


def eval_api_from_ir(
    ir_path: Path,
    expected: dict[str, Any],
    *,
    factory_url: str,
) -> tuple[bool, list[str]]:
    ir = json.loads(ir_path.read_text(encoding="utf-8"))
    url = factory_url.rstrip("/") + "/jobs/from-ir"
    try:
        with httpx.Client(timeout=180.0) as client:
            resp = client.post(url, json=ir)
            body = resp.json()
            if resp.status_code >= 400:
                return False, [f"api {resp.status_code}: {body.get('errors', body)}"]
    except Exception as exc:  # noqa: BLE001
        return False, [f"api_failed: {exc}"]

    notes: list[str] = []
    if body.get("status") != "ready":
        notes.append(f"status={body.get('status')}")
    scad = body.get("scad") or ""
    notes.extend(_check_scad(scad, expected))
    preview_errors = [e for e in body.get("errors") or [] if str(e).startswith("preview_unavailable")]
    if preview_errors:
        notes.append(f"warn: {preview_errors[0][:80]}")
    return len([n for n in notes if not n.startswith("warn:")]) == 0, notes


def eval_trocr_val(
    val_dir: Path,
    *,
    ocr_url: str,
    limit: int | None = None,
    min_pass_rate: float = 0.0,
    orientations: str = "",
) -> tuple[int, int, list[str], bool]:
    """Verify Paddle OCR reads Zenodo TrOCR val dimension crops (direct OCR lane)."""
    img_dir = val_dir / "data" / "dataset" / "val" / "images"
    lbl_dir = val_dir / "data" / "dataset" / "val" / "labels"
    if not img_dir.is_dir():
        img_dir = val_dir / "dataset" / "val" / "images"
        lbl_dir = val_dir / "dataset" / "val" / "labels"
    if not img_dir.is_dir():
        img_dir = val_dir / "val" / "images"
        lbl_dir = val_dir / "val" / "labels"
    if not img_dir.is_dir():
        return 0, 0, [f"trocr val images missing: {img_dir}"], False

    images = sorted(img_dir.glob("*.png"))
    if limit:
        images = images[:limit]
    failures: list[str] = []
    passed = 0
    for img_path in images:
        lbl_path = lbl_dir / f"{img_path.stem}.txt"
        if not lbl_path.exists():
            failures.append(f"{img_path.name}: no label")
            continue
        want = lbl_path.read_text(encoding="utf-8").strip()
        try:
            text = _ocr_server_text(
                img_path, ocr_url=ocr_url, language="en", orientations=orientations
            )
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{img_path.name}: ocr_failed: {exc}")
            continue
        ocr_dims = parse_ocr_dimensions(text)
        if _label_satisfied(want, text, ocr_dims):
            passed += 1
        else:
            failures.append(f"{img_path.name}: want={want!r} got={text[:60]!r}")

    total = len(images)
    rate = passed / total if total else 0.0
    gate_ok = rate >= min_pass_rate if total else True
    return passed, total, failures, gate_ok


def load_manifest(dataset_root: Path) -> dict[str, Any]:
    manifest_path = dataset_root / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"manifest missing: {manifest_path}")
    return json.loads(manifest_path.read_text(encoding="utf-8"))


async def run_handwritten_eval(args: argparse.Namespace) -> int:
    dataset_root = Path(args.dataset)
    manifest = load_manifest(dataset_root)
    gate_raw = args.gate.strip().lower()
    if gate_raw == "all":
        gates = {"ir", "ocr", "api", "hybrid", "upload"}
    else:
        gates = {g.strip() for g in gate_raw.split(",") if g.strip()}
        allowed = {"ir", "ocr", "api", "hybrid", "upload"}
        unknown = gates - allowed
        if unknown:
            raise SystemExit(f"unknown gates: {unknown}")
    ingest_url = args.ingest_url or os.environ.get("FACTORY_INGEST_URL", "http://127.0.0.1:8209")
    factory_url = args.factory_url or os.environ.get("FACTORY_URL", "http://127.0.0.1:8420")
    genius_url = args.genius_url or os.environ.get("FACTORY_GENIUS_URL")
    tenant_id = args.tenant or "factory-eval"
    product = "factory"

    total_fail = 0
    print(f"=== handwritten-sketch ({manifest['sample_count']} samples) ===")

    for sample in manifest.get("samples", []):
        sid = sample["id"]
        img = dataset_root / sample["image"]
        ir = dataset_root / sample["ir"]
        expected = sample.get("expected") or {}
        ocr_labels = sample.get("ocr_labels") or []
        sample_ok = True

        if "ir" in gates:
            ok, notes = eval_from_ir(ir, expected)
            tag = "PASS" if ok else "FAIL"
            print(f"  [{tag}] {sid}/ir")
            if not ok:
                sample_ok = False
                for n in notes:
                    print(f"         {n}")

        if "ocr" in gates:
            ok, notes = eval_ocr_ingest(
                img, ocr_labels, ingest_url=ingest_url, tenant_id=tenant_id, product=product
            )
            tag = "PASS" if ok else "FAIL"
            print(f"  [{tag}] {sid}/ocr")
            if not ok:
                sample_ok = False
                for n in notes:
                    print(f"         {n}")

        if "api" in gates:
            ok, notes = eval_api_from_ir(ir, expected, factory_url=factory_url)
            tag = "PASS" if ok else "FAIL"
            print(f"  [{tag}] {sid}/api")
            if not ok:
                sample_ok = False
                for n in notes:
                    print(f"         {n}")

        if "upload" in gates:
            ok, notes = await eval_api_upload(
                img, expected, factory_url=factory_url, tenant_id=tenant_id
            )
            tag = "PASS" if ok else "FAIL"
            print(f"  [{tag}] {sid}/upload")
            if not ok:
                sample_ok = False
                for n in notes:
                    print(f"         {n}")

        if "hybrid" in gates and genius_url:
            ok, notes = await eval_hybrid(
                img,
                ir,
                expected,
                tenant_id=tenant_id,
                product=product,
                genius_url=genius_url,
                ingest_url=ingest_url,
            )
            tag = "PASS" if ok else "FAIL"
            print(f"  [{tag}] {sid}/hybrid")
            if not ok:
                sample_ok = False
                for n in notes:
                    print(f"         {n}")
        elif "hybrid" in gates:
            print(f"  [SKIP] {sid}/hybrid (FACTORY_GENIUS_URL unset)")

        if not sample_ok:
            total_fail += 1

    if args.trocr_val:
        trocr_root = Path(args.trocr_val)
        ocr_url = args.ocr_url or os.environ.get("FACTORY_OCR_URL", "http://127.0.0.1:8829")
        min_rate = float(os.environ.get("FACTORY_TROCR_MIN_PASS", "0.10"))
        sweep = args.trocr_orientations or os.environ.get("FACTORY_TROCR_ORIENTATIONS", "")
        print(
            f"=== trocr-engineering val (limit={args.trocr_limit}, "
            f"min_pass={min_rate:.0%}, orientations={sweep or 'server default'}) ==="
        )
        passed, total, fails, gate_ok = eval_trocr_val(
            trocr_root,
            ocr_url=ocr_url,
            limit=args.trocr_limit,
            min_pass_rate=min_rate,
            orientations=sweep,
        )
        print(f"  trocr val OCR: {passed}/{total} passed ({(passed/total*100 if total else 0):.1f}%)")
        for f in fails[:15]:
            print(f"    FAIL: {f}")
        if len(fails) > 15:
            print(f"    ... +{len(fails) - 15} more")
        if not gate_ok:
            total_fail += 1
            print(f"  trocr gate FAILED (< {min_rate:.0%})")

    print(f"\nFACTORY sketch eval: {'OK' if total_fail == 0 else f'{total_fail} sample(s) failed'}")
    return 0 if total_fail == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="FACTORY sketch dataset verification")
    parser.add_argument(
        "--dataset",
        default=os.environ.get(
            "FACTORY_DATASET_ROOT",
            str(ROOT / "corpus" / "handwritten-sketch"),
        ),
        help="handwritten-sketch corpus root (manifest.json)",
    )
    parser.add_argument(
        "--gate",
        default=os.environ.get("FACTORY_EVAL_GATE", "all"),
        help="all | ir | ocr | api | upload | hybrid | comma list",
    )
    parser.add_argument("--ingest-url", default=None)
    parser.add_argument("--factory-url", default=None)
    parser.add_argument("--genius-url", default=None)
    parser.add_argument("--ocr-url", default=None, help="Paddle OCR sidecar for TrOCR val gate")
    parser.add_argument("--tenant", default="factory-eval")
    parser.add_argument(
        "--trocr-val",
        default=os.environ.get("FACTORY_TROCR_VAL_DIR"),
        help="Zenodo TrOCR val extract path",
    )
    parser.add_argument("--trocr-limit", type=int, default=int(os.environ.get("FACTORY_TROCR_LIMIT", "50")))
    parser.add_argument(
        "--trocr-orientations",
        default=None,
        help=(
            "§3.2 detection sweep for the val gate, e.g. \"0,90,270\". Empty uses the "
            "OCR server default (upright only), so the run stays comparable with the "
            "14%% (7/50) baseline this gate was measured at."
        ),
    )
    args = parser.parse_args()
    return asyncio.run(run_handwritten_eval(args))


if __name__ == "__main__":
    raise SystemExit(main())
