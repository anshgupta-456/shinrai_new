"""The five customer drawings through the REAL Factory API, end to end.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Everything measured on 2026-09-05/06 ran in-process against a hand-built harness. This
runs the actual container: upload to `POST /jobs`, poll, and read back what the operator
would see — status, readiness, the worklist, the artifacts, and the emitted plate.

WHAT IS AND IS NOT EXERCISED. The API, the always-emit gates, the deterministic lane, the
compile sidecar and the render sidecar are all real. The VLM, the ingest sidecar, Spark and
Unlimited-OCR are DOWN, so the vision fallback cannot run — a job that the deterministic
lane cannot read has nowhere else to go, and that is a property of this environment, not of
the code.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

API = "http://127.0.0.1:8420"
TENANT = {"X-Shinrai-Tenant": "container-run"}
POLL_S = 5
TIMEOUT_S = 900


def submit(client: httpx.Client, pdf: Path) -> str | None:
    with open(pdf, "rb") as fh:
        r = client.post(
            f"{API}/jobs",
            files={"file": (pdf.name, fh.read(), "application/pdf")},
            headers=TENANT, timeout=120.0,
        )
    if r.status_code not in (200, 202):
        print(f"  submit failed {r.status_code}: {r.text[:200]}")
        return None
    return r.json().get("id")


def wait(client: httpx.Client, job_id: str) -> dict:
    deadline = time.monotonic() + TIMEOUT_S
    last = {}
    while time.monotonic() < deadline:
        # A finished job's record carries its whole trace, and on a sheet with 80-odd
        # dimension spans serialising it can exceed a short read timeout. A slow poll is
        # not a failed job, so this retries instead of crashing the run.
        try:
            r = client.get(f"{API}/jobs/{job_id}", headers=TENANT, timeout=180.0)
            last = r.json()
        except Exception as exc:  # noqa: BLE001
            print(f"    (poll retry: {type(exc).__name__})")
            time.sleep(POLL_S)
            continue
        if last.get("status") in ("ready", "failed", "needs_clarify"):
            return last
        time.sleep(POLL_S)
    last["_timeout"] = True
    return last


def plate_of(ir: dict | None) -> str:
    if not isinstance(ir, dict):
        return "-"
    rect = next((e for e in (ir.get("entities") or [])
                 if isinstance(e, dict) and e.get("kind") == "rect"), None)
    thick = next((o.get("height") for o in (ir.get("ops") or [])
                  if isinstance(o, dict) and o.get("kind") == "extrude"), None)
    if rect is None:
        circ = next((e for e in (ir.get("entities") or [])
                     if isinstance(e, dict) and e.get("kind") == "circle"), None)
        if circ is not None:
            return f"disk d{circ.get('diameter')} x {thick or 0}"
        return "(no rect)"
    return f"{rect.get('width')} x {rect.get('height')} x {thick or 0}"


def main() -> int:
    base = Path(r"D:/Ansh Gupta/downloads/SHINRAI/cad_drawings/stl/stl")
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("container_run.json")
    rows = []
    with httpx.Client() as client:
        health = client.get(f"{API}/health", timeout=30.0).json()
        print(f"API up. direct_ocr={health.get('direct_ocr_url', '?')!r} "
              f"compile={health.get('compile_enabled')} vision={health.get('vision_backend')}")
        for pdf in sorted(base.glob("*.pdf")):
            print(f"\n--- {pdf.stem}")
            t0 = time.monotonic()
            job_id = submit(client, pdf)
            if not job_id:
                continue
            job = wait(client, job_id)
            secs = time.monotonic() - t0
            ir = job.get("ir")
            arts = job.get("artifact_state") or {}
            codes = [c.get("code") for c in (job.get("clarify") or []) if isinstance(c, dict)]
            row = {
                "pair": pdf.stem, "job": job_id, "seconds": round(secs, 1),
                "status": job.get("status"), "readiness": job.get("readiness"),
                "quote_ready": job.get("quote_ready"),
                "entities": len((ir or {}).get("entities") or []),
                "features": len((ir or {}).get("features") or []),
                "plate": plate_of(ir), "artifacts": arts, "clarify": codes,
                "errors": job.get("errors") or [],
                "timeout": bool(job.get("_timeout")),
            }
            rows.append(row)
            print(f"    {secs:6.1f}s status={row['status']} readiness={row['readiness']} "
                  f"ents={row['entities']} plate={row['plate']}")
            print(f"    artifacts={ {k: v for k, v in arts.items()} }")
            print(f"    clarify={codes[:6]}  errors={row['errors'][:3]}")

    built = sum(1 for r in rows if r["entities"] and (r["artifacts"] or {}).get("scad"))
    print(f"\n=== a solid with SCAD for {built}/{len(rows)} pairs ===")
    for key in ("stl", "step", "dxf"):
        n = sum(1 for r in rows if (r["artifacts"] or {}).get(key))
        print(f"    {key}: {n}/{len(rows)}")
    out_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
