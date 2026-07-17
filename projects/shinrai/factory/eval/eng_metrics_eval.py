"""Phase-4 engineering-metrics eval: score MATERIAL, TOLERANCE, and HANDWRITTEN-INTENT
extraction — the non-geometric understanding a drawing carries — not just geometry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs the EUD (single-pass, or multi-pass via FACTORY_EUD_MULTIPASS=1) image-only over a
corpus built by gen_eng_corpus.py, and compares to the recorded `eng` ground truth.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CORPUS = Path(os.environ["FACTORY_ENG_CORPUS"]) if os.environ.get("FACTORY_ENG_CORPUS") \
    else HERE / "corpus" / "eng"
sys.path.insert(0, str(HERE.parent / "vision"))
from extract_eud import extract_eud  # noqa: E402
from extract_eud_multipass import extract_eud_multipass, factory_eud_multipass_enabled  # noqa: E402

_OCR_URL = os.environ.get("FACTORY_ENG_OCR_URL")  # e.g. http://127.0.0.1:8209 → feed OCR


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "")).lower()


def _all_text(eud) -> str:
    """Every place the EUD might carry non-geometric text."""
    bits = [eud.material or ""]
    if eud.title_block:
        bits.append(eud.title_block.material or "")
    bits += [a.raw for a in eud.annotations]
    bits += [n.raw for n in eud.handwritten_notes]
    bits += list(eud.manufacturing_notes or [])
    bits += [d.raw for d in eud.dimensions]
    return _norm(" ".join(bits))


def score(eud, gt: dict) -> dict:
    text = _all_text(eud)
    material = _norm(gt["material"]) in text or _norm(gt["material"]) in _norm(eud.material or "")
    tol = str(gt["tolerance"]) in text.replace("±", "") or f"±{gt['tolerance']}" in _norm(
        " ".join([a.raw for a in eud.annotations] + list(eud.manufacturing_notes or [])))
    # intent: a handwritten note whose operation matches, or whose raw carries the phrase
    op = gt["handwritten"].get("operation")
    raw_key = _norm(gt["handwritten"]["raw"])[:10]
    intent = any(
        (n.operation or "").lower() == op or raw_key in _norm(n.raw)
        for n in eud.handwritten_notes
    )
    return {"material": material, "tolerance": tol, "intent": intent}


async def main() -> None:
    stems = sorted(p.stem for p in (CORPUS / "ir").glob("*.json"))
    if not stems:
        print(f"No corpus at {CORPUS} — run gen_eng_corpus.py first.")
        return
    understand = extract_eud_multipass if factory_eud_multipass_enabled() else extract_eud
    from eng_annotations import enrich_eud_from_ocr  # always enrich (deterministic, TRUST-safe)
    import httpx

    def paddle_ocr(img: Path) -> str:
        """Direct PaddleOCR (:8829) — reads more (incl. handwriting) than the ingest lane."""
        r = httpx.post(f"{_OCR_URL.rstrip('/')}/ocr",
                       files={"file": (img.name, img.read_bytes(), "application/octet-stream")},
                       data={"language": "en"}, timeout=60)
        r.raise_for_status()
        return " ".join(str(x.get("text") or "") for x in r.json().get("results") or [])

    facets = {"material": [0, 0], "tolerance": [0, 0], "intent": [0, 0]}
    mode = f"{'multipass' if understand is extract_eud_multipass else 'single'}{'+OCR' if _OCR_URL else ''}"
    print(f"{'drawing':<10} material tolerance intent  (mode={mode})")
    for stem in stems:
        gt = json.loads((CORPUS / "ir" / f"{stem}.json").read_text(encoding="utf-8"))["eng"]
        img = CORPUS / "images" / f"{stem}.png"
        ocr_md = ""
        if _OCR_URL:
            try:
                ocr_md = paddle_ocr(img)
            except Exception as exc:  # noqa: BLE001
                print(f"    [ocr failed {stem}: {exc}]", file=sys.stderr)
        eud = await understand(img, ocr_markdown=ocr_md)
        enrich_eud_from_ocr(eud, ocr_md)  # belt-and-suspenders: runs even if the VLM path early-returned
        s = score(eud, gt)
        for k, v in s.items():
            facets[k][1] += 1
            facets[k][0] += 1 if v else 0
        print(f"{stem:<10} {'✓' if s['material'] else '✗':^8} {'✓' if s['tolerance'] else '✗':^9} {'✓' if s['intent'] else '✗':^6}")
        print(f"           mat={eud.material!r} notes={[n.raw for n in eud.handwritten_notes][:2]}", file=sys.stderr)
    print("-" * 40)
    for k in ("material", "tolerance", "intent"):
        p, a = facets[k]
        print(f"{k:<12}: {p}/{a} = {p/a*100:.0f}%")


if __name__ == "__main__":
    asyncio.run(main())
