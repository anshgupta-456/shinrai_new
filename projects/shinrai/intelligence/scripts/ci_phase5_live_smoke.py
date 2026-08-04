#!/usr/bin/env python3
"""P5-M7 / P5-M8 live smoke — enterprise GPU / OCR evidence (optional).

Never claims C1 from null-probe filler. Writes a JSON evidence file that
``ci_phase5_exit_gate.py`` can load via SIL_PHASE5_LIVE_EVIDENCE_PATH.

Usage:
  export SIL_SPARK_BASE_URL=http://127.0.0.1:8900
  export SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse   # optional M8 (WS host :9011→:9010)
  # H200 bare bind may use :9010 — see ops/h200-unlimited-ocr-bringup.sh
  # optional: real PDF/PNG for Unlimited-OCR (else inline 1×1 PNG multipart)
  # export SIL_PRODUCT_OCR_FIXTURE=/path/to/fixture.png
  python scripts/ci_phase5_live_smoke.py --out /tmp/p5-live.json

Exit codes:
  0 — ran; evidence written (individual c* flags may be false/deferred)
  2 — misconfigured when --require is set
  1 — hard failure during required probes

C1–C2 with --require need resident genius+embed+rerank on a REMOTE engine
(not NullRunner / null-probe). See scripts/ci_phase5_h200_proper_close.sh.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sil.errors import ConfigError  # noqa: E402
from sil.spark_client import SparkClient  # noqa: E402
from sil.spark_client.types import SparkError, SparkRequestMeta  # noqa: E402

_NULL_PROBE_MARKERS = (
    "null-probe",
    "null_probe",
    "nullprobe",
    "fake spark",
    "hermetic filler",
    # Spark NullRunner FILLER cycle (joined SSE deltas → "sparknullrunnerok…")
    "sparknullrunnerok",
    "null runner ok",
)


def _looks_like_null_probe(text: str, *, min_chars: int) -> bool:
    cleaned = (text or "").strip()
    if len(cleaned) < min_chars:
        return True
    low = cleaned.lower().replace(" ", "")
    spaced = cleaned.lower()
    if any(m.replace(" ", "") in low for m in _NULL_PROBE_MARKERS):
        return True
    if any(m in spaced for m in _NULL_PROBE_MARKERS):
        return True
    # Token-cycle fingerprint from spark.plugins.adapters.null.FILLER
    return "sparknull" in low and "runnerok" in low


def _meta(alias: str) -> SparkRequestMeta:
    return SparkRequestMeta(
        alias=alias,
        idempotency_key=f"p5-live-{alias}-{uuid.uuid4().hex[:12]}",
    )


def probe_genius(client: SparkClient, *, min_chars: int, attempts: int = 2) -> dict[str, Any]:
    """Challenge-token generate. Retry once — Gemma sometimes answers without the code."""
    last: dict[str, Any] = {
        "ok": False,
        "text_len": 0,
        "looks_like_null_probe": False,
        "transport_error": False,
    }
    for attempt in range(max(1, attempts)):
        token = uuid.uuid4().hex[:8]
        prompt = (
            f"Reply with exactly one short English sentence that includes the "
            f"code {token} and confirms you are the product genius model. "
            f"The code {token} must appear verbatim."
        )
        try:
            result = client.generate(prompt, _meta("genius"), max_tokens=128)
        except (SparkError, Exception) as exc:
            return {
                "ok": False,
                "error": str(exc),
                "text_len": 0,
                "looks_like_null_probe": False,
                "transport_error": True,
                "attempt": attempt + 1,
            }
        text = result.text or ""
        nullish = _looks_like_null_probe(text, min_chars=min_chars)
        ok = (token in text) and not nullish and len(text.strip()) >= min_chars
        last = {
            "ok": ok,
            "text_len": len(text),
            "contains_challenge_token": token in text,
            "looks_like_null_probe": nullish,
            "model_alias": result.model_alias,
            "request_id": result.request_id,
            "attempt": attempt + 1,
        }
        if ok:
            return last
    return last


def probe_embed_rerank(client: SparkClient) -> dict[str, Any]:
    out: dict[str, Any] = {"embed_ok": False, "rerank_ok": False}
    try:
        emb = client.embed("phase5 live embed probe", _meta("embed"))
        dim = int(emb.dimensions or 0)
        if not dim and emb.embeddings:
            dim = len(emb.embeddings[0])
        out["embed_ok"] = dim > 0
        out["embed_dim"] = dim
        out["embed_request_id"] = emb.request_id
    except (SparkError, Exception) as exc:
        out["embed_error"] = str(exc)
    try:
        rr = client.rerank(
            "payment due",
            ["Payment due on the 25th", "Unrelated weather note"],
            _meta("rerank"),
        )
        out["rerank_ok"] = len(rr.results) >= 1
        out["rerank_n"] = len(rr.results)
        out["rerank_request_id"] = rr.request_id
    except (SparkError, Exception) as exc:
        out["rerank_error"] = str(exc)
    out["ok"] = bool(out["embed_ok"] and out["rerank_ok"])
    return out


def _minimal_png_bytes() -> bytes:
    """1×1 PNG — enough for Unlimited-OCR multipart without a fixture file."""
    import base64

    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQ"
        "AAAABJRU5ErkJggg=="
    )


def probe_product_ocr(url: str) -> dict[str, Any]:
    """POST multipart ``file`` — matches Unlimited-OCR ``POST /v1/parse`` (≠ JSON)."""
    import mimetypes
    import urllib.error
    import urllib.request

    fixture = (os.environ.get("SIL_PRODUCT_OCR_FIXTURE") or "").strip()
    if fixture:
        path = Path(fixture)
        if not path.is_file():
            return {
                "ok": False,
                "error": f"SIL_PRODUCT_OCR_FIXTURE missing: {fixture}",
                "not_spark_ocr": True,
            }
        raw = path.read_bytes()
        filename = path.name
    else:
        raw = _minimal_png_bytes()
        filename = "p5-m8-probe.png"

    boundary = f"----silp5{uuid.uuid4().hex}"
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {ctype}\r\n"
        f"\r\n"
    ).encode() + raw + f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180.0) as resp:
            parsed = json.loads(resp.read().decode("utf-8") or "{}")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            json.JSONDecodeError) as exc:
        return {"ok": False, "error": str(exc), "not_spark_ocr": True}
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "non-object", "not_spark_ocr": True}
    text = str(parsed.get("text") or parsed.get("markdown") or "")
    return {
        "ok": bool(text.strip()),
        "text_len": len(text),
        "not_spark_ocr": True,
        "stub": False,
        "transport": "multipart",
        "fixture": fixture or "inline_1x1_png",
    }


def run_live_smoke(*, min_chars: int = 20) -> dict[str, Any]:
    spark_url = (os.environ.get("SIL_SPARK_BASE_URL") or "").strip()
    ocr_url = (os.environ.get("SIL_PRODUCT_OCR_URL") or "").strip()
    report: dict[str, Any] = {
        "attempted": bool(spark_url or ocr_url),
        "spark_base_url_set": bool(spark_url),
        "product_ocr_url_set": bool(ocr_url),
        "c1_genius_ok": False,
        "c2_embed_rerank_ok": False,
        "c3_product_ocr_ok": False,
        "looks_like_null_probe": False,
        "probes": {},
    }
    if spark_url:
        try:
            client = SparkClient()
        except ConfigError as exc:
            report["probes"]["spark_client"] = {"ok": False, "error": str(exc)}
            return report
        g = probe_genius(client, min_chars=min_chars)
        er = probe_embed_rerank(client)
        report["probes"]["genius"] = g
        report["probes"]["embed_rerank"] = er
        report["c1_genius_ok"] = bool(g.get("ok"))
        report["c2_embed_rerank_ok"] = bool(er.get("ok"))
        # Only mark null-probe when generate returned text that looks like filler.
        # Transport errors are separate (not a C1 claim either).
        report["looks_like_null_probe"] = bool(
            g.get("looks_like_null_probe")
        ) and not bool(g.get("transport_error"))
        report["genius_transport_error"] = bool(g.get("transport_error") or g.get("error"))
    if ocr_url:
        o = probe_product_ocr(ocr_url)
        report["probes"]["product_ocr"] = o
        report["c3_product_ocr_ok"] = bool(o.get("ok"))
    report["ok"] = True  # harness itself ran; c* flags are independent
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P5-M7/M8 live smoke")
    parser.add_argument("--out", default="", help="Write evidence JSON path")
    parser.add_argument(
        "--min-chars",
        type=int,
        default=int(os.environ.get("SIL_LIVE_REQUIRE_MIN_CHARS", "20")),
        help="Minimum genius response length (null-probe guard)",
    )
    parser.add_argument(
        "--require",
        action="store_true",
        help="Exit 2 if SIL_SPARK_BASE_URL unset; exit 1 if C1+C2 fail",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout")
    args = parser.parse_args(argv)

    if args.require and not (os.environ.get("SIL_SPARK_BASE_URL") or "").strip():
        print("ci_phase5_live_smoke FAIL: SIL_SPARK_BASE_URL required", file=sys.stderr)
        return 2

    report = run_live_smoke(min_chars=args.min_chars)
    out_path = (args.out or os.environ.get("SIL_PHASE5_LIVE_EVIDENCE_PATH") or "").strip()
    if out_path:
        Path(out_path).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if args.json or not out_path:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            "ci_phase5_live_smoke "
            f"c1={report['c1_genius_ok']} c2={report['c2_embed_rerank_ok']} "
            f"c3={report['c3_product_ocr_ok']} null_probe={report['looks_like_null_probe']} "
            f"out={out_path}"
        )
        # Always surface probe errors when --require fails (H200 operator UX).
        if args.require and not (
            report["c1_genius_ok"] and report["c2_embed_rerank_ok"]
        ):
            probes = report.get("probes") or {}
            genius = probes.get("genius") or {}
            er = probes.get("embed_rerank") or {}
            if genius.get("error"):
                print(f"  genius.error={genius['error']}", file=sys.stderr)
            else:
                print(
                    "  genius."
                    f"text_len={genius.get('text_len')} "
                    f"token={genius.get('contains_challenge_token')} "
                    f"null_probe={genius.get('looks_like_null_probe')}",
                    file=sys.stderr,
                )
            if er.get("embed_error"):
                print(f"  embed.error={er['embed_error']}", file=sys.stderr)
            else:
                print(
                    f"  embed.ok={er.get('embed_ok')} dim={er.get('embed_dim')}",
                    file=sys.stderr,
                )
            if er.get("rerank_error"):
                print(f"  rerank.error={er['rerank_error']}", file=sys.stderr)
            else:
                print(
                    f"  rerank.ok={er.get('rerank_ok')} n={er.get('rerank_n')}",
                    file=sys.stderr,
                )
            print(
                "  hint: cat the --out JSON; null-probe Spark ≠ C1. "
                "Need resident genius+embed+rerank aliases (OAD-P5-5).",
                file=sys.stderr,
            )

    if args.require:
        if not (report["c1_genius_ok"] and report["c2_embed_rerank_ok"]):
            return 1
        if report["looks_like_null_probe"]:
            return 1
        if (os.environ.get("SIL_PRODUCT_OCR_URL") or "").strip() and not report[
            "c3_product_ocr_ok"
        ]:
            print(
                "ci_phase5_live_smoke FAIL: SIL_PRODUCT_OCR_URL set but C3 failed",
                file=sys.stderr,
            )
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
