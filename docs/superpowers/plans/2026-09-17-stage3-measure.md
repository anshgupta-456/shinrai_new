# Stage 3 MEASURE Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (this session already chose plan-then-build). Steps use checkbox (`- [ ]`) syntax for tracking. Do **not** commit unless the user asks. Do **not** rebuild td-api. Do **not** kill `:8009`. Dual 69 is measurement, not a code gate.

**Goal:** Build Stage 3 MEASURE so every number on a drawing is owned by an exact geometric fit with residual as confidence. Many producers always run. One fit owns the number. Qwen is never consulted. First gated slice is `geometry/fitting.py` (Taubin circle + TLS line).

**Architecture:** `drawing_pipeline.geometry` is a table of named functions, same contract as Stage 2 `ocr.FUNCTIONS`. A producer that cannot run contributes an empty set — never a skipped branch. Candidates from every producer are refined by the same fitter. Residual (RMS geometric distance to the fitted primitive) is the score; the engine keeps the lowest residual per entity. Learned / attention / opencv-contrib models **propose only**; they never store a model-emitted radius or centre. `px_per_mm` starts `None` and is filled later by a driving dimension or a printed scale — never guessed from the page width.

**Tech Stack:** Python 3.12, numpy (already in `drawing_pipeline` optional-dev), pytest. Fitting is numpy-only (SVD). OpenCV / scipy / shapely / scikit-image / opencv-contrib enter later producer files, lazily, the same way `ocr.treatments` already lazy-imports `cv2`.

## Spec of record

[`docs/factory/DRAWING-PIPELINE-SPEC-2026-09-16.md`](../../factory/DRAWING-PIPELINE-SPEC-2026-09-16.md)

| Section | What it binds |
|---|---|
| §4.3 Stage 3 MEASURE | GeometryEvidenceEngine: many producers, one exact fit, residual = confidence |
| §6.0–6.10 | Outline, holes, primitives, scale, learned, spatial, links, colour, freehand |
| Build order 5a–5f | fitting → classical pools → learned → attention → spatial → links → colour → freehand |
| Test 1 | circle + `φ12` → one deterministic circle (geometry) + one OCR dimension (Stage 2) + diameter 12 (Stage 4 bind) |
| Test 5 | visible circles, unreadable dimension → pixel geometry kept, **no fabricated diameter**, feature stays `proposed` |
| Test 16 | `尺度 1:3` and no usable dimension line → `px_per_mm` from `printed_scale` |
| Test 17 | 452-KS-452 hand-drawn → stroke-graph outline, `sheet_style: hand_drawn` recorded never branched on |

Stage 3 **does not** bind OCR numbers onto geometry. That is Stage 4 evidence. Test 1's "diameter 12" is therefore a later seam: this stage ships the circle; the bind is a named function that Stage 4 will call.

LINEAR-8 is superseded. Do not import `linear8` from `geometry/`. Do not restore `factory/{kernel,vision,api}`.

## Global constraints

- Named functions + dict dispatch. A typo is `KeyError`. No `if` / `elif` / ternary ladders for control flow. Numeric floors (`n >= 3` points) are a two-key dict `{True: fit, False: empty}`, not a policy branch.
- Absence is an empty collection. Missing opencv-contrib is `()`. Missing learned weights is `()`. Missing vector segments is `()`.
- Residual is geometric RMS in **pixels**. It is the confidence. Argmax = lowest residual.
- Qwen is not a producer and not a judge.
- `ocr/__init__.py` must still not import `cv2` / `linear8` / treatments / geometry producers that pull OpenCV. Gate: existing `test_importing_the_ocr_package_does_not_load_linear8`.
- 0c `runtime/` stays untouched.
- User git rule: **no commit unless asked.** Plan skill's per-task commit is overridden.
- Kernel 1543 / vision 947 stay green if those trees are touched (they should not be).

## File map

| Path | Responsibility | Slice |
|---|---|---|
| `drawing_pipeline/geometry/__init__.py` | `FUNCTIONS` / `call` — Stage 3 public table | 5a |
| `drawing_pipeline/geometry/fitting.py` | Taubin circle · TLS line · residual | **5a (this session)** |
| `drawing_pipeline/geometry/engine.py` | run every producer, refine, keep lowest residual | 5b |
| `drawing_pipeline/geometry/outline.py` | four outline producers always run | 5b |
| `drawing_pipeline/geometry/holes.py` | Hough (and later learned) → Taubin refine; no mm diameter | 5b |
| `drawing_pipeline/geometry/primitives.py` | lines, arcs, slots as fits, not classifications | 5b |
| `drawing_pipeline/geometry/scale.py` | `px_per_mm: None` until printed_scale or a later bind | 5b |
| `drawing_pipeline/geometry/learned/` | propose-only models; empty set without weights | 5b-ii (follow-on) |
| `drawing_pipeline/geometry/spatial.py` | Hough lines, vanishing, table/grid | 5c |
| `drawing_pipeline/geometry/links.py` | extension-line / witness-line / arrow → region | 5d |
| `drawing_pipeline/geometry/annotations.py` | colour / highlighter / redaction as regions | 5e |
| `drawing_pipeline/geometry/freehand.py` | stroke graph; `sheet_style` recorded | 5f |
| `tests/test_geometry_fitting.py` | sub-pixel + residual-vs-noise + incomplete arc | 5a |
| `tests/test_geometry_functions_are_named.py` | table + KeyError | 5a |
| `tests/test_geometry_holes_no_fabricated_diameter.py` | Test 5 | 5b |
| `tests/test_geometry_outline.py` | four producers, vector empty on raster | 5b |

