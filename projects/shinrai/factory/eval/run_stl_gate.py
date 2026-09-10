"""Run a folder of (drawing, ground-truth STL) pairs through the live pipeline and score it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE POINT. A customer who sends a drawing AND the STL they machined from it has given us a
graded exam with the answers attached. This runs the exam: upload each drawing, wait for
the job, pull the STL we produced, and score it against theirs with
``stl_ground_truth.compare``.

    python eval/run_stl_gate.py --pairs <folder>

The folder is matched BY FILE STEM — ``bracket.pdf`` is scored against ``bracket.stl``.
Anything without a partner is reported as unpaired rather than skipped silently, because a
corpus that quietly drops half its cases reports a pass rate for a set nobody chose.

WHAT A ROW MEANS. ``PASS`` is bbox and volume within tolerance. Everything else is a real
difference and the finding says which kind: wrong size, wrong aspect, right envelope with
the wrong amount of material (a missing cut or hole pattern), or a permuted orientation.
A job that never produced a solid at all is ``NO-CAD`` and carries the pipeline's own
clarify codes, which is usually the more actionable failure.

HONEST BOUNDS. Bbox+volume agreement is not proof of identity — two different solids can
share both. This is a screening gate: decisive when it fails, provisional when it passes.
Treat a green row as "not yet distinguished" and reach for the §6 silhouette check before
calling a part correct.
"""
from __future__ import annotations

import argparse
import re
import json
import sys
import time
from pathlib import Path

import httpx

_EVAL = Path(__file__).resolve().parent
if str(_EVAL) not in sys.path:
    sys.path.insert(0, str(_EVAL))

from stl_ground_truth import compare_multibody  # noqa: E402
from sheet_truth import (  # noqa: E402
    disagrees_with_stl,
    load_sheets,
    score as score_sheet,
)

DRAWING_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
TERMINAL = {"ready", "failed", "needs_clarify"}


_COPY_SUFFIX = re.compile(r"\s*[-_(]\s*copy\s*\d*\)?\s*$", re.IGNORECASE)


def _norm_stem(path: Path) -> str:
    """`3d_1 - Copy` and `3d_1` are one stem."""
    return _COPY_SUFFIX.sub("", path.stem.strip().lower())


def resolve_truth(stem: str, stls: dict[str, Path]) -> Path | None:
    """The truth STL a drawing stem belongs to.

    Exact stem first. Otherwise the corpus's two compound conventions, by `_` tokens:

    * a PAGE of one truth — drawing ``3d_4_1`` → truth ``3d_4`` (the drawing stem is
      the truth stem plus trailing digit tokens);
    * a MEMBER of a compound truth — drawing ``3d_3_2`` → truth ``3d_3_1_2_3`` (the
      truth stem is the drawing's prefix plus the list of member indices, and the
      drawing's last token is one of them).

    Several drawings may resolve to one STL; that is the point — the STL is a nest.
    """
    if stem in stls:
        return stls[stem]
    dt = stem.split("_")
    candidates: list[tuple[int, str]] = []
    for ts in stls:
        tt = ts.split("_")
        if len(dt) > len(tt) and dt[: len(tt)] == tt and all(x.isdigit() for x in dt[len(tt):]):
            candidates.append((len(tt), ts))
        elif (
            len(tt) > len(dt)
            and dt[:-1] == tt[: len(dt) - 1]
            and dt[-1].isdigit()
            and dt[-1] in tt[len(dt) - 1:]
        ):
            candidates.append((len(dt), ts))
    if not candidates:
        return None
    return stls[max(candidates)[1]]  # the most specific shared prefix wins


def find_pairs(folder: Path) -> tuple[list[tuple[Path, Path]], list[Path]]:
    """``(pairs, unpaired)`` — see ``resolve_truth`` for how a drawing finds its STL."""
    stls = {_norm_stem(p): p for p in folder.rglob("*.stl")}
    pairs: list[tuple[Path, Path]] = []
    unpaired: list[Path] = []
    used: set[Path] = set()
    for drawing in sorted(folder.rglob("*")):
        if drawing.suffix.lower() not in DRAWING_SUFFIXES:
            continue
        stl = resolve_truth(_norm_stem(drawing), stls)
        if stl is None:
            unpaired.append(drawing)
        else:
            pairs.append((drawing, stl))
            used.add(stl)
    unpaired += [p for _, p in sorted(stls.items()) if p not in used]
    return pairs, unpaired


