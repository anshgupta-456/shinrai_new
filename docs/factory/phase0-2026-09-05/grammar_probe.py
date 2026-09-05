"""Phase 0's one GPU-bound question: does the serving build ENFORCE the VLM grammar?

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

CAD-ARCHITECTURE-PLAN-2026-09-05 §1.3 lists "Whether the serving build enforces the
grammar" first among the things no gate has measured, and §4 Phase-0 step 3 says the
report reads ``grammar`` + ``schema_violations`` off every attempt to tell
enforced / refused / ignored apart.

WHY NOT phase0_ab.py. That command scores the STL gate, and it pairs each drawing with
the solid the customer machined. This corpus has no STLs, so there is no truth to score
and inventing one would put a fabricated PASS in a report meant to calibrate a threshold.
So this uploads the same way, waits the same way, and then hands the job to phase0_ab's
OWN record readers — ``grammar_verdict`` and ``summarize_row`` — with the verdict left
honestly as NO-TRUTH. Every column that comes from the records is real; the score column
is absent because the evidence for it is absent.

    python grammar_probe.py --pairs <folder of drawings> --jobs-dir <FACTORY_DATA_DIR>
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

FACTORY = Path(__file__).resolve().parent
if len(sys.argv) > 0:
    pass

# The factory tree on the box.
ROOT = Path("/home/anshgupta456ansh/ansh/shinrai/shinrai_new/projects/shinrai/factory")
for p in (ROOT / "eval", ROOT / "kernel", ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import httpx  # noqa: E402

from phase0_ab import (  # noqa: E402
    DEFAULT_CONFIGS,
    parse_configs,
    summarize_row,
    switch_header,
)

TERMINAL = {"ready", "failed", "needs_clarify"}


def run_one_no_truth(
    client: httpx.Client, drawing: Path, *, api: str, tenant: str, timeout_s: float,
    extra_headers: dict[str, str] | None = None,
) -> dict:
    """Upload, poll to terminal, return the row. No STL, so no verdict is claimed."""
    row: dict = {"drawing": drawing.name, "verdict": "NO-TRUTH"}
    t0 = time.time()
    try:
        resp = client.post(
            f"{api}/jobs",
            headers={"x-shinrai-tenant": tenant, **(extra_headers or {})},
            files={"file": (drawing.name, drawing.read_bytes(), "application/octet-stream")},
            timeout=120.0,
        )
        resp.raise_for_status()
        row["job"] = resp.json()["id"]
    except Exception as exc:  # noqa: BLE001
        row.update(verdict="UPLOAD-FAIL", detail=f"{type(exc).__name__}: {exc}"[:200])
        return row

    job: dict = {}
    status = ""
    while time.time() - t0 < timeout_s:
        try:
            job = client.get(
                f"{api}/jobs/{row['job']}", headers={"x-shinrai-tenant": tenant}, timeout=30.0
            ).json()
        except Exception:  # noqa: BLE001
            time.sleep(5)
            continue
        status = str(job.get("status") or "")
        if status in TERMINAL:
            break
        time.sleep(5)
    row["status"] = status
    row["seconds"] = round(time.time() - t0, 1)
    row["clarify"] = [c.get("code") for c in (job.get("clarify") or []) if isinstance(c, dict)]
    return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=Path, required=True)
    ap.add_argument("--api", default="http://127.0.0.1:8420")
    ap.add_argument("--tenant", default="phase0-grammar")
    ap.add_argument("--jobs-dir", type=Path, required=True)
    ap.add_argument("--configs", default=None)
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    from factory_kernel.trace_store import read_events

    drawings = sorted(
        p for p in args.pairs.rglob("*")
        if p.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
    )
    if not drawings:
        print(f"no drawings under {args.pairs}")
        return 2
    configs = parse_configs(args.configs) if args.configs else dict(DEFAULT_CONFIGS)
    api = args.api.rstrip("/")
    args.out.mkdir(parents=True, exist_ok=True)

    results: dict[str, list[dict]] = {}
    with httpx.Client() as client:
        for name, mapping in configs.items():
            print(f"\n=== config {name}: {mapping or 'defaults'}", flush=True)
            rows: list[dict] = []
            for drawing in drawings:
                row = run_one_no_truth(
                    client, drawing, api=api, tenant=args.tenant,
                    timeout_s=args.timeout, extra_headers=switch_header(mapping),
                )
                record = None
                if row.get("job"):
                    try:
                        record = client.get(
                            f"{api}/jobs/{row['job']}",
                            headers={"x-shinrai-tenant": args.tenant}, timeout=60.0,
                        ).json()
                    except Exception:  # noqa: BLE001
                        record = None
                events: list[dict] = []
                if row.get("job"):
                    try:
                        events = read_events(args.jobs_dir / row["job"])
                    except Exception:  # noqa: BLE001
                        events = []
                s = summarize_row(row, record, events)
                s["status"] = row.get("status")
                s["seconds"] = row.get("seconds")
                s["n_events"] = len(events)
                rows.append(s)
                print(
                    f"  {s.get('status'):<14} {s['drawing'][:22]:<22} "
                    f"grammar={s.get('grammar'):<16} vlm_attempts={s.get('vlm_attempts')} "
                    f"crops={s.get('crops_seen')} plate={s.get('plate')} "
                    f"iou={s.get('reprojection_iou')} {s.get('seconds')}s",
                    flush=True,
                )
            results[name] = rows

    (args.out / "grammar_probe.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("\n=== GRAMMAR VERDICT (from the records) ===")
    for name, rows in results.items():
        counts: dict[str, int] = {}
        for r in rows:
            counts[r.get("grammar", "?")] = counts.get(r.get("grammar", "?"), 0) + 1
        print(f"  {name:<12} {counts}")
    print(f"\nwrote {args.out / 'grammar_probe.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
