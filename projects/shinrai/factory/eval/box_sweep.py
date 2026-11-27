"""Run every known customer drawing through the LIVE Factory and compare with what was verified.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. The pipeline is a set of lanes that share evidence (the OCR text, the positioned numbers, the
page mapping). A change that fixes one drawing changes the input of another lane, and a unit test
cannot see that: the lane it breaks is tested on a synthetic page that does not share the evidence.
So a change is not finished until this sweep says every drawing that was right is still right.

WHAT. For each entry of ``box_sweep_expect.json`` it finds the drawing's source on the box (by a
fragment of its file name), uploads it, waits for the job and reads the resulting model. It compares
GEOMETRIC FACTS the drawing states -- the plates' extents, the hole count, issue codes that must not
appear -- never scores. Expectations were written from drawings checked by eye against the sheet.

RUN (inside the api container, serially -- the model plane is single-slot):
    docker exec td-api python /app/eval/box_sweep.py [fragment ...]
Exit status is the number of drawings that no longer match.
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time
import urllib.request
import uuid

API = os.environ.get("FACTORY_SWEEP_API", "http://127.0.0.1:8420")
JOBS = os.environ.get("FACTORY_JOBS_DIR", "/data/jobs")
#: Sources that never came in as a job (a corpus sheet copied in for the sweep).
EXTRA_SRC = os.environ.get("FACTORY_SWEEP_SRC", "/data/sweep-src")
#: When set, one JSON line per drawing is appended here -- the facts plus the job id -- so two
#: runs can be compared on GEOMETRY afterwards, not on the printed summary.
JSON_OUT = os.environ.get("FACTORY_SWEEP_JSON", "")
HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT_S = 1500


def _source_for(fragment: str) -> str | None:
    found = [p for p in glob.glob(os.path.join(JOBS, "*", "*.pdf")) + glob.glob(os.path.join(EXTRA_SRC, "*.pdf"))
             if fragment in os.path.basename(p)]
    return sorted(found, key=os.path.getmtime)[-1] if found else None


def _upload(path: str) -> str:
    boundary = uuid.uuid4().hex
    data = open(path, "rb").read()
    name = "sweep.pdf"                      # real file names carry Japanese and spaces; the content is what matters
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{API}/jobs", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    return json.load(urllib.request.urlopen(req, timeout=120))["id"]


def _wait(job_id: str) -> dict:
    t0 = time.time()
    while time.time() - t0 < TIMEOUT_S:
        # ONE POLL THAT TIMES OUT IS NOT A DRAWING THAT FAILED. The API is slow to answer while a
        # job is finishing on a busy box; a single slow poll used to drop that drawing from the
        # run without a result (MEASURED 2026-11-24: a correct 38 x 80 bracket, missing).
        try:
            job = json.load(urllib.request.urlopen(f"{API}/jobs/{job_id}", timeout=60))
        except Exception:  # noqa: BLE001 -- retried until the job's own deadline
            time.sleep(8)
            continue
        # until the job has finished building its solid too, or whether it built one cannot be asked
        if job.get("status") not in ("pending", "extracting", "emitting", "rendering"):
            return job
        time.sleep(8)
    raise TimeoutError(job_id)


def _facts(job: dict) -> dict:
    ir = job.get("ir") or {}
    plates = []
    for e in ir.get("entities") or []:
        if e.get("kind") == "rect":
            plates.append([round(float(e["width"]), 1), round(float(e["height"]), 1)])
        elif e.get("kind") == "path":
            xs, ys = [float(e["start"][0])], [float(e["start"][1])]
            for s in e.get("segments") or []:
                xs.append(float(s["to"][0]))
                ys.append(float(s["to"][1]))
            plates.append([round(max(xs) - min(xs), 1), round(max(ys) - min(ys), 1)])
    holes = [f for f in ir.get("features") or [] if f.get("kind") == "hole"]
    slots = [f for f in ir.get("features") or []
             if f.get("kind") == "feature" and f.get("feature_type") in ("slot", "obround")]
    # A FORMED part keeps the plan's holes as cuts through its legs (`ir.SideCut`), and its body
    # is a section, not a rectangle: the plate it was formed from is recorded with it
    # (`bend_read_by_model.plan_mm`). Without both, a correctly bent bracket reads here as a
    # plate and its holes gone missing.
    side_holes = [c for c in ir.get("side_cuts") or [] if c.get("kind") == "hole"]
    meta = ir.get("metadata") or {}
    bend_rec = meta.get("bend_read_by_model") if isinstance(meta.get("bend_read_by_model"), dict) else {}
    plan = bend_rec.get("plan_mm")
    if isinstance(plan, list) and len(plan) == 2:
        plates.append([round(float(plan[0]), 1), round(float(plan[1]), 1)])
    formed = []
    for o in ir.get("ops") or []:
        if o.get("kind") == "sheet_bend":
            formed.append({"legs": o.get("legs") or [o.get("leg_b"), o.get("leg_a")],
                           "turns": o.get("turns_deg") or [o.get("angle_deg")],
                           "length": o.get("length"), "thickness": o.get("thickness")})
    sections = []
    heights = {str(o.get("profile")): float(o.get("height") or 0) for o in ir.get("ops") or []
               if o.get("kind") == "extrude" and str(o.get("op") or "add") == "add"}
    for e in ir.get("entities") or []:
        if e.get("kind") == "polygon" and e.get("points"):
            xs = [float(p[0]) for p in e["points"]]
            ys = [float(p[1]) for p in e["points"]]
            size = [round(max(xs) - min(xs), 1), round(max(ys) - min(ys), 1)]
            # A polygon extruded by a sheet's gauge is a FLAT plate with a cut corner (`plate_outline`); one extruded
            # by a length is a bent section (KS-452's bars, 2582 mm; HT's channel, 90 mm on a 44 mm section).
            t = heights.get(str(e.get("id")), 0.0)
            (plates if 0 < t <= 0.25 * min(size) else sections).append(size)
    issues = [i.get("code") for i in (job.get("verify_report") or {}).get("issues", []) if i.get("severity") == "error"]
    return {"plates": plates, "holes": len(holes) + len(slots) + len(side_holes), "errors": issues,
            "status": job.get("status"), "formed": formed, "sections": sections,
            "side_cuts": len(ir.get("side_cuts") or []), "score": (job.get("verify_report") or {}).get("score"),
            "job_id": job.get("id"), "step": bool(job.get("step_available"))}


def _compare(want: dict, got: dict) -> list[str]:
    bad: list[str] = []
    for w, h in want.get("plates", []):
        if not any(abs(w - gw) <= 0.6 and abs(h - gh) <= 0.6 for gw, gh in got["plates"]):
            bad.append(f"plate {w} x {h} missing from {got['plates']}")
    if "holes" in want and got["holes"] != want["holes"]:
        bad.append(f"holes {got['holes']} != {want['holes']}")
    for code in want.get("forbid_errors", []):
        if code in got["errors"]:
            bad.append(f"error {code} must not appear")
    if got["status"] == "failed":
        bad.append("job failed")
    # EVERY DRAWING GETS A SOLID (always emit, defects flagged). MEASURED 2026-11-27: with the numbered parts read apart,
    # the hand sketch stopped at `needs_clarify` with no STEP -- and this sweep, which read only the IR, printed its four
    # right parts and no error.
    if not got.get("step"):
        bad.append(f"no solid built (status {got['status']})")
    return bad


def main(argv: list[str]) -> int:
    expect = json.load(open(os.path.join(HERE, "box_sweep_expect.json"), encoding="utf-8"))
    wrong = 0
    for entry in expect["drawings"]:
        frag = entry["source_contains"]
        if argv and not any(a in frag or a in entry["name"] for a in argv):
            continue
        src = _source_for(frag)
        if src is None:
            print(f"SKIP  {entry['name']}: no source containing {frag!r} on this box")
            continue
        t0 = time.time()
        try:
            got = _facts(_wait(_upload(src)))
        except Exception as exc:  # noqa: BLE001 -- a drawing that cannot run is a drawing that is wrong
            print(f"FAIL  {entry['name']}: {type(exc).__name__}: {exc}")
            wrong += 1
            continue
        bad = _compare(entry["expect"], got)
        gap = bool(entry.get("known_gap"))
        if JSON_OUT:
            with open(JSON_OUT, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"name": entry["name"], "source": os.path.basename(src),
                                     "seconds": round(time.time() - t0), "bad": bad, **got},
                                    ensure_ascii=False) + "\n")
        wrong += bool(bad) and not gap
        print(f"{('GAP ' if gap else 'FAIL') if bad else 'ok  '}  {entry['name']} ({time.time() - t0:.0f}s) plates={got['plates']} "
              f"holes={got['holes']} errors={got['errors']} formed={got['formed']} "
              f"step={'yes' if got['step'] else 'NO'} ({got['status']})")
        for line in bad:
            print(f"        - {line}")
    return wrong


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
