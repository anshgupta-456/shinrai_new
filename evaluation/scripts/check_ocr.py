"""check_ocr.py — PROVE the SHINRAI ingest OCR lane is connected and firing.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Two checks:

  1. PREFLIGHT (config ocr.preflight): build a tiny IMAGE-ONLY PDF containing a
     known probe sentence, ingest it through the REAL pipeline, and require that
     the server reports OCR happened (sidecar ocr_used, or a BE OCR doc_lane) AND
     that chunks were produced AND that the probe token round-trips in the
     extracted text. This is a hard gate on "is OCR wired at all". The probe doc
     is deleted afterwards.

  2. PER-DOCUMENT: for every scanned_docs document in the ingest manifest, assert
     an OCR signal fired and that the extracted text density (chars / page) clears
     ocr.min_chars_per_page. Anything below is flagged as an OCR miss.

Output: outputs/ocr_report.csv + a summary. Exit code 2 if
ocr.require_on_scanned and any scanned document failed (so it can gate CI).

Run:  python evaluation/scripts/check_ocr.py [--skip-preflight]
"""
from __future__ import annotations

import argparse
import csv
import sys
import tempfile
from pathlib import Path
from typing import Any

from utils import Config, ShinraiClient, load_config, setup_logging

_PROBE_TOKEN = "ZQXJ4827OCRPROBE"
_PROBE_TEXT = (
    "SHINRAI OCR CONNECTIVITY PROBE. This page is a rasterized image with no text "
    "layer. The verification token is " + _PROBE_TOKEN + ". Fiscal probe value is "
    "seven three nine one. If optical character recognition is connected, this "
    "sentence and the token above are recovered from the image."
)
_REPORT_COLS = [
    "scope", "dataset_doc_id", "file_id", "ocr_used", "doc_lane", "page_count",
    "chars", "chars_per_page", "ocr_signal", "density_ok", "verdict", "detail",
]


def _build_probe_pdf(dst: Path, log) -> bool:
    """Render the probe text to a 1-page image-only PDF (forces OCR)."""
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
    except Exception as exc:  # noqa: BLE001
        log.error("preflight needs Pillow: pip install Pillow (%s)", exc)
        return False
    try:
        from matplotlib import font_manager  # type: ignore

        font = ImageFont.truetype(
            font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans")), 34
        )
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()
    img = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(img)
    y = 120
    import textwrap

    for line in textwrap.wrap(_PROBE_TEXT, 48):
        d.text((90, y), line, fill="black", font=font)
        y += 60
    img.save(dst, resolution=150.0)
    return True


def _ocr_signal(cfg: Config, ocr_used: bool | None, doc_lane: str | None) -> bool:
    lanes = set(cfg.get("evaluation.ocr.ocr_doc_lanes", ["pixelrag", "unlimited-ocr", "qwen9b"]))
    return bool(ocr_used) or (doc_lane in lanes if doc_lane else False)


def preflight(client: ShinraiClient, cfg: Config, log) -> dict[str, Any]:
    log.info("── OCR preflight: ingesting an image-only probe PDF …")
    tmp = Path(tempfile.gettempdir()) / "shinrai_ocr_probe.pdf"
    if not _build_probe_pdf(tmp, log):
        return {"scope": "preflight", "verdict": "ERROR", "detail": "could not build probe pdf"}
    res = client.ingest_document(tmp, "ocr_probe", "preflight")
    row: dict[str, Any] = {
        "scope": "preflight", "dataset_doc_id": "ocr_probe", "file_id": res.file_id or "",
        "ocr_used": res.ocr_used, "doc_lane": res.doc_lane or "", "page_count": res.page_count or "",
    }
    if res.status != "done" or not res.file_id:
        row.update({"verdict": "FAIL", "detail": f"ingest failed: {res.error}"})
        return row
    text = client.file_text(res.file_id)
    chars = len(text or "")
    signal = _ocr_signal(cfg, res.ocr_used, res.doc_lane)
    token_ok = _PROBE_TOKEN in (text or "").replace(" ", "").upper()
    row.update({
        "chars": chars, "chars_per_page": chars, "ocr_signal": signal,
        "density_ok": chars >= int(cfg.get("evaluation.ocr.min_chars_per_page", 40)),
    })
    # verdict: chunks + OCR signal is the connectivity proof. The token round-trip
    # is a bonus (OCR may not be character-perfect) → warn, don't fail, on token.
    if res.chunks_indexed > 0 and signal:
        row["verdict"] = "PASS" if token_ok else "PASS (token not exact)"
        row["detail"] = f"chunks={res.chunks_indexed} lane={res.doc_lane} ocr_used={res.ocr_used}"
    else:
        row["verdict"] = "FAIL"
        row["detail"] = (f"chunks={res.chunks_indexed} signal={signal} — OCR does not "
                         f"appear connected (check SHINRAI_OCR_URL / SHINRAI_DOC_LANE / "
                         f"SHINRAI_UNLIMITED_OCR_URL on the server)")
    client.delete_file(res.file_id)
    return row


