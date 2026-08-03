#!/usr/bin/env python3
"""P5-C3 enterprise close — product OCR (Unlimited-OCR / contract ≠ Spark OCR).

Prefers a live Unlimited-OCR on :9011 (compose). Falls back to the local contract
server that speaks the same ``POST /v1/parse`` multipart surface so CI and
laptops can prove the SIL ``product.ocr`` path without GPU weights.

Usage (from intelligence/):

  python scripts/ci_phase5_c3_product_ocr.py
  SIL_PRODUCT_OCR_FORCE_CONTRACT=1 python scripts/ci_phase5_c3_product_ocr.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SIL_ROOT = Path(__file__).resolve().parents[1]
if str(SIL_ROOT) not in sys.path:
    sys.path.insert(0, str(SIL_ROOT))

from scripts.ci_phase5_live_smoke import probe_product_ocr  # noqa: E402


def _die(msg: str) -> None:
    print(f"ci_phase5_c3_product_ocr FAIL: {msg}", file=sys.stderr)
    raise SystemExit(1)


def _health(base: str, timeout: float = 3.0) -> bool:
    for suffix in ("/health", "/v1/health"):
        url = base.rstrip("/")
        if url.endswith("/v1/parse"):
            url = url[: -len("/v1/parse")]
        elif url.endswith("/parse"):
            url = url[: -len("/parse")]
        try:
            with urllib.request.urlopen(url + suffix, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    return False


def _spark_live() -> bool:
    base = (os.environ.get("SIL_SPARK_BASE_URL") or "http://127.0.0.1:8900").rstrip("/")
    try:
        with urllib.request.urlopen(base + "/health/live", timeout=2.0) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def resolve_url(fixture: Path, contract_port: int) -> tuple[str, subprocess.Popen | None]:
    forced = (os.environ.get("SIL_PRODUCT_OCR_URL") or "").strip()
    if forced:
        return forced, None
    if os.environ.get("SIL_PRODUCT_OCR_FORCE_CONTRACT", "0") != "1":
        for cand in (
            "http://127.0.0.1:9011/v1/parse",
            "http://127.0.0.1:9010/v1/parse",
        ):
            if _health(cand):
                return cand, None
    print(f"== boot product OCR contract server :{contract_port} ==", flush=True)
    log_path = _contract_log_path()
    log = open(log_path, "w", encoding="utf-8")  # noqa: SIM115
    proc = subprocess.Popen(
        [
            sys.executable,
            str(SIL_ROOT / "scripts" / "product_ocr_contract_server.py"),
            "--port",
            str(contract_port),
        ],
        stdout=log,
        stderr=subprocess.STDOUT,
        cwd=str(SIL_ROOT),
    )
    url = f"http://127.0.0.1:{contract_port}/v1/parse"
    for _ in range(50):
        if _health(url, timeout=1.0):
            return url, proc
        if proc.poll() is not None:
            _die("contract server exited early (see p5-c3-contract.log)")
        time.sleep(0.1)
    proc.kill()
    _die("contract server failed to become healthy")
    raise AssertionError("unreachable")


def _default_evidence_path() -> Path:
    env = (os.environ.get("SIL_PHASE5_LIVE_EVIDENCE_PATH") or "").strip()
    if env:
        return Path(env)
    # Prefer POSIX /tmp when present (H200/Linux); else intelligence testdata.
    if Path("/tmp").is_dir():
        return Path("/tmp/p5-live-c3.json")
    return SIL_ROOT / "testdata" / "ocr" / "p5-live-c3.json"


def _contract_log_path() -> Path:
    if Path("/tmp").is_dir():
        return Path("/tmp/p5-c3-contract.log")
    p = SIL_ROOT / "testdata" / "ocr" / "p5-c3-contract.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def main() -> int:
    evidence = _default_evidence_path()
    fixture = Path(
        os.environ.get("SIL_PRODUCT_OCR_FIXTURE")
        or (SIL_ROOT / "testdata" / "ocr" / "p5_c3_fixture.png")
    )
    contract_port = int(os.environ.get("SIL_PRODUCT_OCR_CONTRACT_PORT") or "19010")
    if not fixture.is_file():
        _die(f"missing fixture {fixture}")

    proc: subprocess.Popen | None = None
    try:
        url, proc = resolve_url(fixture, contract_port)
        print(f"== P5-C3 product OCR url={url} fixture={fixture} ==", flush=True)
        os.environ["SIL_PRODUCT_OCR_URL"] = url
        os.environ["SIL_PRODUCT_OCR_FIXTURE"] = str(fixture)
        os.environ["SIL_PHASE5_LIVE_EVIDENCE_PATH"] = str(evidence)

        o = probe_product_ocr(url)
        print(json.dumps({"probe": o}, ensure_ascii=False, indent=2), flush=True)
        if not o.get("ok"):
            _die(f"product OCR probe failed: {o}")

        if _spark_live():
            os.environ.setdefault("SIL_SPARK_BASE_URL", "http://127.0.0.1:8900")
            os.environ.setdefault("SIL_SPARK_TIMEOUT_S", "300")
            from scripts.ci_phase5_live_smoke import run_live_smoke

            report = run_live_smoke()
            report["c3_only"] = False
        else:
            print("== Spark not live; writing C3-only evidence ==", flush=True)
            report = {
                "attempted": True,
                "spark_base_url_set": False,
                "product_ocr_url_set": True,
                "c1_genius_ok": False,
                "c2_embed_rerank_ok": False,
                "c3_product_ocr_ok": True,
                "looks_like_null_probe": False,
                "probes": {"product_ocr": o},
                "ok": True,
                "c3_only": True,
                "provider_note": (
                    "product OCR contract or live Unlimited-OCR; ≠ Spark /v1/ocr (P5-C4)"
                ),
            }

        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if not report.get("c3_product_ocr_ok"):
            _die("C3 not green in evidence")
        print(f"ci_phase5_c3_product_ocr PASS evidence={evidence}", flush=True)
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