def run_one(
    client: httpx.Client, drawing: Path, truth: Path, *, api: str, tenant: str,
    tol: float, timeout_s: float, out_dir: Path, extra_headers: dict[str, str] | None = None,
    sheets: dict | None = None,
) -> dict:
    """``extra_headers`` rides on the upload only — ``x-factory-switches`` for an A/B
    config (phase0_ab.py); the API refuses it unless overrides are enabled there."""
    row: dict = {"drawing": drawing.name, "truth": truth.name}
    t0 = time.time()
    try:
        resp = client.post(
            f"{api}/jobs",
            headers={"x-shinrai-tenant": tenant, **(extra_headers or {})},
            files={"file": (drawing.name, drawing.read_bytes(), "application/octet-stream")},
            timeout=120.0,
        )
        resp.raise_for_status()
        job_id = resp.json()["id"]
    except Exception as exc:  # noqa: BLE001 — one bad pair never stops the sweep
        row.update(verdict="UPLOAD-FAIL", detail=f"{type(exc).__name__}: {exc}"[:160])
        return row
    row["job"] = job_id

    status = "extracting"
    while time.time() - t0 < timeout_s:
        try:
            job = client.get(
                f"{api}/jobs/{job_id}", headers={"x-shinrai-tenant": tenant}, timeout=30.0
            ).json()
        except Exception:  # noqa: BLE001 — a poll blip is not a job failure
            time.sleep(5)
            continue
        status = str(job.get("status") or "")
        if status in TERMINAL:
            break
        time.sleep(5)
    row["status"] = status
    row["seconds"] = round(time.time() - t0, 1)
    row["clarify"] = [c.get("code") for c in (job.get("clarify") or []) if isinstance(c, dict)]

    try:
        stl = client.get(
            f"{api}/jobs/{job_id}/stl", headers={"x-shinrai-tenant": tenant}, timeout=120.0
        )
        stl.raise_for_status()
        ours_path = out_dir / f"{drawing.stem}.ours.stl"
        ours_path.write_bytes(stl.content)
    except Exception:  # noqa: BLE001
        row.update(verdict="NO-CAD", detail="the pipeline produced no solid")
        row.update(_sheet_row(drawing.name, None, tol=tol, sheets=sheets))
        return row

    try:
        # The truth may be a NEST (several parts in one STL); score against the body
        # that matches best, and say how many bodies each side had.
        result = compare_multibody(ours_path, truth, tol=tol)
    except Exception as exc:  # noqa: BLE001 — a malformed STL is a finding, not a crash
        row.update(verdict="SCORE-FAIL", detail=f"{type(exc).__name__}: {exc}"[:160])
        return row

    row.update(
        verdict="PASS" if result["pass"] else "FAIL",
        ours_mm=result["ours"]["bounds_mm"],
        truth_mm=result["matched_truth_body"]["bounds_mm"],
        truth_bodies=result["truth_bodies"],
        ours_bodies=result["ours_bodies"],
        dim_err_pct=result["dim_error_pct"],
        vol_err_pct=result["volume_error_pct"],
        detail=result["findings"][0],
    )
    row.update(_sheet_row(drawing.name, result["ours"]["bounds_mm"], tol=tol, sheets=sheets))
    return row