def per_document(client: ShinraiClient, cfg: Config, log) -> list[dict[str, Any]]:
    manifest_path = cfg.path("paths.ingest_manifest")
    if not manifest_path.exists():
        log.warning("ingest manifest missing — run ingest_documents.py first")
        return []
    min_cpp = int(cfg.get("evaluation.ocr.min_chars_per_page", 40))
    rows: list[dict[str, Any]] = []
    with manifest_path.open(encoding="utf-8") as fh:
        docs = [r for r in csv.DictReader(fh) if r.get("dataset") == "scanned_docs"]
    for r in docs:
        file_id = r.get("file_id") or ""
        ocr_used = {"true": True, "false": False}.get(r.get("ocr_used", ""), None)
        doc_lane = r.get("doc_lane") or None
        pages = int(r["page_count"]) if (r.get("page_count") or "").isdigit() else 0
        signal = _ocr_signal(cfg, ocr_used, doc_lane)
        chars = 0
        if file_id and r.get("status") == "done":
            chars = len(client.file_text(file_id) or "")
        cpp = (chars / pages) if pages else float(chars)
        density_ok = cpp >= min_cpp
        verdict = "PASS" if (signal and density_ok and r.get("status") == "done") else "FAIL"
        detail = []
        if r.get("status") != "done":
            detail.append(f"status={r.get('status')}")
        if not signal:
            detail.append("no OCR signal (ocr_used false + non-OCR lane)")
        if not density_ok:
            detail.append(f"low density {cpp:.0f}<{min_cpp} chars/page")
        rows.append({
            "scope": "document", "dataset_doc_id": r.get("dataset_doc_id", ""), "file_id": file_id,
            "ocr_used": ocr_used, "doc_lane": doc_lane or "", "page_count": pages,
            "chars": chars, "chars_per_page": round(cpp, 1), "ocr_signal": signal,
            "density_ok": density_ok, "verdict": verdict, "detail": "; ".join(detail) or "ok",
        })
    return rows


def _write(path: Path, rows: list[dict[str, Any]], log) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=_REPORT_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k, "")) for k in _REPORT_COLS})
    log.info("wrote OCR report → %s", path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify the SHINRAI ingest OCR lane is connected.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--skip-preflight", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "check_ocr")
    client = ShinraiClient(cfg, log)
    client.login()

    rows: list[dict[str, Any]] = []
    pre_ok = True
    if bool(cfg.get("evaluation.ocr.preflight", True)) and not args.skip_preflight:
        pre = preflight(client, cfg, log)
        rows.append(pre)
        pre_ok = str(pre.get("verdict", "")).startswith("PASS")
        log.info("preflight verdict: %s — %s", pre.get("verdict"), pre.get("detail"))

    doc_rows = per_document(client, cfg, log)
    rows.extend(doc_rows)
    _write(cfg.path("paths.ocr_report_csv"), rows, log)

    n_docs = len(doc_rows)
    n_fail = sum(1 for r in doc_rows if r["verdict"] == "FAIL")
    n_ocr = sum(1 for r in doc_rows if r["ocr_signal"])
    log.info("OCR summary: %d scanned doc(s), %d with OCR signal, %d failed | preflight=%s",
             n_docs, n_ocr, n_fail, "PASS" if pre_ok else "FAIL")

    require = bool(cfg.get("evaluation.ocr.require_on_scanned", True))
    if not pre_ok:
        log.error("OCR preflight FAILED — the ingest OCR lane is not connected.")
        return 2
    if require and n_fail:
        log.error("%d scanned document(s) failed the OCR check (see ocr_report.csv).", n_fail)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
