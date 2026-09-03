"""Score our CAD against a customer's ground-truth STL.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY THIS IS THE RIGHT LOOP. Every gate we have so far compares our IR against numbers a
human typed into a fixture, so building the eval costs as much as the drawing does, and
"is this the right part?" still ends in someone squinting at a render. A ground-truth STL
answers the question directly and at zero labelling cost: the customer already has the
solid, so the only question left is whether our solid is the same one.

WHAT IT MEASURES, weakest to strongest:

* **bounding box** — catches wrong SCALE and wrong ASPECT. A part that is 1150 × 551 and
  one that is 76 × 57 differ here immediately, which is exactly the failure this pipeline
  has been producing.
* **volume** — catches missing material: a plate with no holes, a cut that never applied,
  a profile that came out solid where the drawing showed a cut-out.
* **volume ratio at equal bbox** — the interesting one. Two solids with the same envelope
  and different volume differ by their INTERNAL features, so this is where a missing arc
  cut or a dropped hole pattern shows up after the outline is already right.

WHAT IT DOES NOT MEASURE. Two different shapes can share a bbox and a volume. This is a
screening tool: it is cheap, it runs on every pair, and it is decisive in the NEGATIVE —
a fail here is always a real difference. A pass means "not yet distinguished", not
"identical", and the §6 silhouette comparison is the sharper instrument when it matters.

NO DEPENDENCIES. STL is parsed here (binary and ASCII) because the point is that this runs
anywhere — on the laptop, in CI, on the box — the moment a customer sends a pair.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SolidMetrics:
    """What a triangle soup can tell us without a CAD kernel."""

    triangles: int
    bounds_mm: tuple[float, float, float]      # x, y, z extents
    volume_mm3: float
    min_corner: tuple[float, float, float]

    def to_dict(self) -> dict:
        return {
            "triangles": self.triangles,
            "bounds_mm": [round(v, 4) for v in self.bounds_mm],
            "volume_mm3": round(self.volume_mm3, 4),
        }


def read_stl(path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    """Triangles from a binary or ASCII STL.

    The format is detected by CONTENT, not by the "solid" header: plenty of binary STLs
    begin with the ASCII word "solid" in their 80-byte comment, and trusting that header
    is the classic way to read a binary file as text and get zero triangles.
    """
    data = path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"{path.name}: too small to be an STL")
    count = struct.unpack("<I", data[80:84])[0]
    if len(data) == 84 + count * 50:
        return _read_binary(data, count)
    return _read_ascii(data.decode("utf-8", "replace"))


def _read_binary(data: bytes, count: int) -> list[tuple[tuple[float, float, float], ...]]:
    tris = []
    off = 84
    for _ in range(count):
        vals = struct.unpack_from("<12fH", data, off)
        tris.append(((vals[3], vals[4], vals[5]), (vals[6], vals[7], vals[8]), (vals[9], vals[10], vals[11])))
        off += 50
    return tris


def _read_ascii(text: str) -> list[tuple[tuple[float, float, float], ...]]:
    tris, current = [], []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "vertex":
            current.append((float(parts[1]), float(parts[2]), float(parts[3])))
            if len(current) == 3:
                tris.append(tuple(current))
                current = []
    return tris


def metrics(path: Path) -> SolidMetrics:
    """Bounding box and signed volume of a closed triangle mesh.

    Volume is the signed-tetrahedron sum against the origin — exact for any closed mesh
    regardless of where it sits, and ``abs`` at the end so a mesh with inward-facing
    normals (common in exported STLs) does not report a negative solid.
    """
    tris = read_stl(path)
    if not tris:
        raise ValueError(f"{path.name}: no triangles")
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    vol6 = 0.0
    for a, b, c in tris:
        vol6 += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - a[1] * (b[0] * c[2] - b[2] * c[0])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        )
    return SolidMetrics(
        triangles=len(tris),
        bounds_mm=(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)),
        volume_mm3=abs(vol6) / 6.0,
        min_corner=(min(xs), min(ys), min(zs)),
    )


def compare(ours: SolidMetrics, truth: SolidMetrics, *, tol: float = 0.02) -> dict:
    """Score our solid against the customer's. ``tol`` is a RELATIVE tolerance.

    Bounds are compared SORTED. A part modelled on its side is the same part in a
    different orientation, and an orientation difference is a real but separate finding
    from a wrong shape — reporting it as a size error would bury the distinction. The
    orientation mismatch is reported on its own.
    """
    ours_sorted = tuple(sorted(ours.bounds_mm, reverse=True))
    truth_sorted = tuple(sorted(truth.bounds_mm, reverse=True))

    dim_errors = [
        (abs(o - t) / t if t else (0.0 if o == 0 else 1.0))
        for o, t in zip(ours_sorted, truth_sorted)
    ]
    vol_error = (
        abs(ours.volume_mm3 - truth.volume_mm3) / truth.volume_mm3
        if truth.volume_mm3
        else (0.0 if ours.volume_mm3 == 0 else 1.0)
    )
    bbox_ok = all(e <= tol for e in dim_errors)
    volume_ok = vol_error <= tol
    oriented_same = tuple(round(v, 3) for v in ours.bounds_mm) == tuple(
        round(v, 3) for v in truth.bounds_mm
    )

    findings: list[str] = []
    if not bbox_ok:
        worst = max(range(3), key=lambda i: dim_errors[i])
        findings.append(
            f"wrong size/aspect: {ours_sorted[worst]:.1f} vs {truth_sorted[worst]:.1f} mm "
            f"({dim_errors[worst] * 100:.0f}% off)"
        )
    if bbox_ok and not volume_ok:
        # The interesting case: right envelope, wrong material.
        more = "more" if ours.volume_mm3 > truth.volume_mm3 else "less"
        findings.append(
            f"same envelope, {more} material ({vol_error * 100:.0f}% volume error) — "
            "look for a missing cut, hole pattern or profile detail"
        )
    if not volume_ok and not bbox_ok:
        findings.append(f"volume {vol_error * 100:.0f}% off")
    if bbox_ok and not oriented_same:
        findings.append("same dimensions, different orientation (axes permuted)")

    return {
        "pass": bbox_ok and volume_ok,
        "bbox_ok": bbox_ok,
        "volume_ok": volume_ok,
        "oriented_same": oriented_same,
        "dim_error_pct": [round(e * 100, 2) for e in dim_errors],
        "volume_error_pct": round(vol_error * 100, 2),
        "ours": ours.to_dict(),
        "truth": truth.to_dict(),
        "findings": findings or ["matches within tolerance"],
    }


def compare_files(ours: Path, truth: Path, *, tol: float = 0.02) -> dict:
    return compare(metrics(ours), metrics(truth), tol=tol)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Score a produced STL against a customer ground-truth STL"
    )
    ap.add_argument("--ours", type=Path, required=True, help="STL our pipeline produced")
    ap.add_argument("--truth", type=Path, required=True, help="customer ground-truth STL")
    ap.add_argument("--tol", type=float, default=0.02, help="relative tolerance (default 2%%)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    result = compare_files(args.ours, args.truth, tol=args.tol)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        verdict = "PASS" if result["pass"] else "FAIL"
        print(f"{verdict}  {args.ours.name}  vs  {args.truth.name}")
        print(f"  ours : {result['ours']['bounds_mm']} mm, {result['ours']['volume_mm3']:.1f} mm3")
        print(f"  truth: {result['truth']['bounds_mm']} mm, {result['truth']['volume_mm3']:.1f} mm3")
        print(f"  dim error %: {result['dim_error_pct']} | volume error: {result['volume_error_pct']}%")
        for f in result["findings"]:
            # ASCII only. A Windows console is cp1252 and a stray arrow here would kill
            # the report — the same defect this session fixed in api/main.py, met again
            # in a brand-new file five hours later. It is that easy to reintroduce.
            print(f"  - {f}")
    return 0 if result["pass"] else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