`views.py` is build-order **16**, not Stage 3. Do not start it here.

## What "one exact fit owns every number" means in code

```
producers (always)  →  candidates {kind, points or seed}  →  fitting.circle / fitting.line
                                                              residual = RMS
engine.keep         →  one entity per cluster of seeds, lowest residual wins
```

A Hough seed at `(cx, cy, r)` is **not** stored. Its nearby edge points are fitted. The stored centre and radius come from Taubin. If Taubin residual is worse than a line fit on the same points, the circle is not kept (it was a curved stroke or a chamfer, not a hole).

---

### Task 1: Taubin circle + TLS line (`geometry/fitting.py`)

**Files:**
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/geometry/__init__.py`
- Create: `projects/shinrai/factory/drawing_pipeline/drawing_pipeline/geometry/fitting.py`
- Create: `projects/shinrai/factory/drawing_pipeline/tests/test_geometry_fitting.py`
- Create: `projects/shinrai/factory/drawing_pipeline/tests/test_geometry_functions_are_named.py`

**Interfaces:**

```python
# fitting.py
FITS: dict[str, callable]

def circle(points) -> dict
    # points: (N, 2) float
    # N < 3  → empty (ok=False, residual=inf, center/radius absent)
    # else Taubin SVD:
    #   center: (2,) float64
    #   radius: float
    #   residual: RMS geometric |‖p-c‖ − R|
    #   ok: True
    #   kind: "circle"

def line(points) -> dict
    # N < 2 → empty
    # else TLS via SVD of centered points:
    #   point: centroid
    #   direction: unit tangent
    #   normal: unit normal
    #   residual: RMS | (p − point) · normal |
    #   ok: True
    #   kind: "line"

def fit(kind: str, points) -> dict
    return FITS[kind](points)   # KeyError on typo
```

Taubin SVD (Chernov): centre the points; `Z = x²+y²`; `Z0 = (Z − mean(Z)) / (2√mean(Z))`; SVD of `[Z0, x, y]`; smallest right singular vector `(A, B, C)`; recover

```
a = A / (2√mean(Z))
centre_local = (−B/(2a), −C/(2a))
radius = √(B²+C²−4a·(−mean(Z)·a)) / |2a|
centre = centre_local + centroid
```

If `|a|` is numerically zero the points are a line: return the empty circle (`ok=False`), not a huge radius. Dispatch: `{True: recover, False: empty}`.

TLS line: `vh[-1]` of the centered `(N, 2)` SVD is the normal; tangent is `vh[0]`.

**Steps:**

- [x] **Step 1: Write the failing tests**

```python
# tests/test_geometry_fitting.py
"""§4.3 / build order 5a — exact fit owns the number; residual is confidence."""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry.fitting import circle, fit, line


def _ring(center, radius, n=200, span=(0.0, 2 * np.pi)):
    t0, t1 = span
    theta = np.linspace(t0, t1, n, endpoint=False)
    return np.column_stack(
        (center[0] + radius * np.cos(theta), center[1] + radius * np.sin(theta))
    )


def test_taubin_recovers_a_circle_to_subpixel():
    center = np.array([100.3, 80.7])
    radius = 42.5
    out = circle(_ring(center, radius))
    assert out["ok"] is True
    assert out["kind"] == "circle"
    assert np.linalg.norm(out["center"] - center) < 1e-6
    assert abs(out["radius"] - radius) < 1e-6
    assert out["residual"] < 1e-9


def test_taubin_recovers_an_incomplete_arc():
    """Kåsa is biased on short arcs; Taubin is the reason this stage exists."""
    center = np.array([50.0, 60.0])
    radius = 30.0
    out = circle(_ring(center, radius, n=80, span=(0.0, np.pi / 2)))
    assert out["ok"] is True
    assert np.linalg.norm(out["center"] - center) < 0.5
    assert abs(out["radius"] - radius) < 0.5


