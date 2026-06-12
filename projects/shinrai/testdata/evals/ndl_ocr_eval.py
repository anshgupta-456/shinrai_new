# /// script
# requires-python = ">=3.10"
# dependencies = ["requests", "pillow"]
# ///
"""ndl_ocr_eval.py — OCR quality on NDL pdmocrdataset-part1 (PDM, scanned JA books).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs each staged page image through the REAL ingest sidecar (/ingest — density
gate → PaddleOCR-jpn) and scores hypothesis text against the per-box ground
truth from the LINE-format annotations.

METRIC: order-insensitive char-bigram recall/precision/F1 (the ja_eval.py
methodology). Strict CER is ill-defined here: the corpus is 1870–1940 vertical
print and the annotation boxes carry no reading order, so any linearization of
the reference is arbitrary. Recorded as a STRESS baseline (classical vertical
JA is far from the modern-document tuning of PaddleOCR-jpn) — not a gate on
modern-doc quality.

Run ON the WS:  uv run testdata/evals/ndl_ocr_eval.py [--n 80] [--dataset DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests

INGEST_URL = "http://127.0.0.1:8209/ingest"
TENANT = "eval-ndl-0001"
PRODUCT = "corporate"

_WS = re.compile(r"\s+")


def normalize(s: str) -> str:
    return _WS.sub("", s)


def bigrams(s: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in range(len(s) - 1):
        b = s[i : i + 2]
        out[b] = out.get(b, 0) + 1
    return out


def bigram_prf(ref: str, hyp: str) -> tuple[float, float, float]:
    rb, hb = bigrams(ref), bigrams(hyp)
    if not rb or not hb:
        return 0.0, 0.0, 0.0
    overlap = sum(min(c, hb.get(b, 0)) for b, c in rb.items())
    recall = overlap / sum(rb.values())
    precision = overlap / sum(hb.values())
    f1 = 0.0 if recall + precision == 0 else 2 * recall * precision / (recall + precision)
    return recall, precision, f1


def reference_text(ann_path: Path) -> str:
    d = json.loads(ann_path.read_text(encoding="utf-8"))
    return normalize("".join(b.get("text", "") for b in d.get("boxes", [])))


GENIUS_URL = "http://127.0.0.1:8003/v1/chat/completions"

# response_format json_object is LOAD-BEARING (recorded 26B gotcha): with the
# genius's unlimited thinking, free-form synth calls deliberate in
# reasoning_content and leave content EMPTY — JSON mode makes it answer.
ASSIST_PROMPT = (
    "これはスキャンされた日本語の文書ページ（縦書きの古い印刷物）です。"
    "以下はOCRによる転記で、誤認識を含みます。画像を読み、見えている本文に忠実な"
    "修正済みの転記を JSON {\"corrected_text\": \"...\"} で出力してください。"
    "\n\nOCR転記:\n"
)


def vision_corrected(img_path: Path, ocr_text: str) -> str:
    """Page image + OCR text → the genius corrects TEXT ONLY (TRUST law: it
    never touches coordinates). Mirrors the planned BE assist lane exactly."""
    import base64
    import io

    from PIL import Image

    im = Image.open(img_path).convert("RGB")
    if max(im.size) > 2880:
        im.thumbnail((2880, 2880))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode()
    r = requests.post(
        GENIUS_URL,
        json={
            "model": "shinrai-genius",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                        {"type": "text", "text": ASSIST_PROMPT + ocr_text[:6000]},
                    ],
                }
            ],
            "max_tokens": 8192,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        },
        timeout=600,
    )
    r.raise_for_status()
    msg = (r.json().get("choices") or [{}])[0].get("message") or {}
    try:
        return normalize(str(json.loads(msg.get("content") or "{}").get("corrected_text") or ""))
    except (ValueError, AttributeError):
        return normalize(str(msg.get("content") or ""))


def ocr_hypothesis(img_path: Path) -> str:
    with img_path.open("rb") as fh:
        r = requests.post(
            INGEST_URL,
            data={"tenant_id": TENANT, "product": PRODUCT},
            files={"file": (img_path.name, fh, "image/jpeg")},
            timeout=300,
        )
    r.raise_for_status()
    payload = r.json()
    parts = [c.get("text") or c.get("content") or "" for c in payload.get("chunks", [])]
    parts += [reg.get("content", "") for reg in payload.get("regions", [])]
    return normalize("".join(parts))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="/mnt/e/ai/datasets/ndl-ocr-part1")
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--out", default="/home/dev/.shinrai/ndl-ocr-eval.json")
    ap.add_argument("--vision-assist", action="store_true",
                    help="paired eval: also score the genius-corrected text (the P9 OCR assist gate)")
    args = ap.parse_args()

    root = Path(args.dataset)
    imgs = sorted(root.rglob("*.jpg"))[: args.n]
    if not imgs:
        print("no images staged — run fetch-ndl-ocr.sh first", file=sys.stderr)
        return 2

    rows = []
    t0 = time.time()
    for i, img in enumerate(imgs, 1):
        ann = Path(str(img).replace("/img/", "/json/")).with_suffix(".json")
        if not ann.exists():
            print(f"[skip] no annotation for {img.name}")
            continue
        ref = reference_text(ann)
        if len(ref) < 4:
            print(f"[skip] empty reference {ann.name}")
            continue
        try:
            hyp = ocr_hypothesis(img)
        except Exception as exc:  # noqa: BLE001 — record the failure, keep measuring
            print(f"[fail] {img.name}: {exc}")
            rows.append({"image": img.name, "error": str(exc)})
            continue
        recall, precision, f1 = bigram_prf(ref, hyp)
        row = {
            "image": img.name,
            "ref_chars": len(ref),
            "hyp_chars": len(hyp),
            "bigram_recall": round(recall, 4),
            "bigram_precision": round(precision, 4),
            "bigram_f1": round(f1, 4),
        }
        if args.vision_assist:
            try:
                fixed = vision_corrected(img, hyp)
                ar, ap_, af = bigram_prf(ref, fixed)
                row.update(
                    assist_chars=len(fixed),
                    assist_recall=round(ar, 4),
                    assist_precision=round(ap_, 4),
                    assist_f1=round(af, 4),
                )
            except Exception as exc:  # noqa: BLE001 — paired row survives, assist marked failed
                row["assist_error"] = str(exc)[:200]
        rows.append(row)
        extra = f" | assist F1={row['assist_f1']:.3f}" if "assist_f1" in row else ""
        print(f"[{i}/{len(imgs)}] {img.name} R={recall:.3f} P={precision:.3f} F1={f1:.3f}{extra}")

    ok = [r for r in rows if "bigram_f1" in r]
    summary = {
        "corpus": "NDL pdmocrdataset-part1 (PDM, 1870-1940 vertical JA print — STRESS baseline)",
        "n_scored": len(ok),
        "n_failed": len(rows) - len(ok),
        "macro_bigram_recall": round(sum(r["bigram_recall"] for r in ok) / len(ok), 4) if ok else 0,
        "macro_bigram_precision": round(sum(r["bigram_precision"] for r in ok) / len(ok), 4) if ok else 0,
        "macro_bigram_f1": round(sum(r["bigram_f1"] for r in ok) / len(ok), 4) if ok else 0,
        "wall_s": round(time.time() - t0, 1),
        "rows": rows,
    }
    assisted = [r for r in ok if "assist_f1" in r]
    if assisted:
        summary["assist"] = {
            "n_paired": len(assisted),
            "n_assist_failed": len([r for r in ok if "assist_error" in r]),
            "macro_assist_recall": round(sum(r["assist_recall"] for r in assisted) / len(assisted), 4),
            "macro_assist_precision": round(sum(r["assist_precision"] for r in assisted) / len(assisted), 4),
            "macro_assist_f1": round(sum(r["assist_f1"] for r in assisted) / len(assisted), 4),
            "paired_baseline_f1": round(sum(r["bigram_f1"] for r in assisted) / len(assisted), 4),
            "f1_improved_pages": len([r for r in assisted if r["assist_f1"] > r["bigram_f1"]]),
        }
    Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