def _sheet_row(name: str, bounds, *, tol: float, sheets: dict | None) -> dict:
    """The second verdict: does the solid match what the DRAWING says?

    Separate from the STL verdict on purpose. The STL proves manufacture; several of
    these STLs are the FORMED part while the pipeline correctly emits the flat blank, so
    on those pairs the STL verdict is not evidence about the reader. `sheet_disagrees`
    marks exactly those.
    """
    sh = score_sheet(name, bounds, tol=tol, sheets=sheets or {})
    out = {"sheet_verdict": sh["verdict"], "sheet_detail": sh.get("detail", "")}
    if sheets and disagrees_with_stl(name, sheets):
        out["sheet_disagrees_with_stl"] = True
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score a folder of drawing+STL pairs")
    ap.add_argument("--pairs", type=Path, required=True, help="folder of <name>.pdf + <name>.stl")
    ap.add_argument("--api", default="http://127.0.0.1:8420", help="Factory API base")
    ap.add_argument("--tenant", default="stl-gate")
    ap.add_argument("--tol", type=float, default=0.02, help="relative tolerance (default 2%%)")
    ap.add_argument("--timeout", type=float, default=900.0, help="per-drawing seconds")
    ap.add_argument("--out", type=Path, default=None, help="where to write our STLs + report")
    ap.add_argument(
        "--truth-json", type=Path, default=None, dest="truth_json",
        help="hand-read sheet truth (default eval/corpus/drawing_truth.json)",
    )
    args = ap.parse_args(argv)

    folder = args.pairs
    if not folder.is_dir():
        print(f"not a folder: {folder}")
        return 2
    out_dir = args.out or (folder / "_gate_out")
    out_dir.mkdir(parents=True, exist_ok=True)

    pairs, unpaired = find_pairs(folder)
    if not pairs:
        print(f"no <name>.pdf + <name>.stl pairs found under {folder}")
        for p in unpaired[:10]:
            print(f"  unpaired: {p.name}")
        return 2

    print(f"{len(pairs)} pair(s) from {folder}")
    for p in unpaired:
        print(f"  UNPAIRED (skipped): {p.name}")
    print()

    sheets = load_sheets(args.truth_json)
    if not sheets:
        print("NOTE: no hand-read sheet truth loaded - sheet verdicts will be blank." + "\n")

    rows: list[dict] = []
    with httpx.Client() as client:
        for drawing, truth in pairs:
            row = run_one(
                client, drawing, truth, api=args.api.rstrip("/"), tenant=args.tenant,
                tol=args.tol, timeout_s=args.timeout, out_dir=out_dir, sheets=sheets,
            )
            rows.append(row)
            print(
                f"  {row['verdict']:<11} {row['drawing'][:40]:<40} "
                f"{row.get('seconds', '?')}s  {row.get('detail', '')[:70]}"
            )

    passed = sum(1 for r in rows if r["verdict"] == "PASS")
    print()
    print(f"=== {passed}/{len(rows)} matched the customer STL (tol {args.tol * 100:.0f}%) ===")

    # The second question, and on this corpus the more informative one: does the solid
    # match what the DRAWING says? Scored only where a human has read the sheet, and
    # `None` elsewhere — an unmeasured drawing is not a miss.
    judged = [r for r in rows if r.get("sheet_verdict") is not None]
    if judged:
        sheet_pass = sum(1 for r in judged if r["sheet_verdict"] == "PASS")
        print(f"=== {sheet_pass}/{len(judged)} matched the SHEET "
              f"({len(rows) - len(judged)} of {len(rows)} have no hand-read truth) ===")
        for r in judged:
            if r["sheet_verdict"] == "PASS" and r["verdict"] != "PASS":
                note = " [STL is not the drawn part]" if r.get("sheet_disagrees_with_stl") else ""
                print(f"      {r['drawing']}: reads the drawing correctly, "
                      f"STL says {r['verdict']}{note}")
    for r in rows:
        if r["verdict"] in ("PASS",):
            continue
        print(f"  {r['drawing']}: {r['verdict']} — {r.get('detail', '')}")
        if r.get("ours_mm"):
            print(f"      ours {r['ours_mm']} vs truth {r['truth_mm']} mm")
        if r.get("clarify"):
            print(f"      clarify: {r['clarify']}")

    report = out_dir / "stl_gate_report.json"
    report.write_text(json.dumps({"tolerance": args.tol, "rows": rows}, indent=2), encoding="utf-8")
    print(f"\nreport: {report}")
    print("NOTE: bbox+volume agreement screens, it does not prove identity.")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