def test_residual_rises_with_noise():
    rng = np.random.default_rng(0)
    base = _ring((80.0, 90.0), 25.0)
    noise = rng.normal(0.0, 1.0, base.shape)
    r0 = circle(base)["residual"]
    r1 = circle(base + 0.5 * noise)["residual"]
    r2 = circle(base + 2.0 * noise)["residual"]
    assert r0 < r1 < r2


def test_fewer_than_three_points_is_an_empty_circle():
    out = circle(np.array([[0.0, 0.0], [1.0, 0.0]]))
    assert out["ok"] is False
    assert out["residual"] == np.inf


def test_collinear_points_are_not_a_huge_circle():
    pts = np.column_stack((np.linspace(0, 10, 20), np.zeros(20)))
    out = circle(pts)
    assert out["ok"] is False


def test_tls_recovers_a_line_and_its_residual_rises_with_noise():
    direction = np.array([3.0, 1.0])
    direction = direction / np.linalg.norm(direction)
    origin = np.array([10.0, 20.0])
    t = np.linspace(-40.0, 40.0, 100)
    base = origin + t[:, None] * direction
    clean = line(base)
    assert clean["ok"] is True
    assert clean["kind"] == "line"
    assert abs(clean["direction"] @ direction) > 0.999
    assert abs(clean["normal"] @ direction) < 1e-6
    assert clean["residual"] < 1e-9
    rng = np.random.default_rng(1)
    noise = rng.normal(0.0, 1.0, base.shape)
    r1 = line(base + 0.3 * noise)["residual"]
    r2 = line(base + 1.5 * noise)["residual"]
    assert clean["residual"] < r1 < r2


def test_fit_dispatches_by_name_and_typos_are_keyerror():
    pts = _ring((0.0, 0.0), 5.0, n=40)
    assert fit("circle", pts)["ok"] is True
    assert fit("line", pts[:10])["kind"] == "line"
    with pytest.raises(KeyError):
        fit("ellipse", pts)
```

```python
# tests/test_geometry_functions_are_named.py
from drawing_pipeline.geometry import FUNCTIONS, call
import pytest

def test_stage3_starts_as_a_named_table():
    assert tuple(FUNCTIONS) == ("fitting.circle", "fitting.line")

def test_unknown_name_is_keyerror():
    with pytest.raises(KeyError):
        call("fitting.ellipse")
```

- [x] **Step 2: Run tests, confirm RED** (import error / not implemented)

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_geometry_fitting.py tests/test_geometry_functions_are_named.py -q
```

Expected: collection or import failure.

- [x] **Step 3: Implement `fitting.py` + `geometry/__init__.py`** as specified. Numpy only. No OpenCV.

- [x] **Step 4: Run tests, confirm GREEN**

Same pytest command. All fitting tests pass.

- [x] **Step 5: Regression — Stage 2 + 0c still green, ocr import still cv2-free**

```
uv run pytest tests/test_ocr_functions_are_named.py tests/test_geometry_fitting.py tests/test_geometry_functions_are_named.py -q
```

`test_importing_the_ocr_package_does_not_load_linear8` must still pass. Geometry is a sibling package, not imported by `ocr`.

---

### Task 2: Geometry engine — many proposals, one kept fit

**Files:**
- Create: `drawing_pipeline/geometry/engine.py`
- Create: `tests/test_geometry_engine.py`
- Modify: `geometry/__init__.py` — add `"engine.measure"`

**Interfaces:**

```python
def measure(candidates: tuple[dict, ...]) -> tuple[dict, ...]:
    """Each candidate is {kind, points, producer}.
    Fit every candidate. Drop ok=False. Dedup by (kind, quantized centre).
    Keep lowest residual. Return frozen entity dicts.
    """

ENTITIES[kind] = fitting.fit   # dict, not if/elif
```

**Tests:**
- Two Hough seeds on the same ring, one noisier point set → one circle, residual of the cleaner set.
- A circle candidate whose points are collinear → dropped (`ok=False`), not stored with a fabricated radius.
- Unknown `kind` → `KeyError`.
- Empty candidates → `()`.

Do not call Qwen. Do not read OCR.

---

### Task 3: Outline — four producers always run

**Files:** `geometry/outline.py`, `tests/test_geometry_outline.py`

Producers (dict, every key always invoked):

| Key | Input | Empty when |
|---|---|---|
| `raster` | Stage 1b `binary` / thick-ink | blank page → `()` |
| `vector` | Stage 1 `vector_segments` | raster image → `()` |
| `learned` | weights on disk | missing weights → `()` |
| `attention` | encoder | missing encoder → `()` |

**Tests:**
- Raster rectangle (thick ink) produces a closed outline polyline; vector producer returns `()` when `segments=()`.
- All four keys present on the result even when three are empty (the empty-set law).
- Learned / attention stubs return `()` with no files on disk — not an exception, not a gray-ink fallback.

Outline numbers (bounding box in px) come from a fit on the polyline, not from a model box.

---

### Task 4: Holes — Hough proposes, Taubin owns; Test 5

**Files:** `geometry/holes.py`, `tests/test_geometry_holes_no_fabricated_diameter.py`

```python
def measure(gray, *, edge_points_by_seed) -> tuple[dict, ...]:
    # Hough (or injected seeds in tests) → points → fitting.circle
    # stored: center_px, radius_px, residual, producer, status="proposed"
    # NEVER: diameter_mm, radius_mm, px_per_mm
```

**Test 5 (must ship a mutant):**
- Visible circles, no OCR dimension in the fixture.
- Assert each hole has `radius_px` and `center`.
- Assert `'diameter_mm' not in hole` and `'radius_mm' not in hole`.
- `status == "proposed"`.
- Mutant: if someone copies Hough's integer radius into `diameter_mm`, the test goes red.

opencv-contrib extra detectors: try import; missing → `()`. Not a branch that swaps in gray.

---

### Task 5: Primitives + scale (still pixels)

**Files:** `geometry/primitives.py`, `geometry/scale.py`, tests.

- Lines: TLS on ink spans (dimension lines, extension lines, part edges).
- Arcs: Taubin on incomplete edge chains (same fitter as holes; a hole is a full circle, an arc is a span).
- `scale.read(ocr_regions) -> {px_per_mm: None, source: None}` until a `尺度 1:N` token exists, then `source: "printed_scale"` and `px_per_mm = dpi / 25.4 / N`.
- Test 16 fixture: a page whose only scale evidence is `尺度 1:3` and no dimension line → `px_per_mm` set, `source == "printed_scale"`.
- A page with neither printed scale nor a bound dimension → `px_per_mm is None`. **Never** `width_px / guessed_mm`.

---

### Task 6: Spatial (5c)

**Files:** `geometry/spatial.py`

Hough line pool, vanishing-point cluster (empty if <2 dominant directions — isometric / freehand), table/grid as a set of TLS lines. Recorded, not used to invent holes. Tests: synthetic ruled grid → N lines, residual < 1 px; a blank page → `()`.

---

### Task 7: Links (5d)

**Files:** `geometry/links.py`

Witness / extension / arrow geometry that **points at** a Stage 2 region. Output is `{region_id, target_kind, geometry_id}` candidates for Stage 4 to consume. Stage 3 does not write `diameter = 12`. Tests: an extension line from a circle to a `φ12` bbox links them; a nearby unrelated `t3.2` is not linked.

---

### Task 8: Colour (5e)

**Files:** `geometry/annotations.py`

Highlighter / red-pen / redaction as regions with `kind` in `{customer_emphasis, correction, redaction, price}`. Colour is never merged into ink. Tests: a yellow overlay on a dimension is `customer_emphasis` covering that region; the underlying ink geometry is unchanged.

---

### Task 9: Freehand (5f) — Test 17 geometry half

**Files:** `geometry/freehand.py`

Stroke-graph outline on a non-closed hand rectangle; dot-blob holes Hough cannot see → Taubin on blob edge points. `sheet_style: "hand_drawn"` is **recorded**, never dispatched on (the same producers run). Boxed `×4` is Stage 2 OCR; this slice only has to leave the box as a region, not parse quantity.

Full Test 17 (5 parts, bundle segments) needs Stages 4–8. This task gates the geometry half only.

---

## Follow-on (not this plan's build)

| Slice | Why it waits |
|---|---|
| 5b-ii learned (YOLO/RT-DETR, DeepHough, FCNN, LF-Net/SuperGlue, DeepLSD, CTW) | Weights + GPU lease; propose-only; empty set is already the contract from Task 3 |
| 5b-iii attention (Pico-Det, Qwen encoder, CLIP) | Same; Qwen **encoder features**, never a Qwen number |
| Stage 4 evidence / builder | Binds `φ12` onto the circle from Task 1; Test 1 completes there |
| Dual 69 | Measurement. Do not block 5a on it. |

## Verification (after each task)

```
cd projects/shinrai/factory/drawing_pipeline
uv run pytest tests/test_geometry_fitting.py tests/test_geometry_functions_are_named.py tests/test_ocr_functions_are_named.py -q
```

After Task 4, add the Test 5 file. After all classical tasks:

```
uv run pytest tests/ -q
```

drawing_pipeline full suite green. linear8 suite untouched unless a test is accidentally imported.

## Ledger

Append a dated Stage 3 block to [`docs/factory/DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md`](../../factory/DRAWING-PIPELINE-COMBINED-REPORT-2026-09-17.md) when a task's pytest is green. Update the scoreboard row `5a–5f` as slices land. Do not open a new report.
