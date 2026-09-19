# Linear-8 Stage 1 (Raster) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build Stage 1 of Linear-8 as a single callable that takes one drawing file and returns page PNGs + a manifest, then run that callable on all 69 customer PDFs and print the counts.

**Architecture:** `RasterStage.run(source, out_dir)` is a total function: same output shape for every input. PDFs render at 200 dpi; images become a one-page set; vector-segment extraction always runs and returns `()` for rasters. An unrenderable page contributes zero `PageRaster` rows. A separate corpus runner walks the three tier folders, calls the same function once per file, and prints a per-drawing table plus totals.

**Tech Stack:** Python 3.12, `pypdfium2` (PDF raster + path segments; not `pdftoppm` / not PyMuPDF), Pillow (image sources), pytest.

## Global Constraints

- Spec: [`docs/factory/LINEAR-8-PIPELINE-2026-09-16.md`](../../factory/LINEAR-8-PIPELINE-2026-09-16.md) Stage 1 + `PageRaster` contract.
- Working branch: `feat/linear8-pipeline`. Do not restore deleted `projects/shinrai/factory/{kernel,vision,api}`.
- DPI is **200** (ink constants were calibrated against this). Not a skip switch.
- No `if` / `elif` / ternary / `while` / `break` / `continue` in `linear8/` outside the declared allowlist (schema validation and `max`). File-type dispatch is a **total map**, not a branch.
- Absence is an empty collection: unrenderable pages → `pages=()`; raster image → `vector_segments=()`.
- Corpus is **69 files / 68 distinct hashes**, keyed by `(tier, filename)` + sha256, never filename alone (L-003). Do **not** include `cad_drawings/stl/`.
- Tiers on this machine:
  - 簡単 / easy — `cad_drawings/簡単-20260905T074322Z-1-001/簡単/` — 30 PDFs
  - 普通 / standard — `cad_drawings/普通-20260905T074324Z-1-001/普通/` — 26 PDFs
  - 複雑 / complex — `cad_drawings/複雑-20260905T074356Z-1-001/複雑/` — 13 PDFs
- `cad_drawings/` is gitignored. The runner reads it from disk; it is not committed.
- Stage 1 does not call OCR, VLM, OpenCV, or emit CAD.
- `pdftoppm` is GPL — never ship. Renderer is `pypdfium2` only.

## File map

| Path | Responsibility |
|---|---|
| `projects/shinrai/factory/linear8/pyproject.toml` | Package + deps (`pypdfium2`, `pillow`, `pytest`) |
| `projects/shinrai/factory/linear8/linear8/__init__.py` | Public exports: `PageRaster`, `RasterResult`, `RasterStage`, `raster` |
| `projects/shinrai/factory/linear8/linear8/types.py` | Frozen dataclasses |
| `projects/shinrai/factory/linear8/linear8/render.py` | Stage 1 callable |
| `projects/shinrai/factory/linear8/linear8/corpus.py` | Walk 69 files, print table + totals |
| `projects/shinrai/factory/linear8/tests/test_render.py` | Unit tests for `raster` |
| `projects/shinrai/factory/linear8/tests/test_corpus.py` | Report shape tests (synthetic folder, not the 69) |
| `projects/shinrai/factory/linear8/tests/fixtures/one_page.pdf` | Tiny vector PDF fixture |
| `projects/shinrai/factory/linear8/tests/fixtures/blank.png` | Tiny raster fixture |
| `.dev-data/linear8/stage1/` | Runtime output of the 69-run (gitignored, already via `.dev-data/`) |

---

### Task 1: Package, types, and the public callable signature

**Files:**
- Create: `projects/shinrai/factory/linear8/pyproject.toml`
- Create: `projects/shinrai/factory/linear8/linear8/__init__.py`
- Create: `projects/shinrai/factory/linear8/linear8/types.py`
- Create: `projects/shinrai/factory/linear8/linear8/render.py` (stub that raises `NotImplementedError`)
- Test: `projects/shinrai/factory/linear8/tests/test_render.py`

**Interfaces:**
- Consumes: nothing
- Produces:

```python
PageRaster(
    index: int,                 # 1-based page index
    path: Path,                 # page_01.png …
    width_px: int,
    height_px: int,
    dpi: float,                 # always 200.0
    vector_segments: tuple[tuple[float, float, float, float], ...],  # x0,y0,x1,y1 in page pixels
    rendered: bool,
)

RasterResult(
    source: Path,
    pages: tuple[PageRaster, ...],
    seconds: float,
    sha256: str,                # of source bytes
)

def raster(source: Path, out_dir: Path, *, dpi: float = 200.0) -> RasterResult: ...
class RasterStage:
    def __init__(self, dpi: float = 200.0) -> None: ...
    def run(self, source: Path, out_dir: Path) -> RasterResult: ...
```

`raster()` is a thin wrapper around `RasterStage(dpi).run(...)`. Callers and tests use `raster`. The class exists so later stages can be the same shape (`DualReadStage.run`, `InkStage.run`, …).

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
from linear8 import raster

def test_raster_is_callable():
    assert callable(raster)

def test_unreadable_source_returns_empty_pages(tmp_path: Path):
    src = tmp_path / "missing.pdf"
    result = raster(src, tmp_path / "out")
    assert result.pages == ()
    assert result.source == src
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd projects/shinrai/factory/linear8 && uv run pytest tests/test_render.py::test_raster_is_callable -q`

Expected: FAIL (package / `raster` not defined)

- [ ] **Step 3: Write types + stub**

`pyproject.toml`:

```toml
[project]
name = "shinrai-factory-linear8"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "pypdfium2>=4.30,<5",
  "pillow>=11,<12",
]

[project.optional-dependencies]
dev = ["pytest>=8,<9"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["linear8"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

`linear8/types.py`: frozen dataclasses as in Interfaces.

`linear8/render.py`:

```python
def raster(source: Path, out_dir: Path, *, dpi: float = 200.0) -> RasterResult:
    return RasterStage(dpi=dpi).run(source, out_dir)

class RasterStage:
    def __init__(self, dpi: float = 200.0) -> None:
        self.dpi = dpi

    def run(self, source: Path, out_dir: Path) -> RasterResult:
        raise NotImplementedError
```

For `test_unreadable_source_returns_empty_pages` to stay red until Task 2, keep `run` raising. Or implement only the missing-file path in Task 2.

- [ ] **Step 4: Run `test_raster_is_callable` and confirm it passes; `test_unreadable_source` still fails on `NotImplementedError`**

- [ ] **Step 5: Commit**

```bash
git add projects/shinrai/factory/linear8
git commit -m "feat(linear8): Stage 1 types and raster() signature"
```

---

### Task 2: Implement `RasterStage.run` (PDF + image, always extract vectors)

**Files:**
- Modify: `projects/shinrai/factory/linear8/linear8/render.py`
- Create: `projects/shinrai/factory/linear8/tests/fixtures/one_page.pdf`
- Create: `projects/shinrai/factory/linear8/tests/fixtures/blank.png`
- Test: `projects/shinrai/factory/linear8/tests/test_render.py`

**Interfaces:**
- Consumes: `PageRaster`, `RasterResult`, `RasterStage.run`
- Produces: real `RasterResult.pages` written as `page_01.png` …

**Handler table (total map, no `if` on file type):**

```python
_HANDLERS = {
    ".pdf": _pages_from_pdf,
    ".png": _pages_from_image,
    ".jpg": _pages_from_image,
    ".jpeg": _pages_from_image,
    ".tif": _pages_from_image,
    ".tiff": _pages_from_image,
}

def _pages_from_unknown(source, out_dir, dpi):
    return ()

# lookup is total: unknown suffix → empty page set
pages = _HANDLERS.get(source.suffix.lower(), _pages_from_unknown)(source, out_dir, dpi)
```

Missing file, unreadable PDF, or pdfium error: `_pages_from_pdf` returns `()`. That is an empty collection, not a skip branch.

`_pages_from_pdf`:
1. Open with `pypdfium2.PdfDocument`.
2. For each page index `i` in `range(len(doc))` (iteration, including zero pages):
   - render at `dpi` (`scale = dpi / 72`)
   - save `{out_dir}/page_{i+1:02d}.png`
   - extract path segments, convert from PDF points (origin bottom-left) to **page pixels** (origin top-left, same as the PNG)
   - yield `PageRaster(index=i+1, path=..., width_px=..., height_px=..., dpi=dpi, vector_segments=segs, rendered=True)`
3. Close the document.

`_pages_from_image`:
1. Open with Pillow, save `{out_dir}/page_01.png`
2. Return one `PageRaster` with `vector_segments=()` and `rendered=True`

Vector extraction **always runs** on PDFs. A scanned PDF with no paths returns `vector_segments=()` — absence, not a filter.

Béziers: chord to endpoints (same as the retired `vector_pdf.py`). Enough for later ink; not a curvature claim.

- [ ] **Step 1: Write failing tests**

```python
from pathlib import Path
from linear8 import raster

FIXTURES = Path(__file__).parent / "fixtures"

def test_pdf_writes_page_png(tmp_path: Path):
    result = raster(FIXTURES / "one_page.pdf", tmp_path)
    assert len(result.pages) == 1
    page = result.pages[0]
    assert page.index == 1
    assert page.path.name == "page_01.png"
    assert page.path.is_file()
    assert page.dpi == 200.0
    assert page.width_px > 0 and page.height_px > 0
    assert page.rendered is True
    assert result.sha256  # 64 hex chars

def test_image_is_a_one_page_set_with_empty_vectors(tmp_path: Path):
    result = raster(FIXTURES / "blank.png", tmp_path)
    assert len(result.pages) == 1
    assert result.pages[0].vector_segments == ()

def test_vector_extraction_always_returns_a_tuple(tmp_path: Path):
    result = raster(FIXTURES / "one_page.pdf", tmp_path)
    assert isinstance(result.pages[0].vector_segments, tuple)

def test_missing_file_contributes_zero_pages(tmp_path: Path):
    result = raster(tmp_path / "nope.pdf", tmp_path / "out")
    assert result.pages == ()
```

Add `one_page.pdf` as a **tiny committed PDF** (one page, a few path operators — generate once with a short Python snippet using pypdfium2 or a hand-written 1-page PDF, then freeze the bytes). `blank.png` = 32×32 white PNG.

- [ ] **Step 2: Run tests, confirm they fail**

Run: `uv run pytest tests/test_render.py -q`

Expected: FAIL on `NotImplementedError` / missing PNG

- [ ] **Step 3: Implement `RasterStage.run`**

```python
def run(self, source: Path, out_dir: Path) -> RasterResult:
    started = time.perf_counter()
    digest = _sha256_or_empty(source)
    out_dir.mkdir(parents=True, exist_ok=True)
    handler = _HANDLERS.get(source.suffix.lower(), _pages_from_unknown)
    pages = handler(source, out_dir, self.dpi)
    return RasterResult(
        source=source,
        pages=tuple(pages),
        seconds=time.perf_counter() - started,
        sha256=digest,
    )
```

`_sha256_or_empty`: missing/unreadable file → `""` (empty string, not a raised error).

- [ ] **Step 4: Run tests and confirm they pass**

Run: `uv run pytest tests/test_render.py -q`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add projects/shinrai/factory/linear8
git commit -m "feat(linear8): raster one source to page PNGs at 200 dpi"
```

---

### Task 3: Corpus runner that prints what happened on each drawing

**Files:**
- Create: `projects/shinrai/factory/linear8/linear8/corpus.py`
- Create: `projects/shinrai/factory/linear8/tests/test_corpus.py`

**Interfaces:**
- Consumes: `raster(source, out_dir) -> RasterResult`
- Produces:

```python
@dataclass(frozen=True)
class DrawingRow:
    tier: str                 # "easy" | "standard" | "complex"
    tier_ja: str              # 簡単 | 普通 | 複雑
    path: Path
    sha256: str
    pages: int
    widths: tuple[int, ...]
    heights: tuple[int, ...]
    segment_counts: tuple[int, ...]
    rendered: int             # count of pages with rendered=True
    seconds: float

@dataclass(frozen=True)
class CorpusReport:
    rows: tuple[DrawingRow, ...]
    files: int
    distinct_sha: int
    pages: int
    vector_pages: int         # pages whose segment_count > 0
    empty_page_sets: int      # files with pages == 0
    duplicate_groups: tuple[tuple[str, ...], ...]
    seconds: float

def iter_corpus(root: Path) -> tuple[tuple[str, str, Path], ...]:
    """Yield (tier, tier_ja, path) for every PDF under the three tier folders."""

def raster_corpus(root: Path, out_root: Path) -> CorpusReport:
    """Call raster() once per file. Never skip a file."""

def format_report(report: CorpusReport) -> str:
    """Human table. This is what gets printed."""
```

**Folder map (total lookup, not an if-chain):**

```python
_TIER_DIR = {
    "簡単": ("easy", "簡単"),
    "普通": ("standard", "普通"),
    "複雑": ("complex", "複雑"),
}
```

Walk `root.iterdir()`, look up the **first path component that is a key of `_TIER_DIR`**. Unknown folders (`stl/`, zips) are not in the map, so they contribute nothing — they are not visited, not rejected.

Key each drawing as `f"{tier}/{path.name}"` plus `sha256`. Filename-only is forbidden.

**Printed output (this is the deliverable the operator reads):**

```
STAGE 1 RASTER  dpi=200
root: D:\...\cad_drawings
files=69  distinct_sha=68  pages=NNN  vector_pages=NN  empty=0  seconds=SS.S

TIER      PAGES  SIZE_PX              SEGS     SEC   SHA8      FILE
easy         1  2338x1654                0   0.41  a1b2c3d4  054-260302-7031-DUY-....pdf
standard     4  3307x2339;3307x2339    12   1.02  deadbeef  013-260303-4586-HT-....pdf
...

DUPLICATES (same bytes, different paths):
  complex/900-260624-TN-YO-57500001_0001 copy.pdf
  == complex/900-260624-TN-YO-57500001_0001.pdf

EMPTY PAGE SETS (unrenderable or missing):
  (none) | or the path list
```

`format_report` **prints every row**. No cap. Cost is not a constraint.

Also write `out_root/stage1_manifest.json` with the same numbers so the next stage can read it without parsing stdout. JSON is data, not a second pipeline.

CLI:

```text
python -m linear8.corpus --root "<cad_drawings>" --out ".dev-data/linear8/stage1"
```

`__main__` in `corpus.py` calls `raster_corpus`, then `print(format_report(report))`.

- [ ] **Step 1: Write failing tests on a synthetic 3-file folder** (one PDF, one PNG, one duplicate copy). Assert `files==3`, `distinct_sha==2`, table contains both names, `empty==0`.

- [ ] **Step 2: Run, confirm fail**

- [ ] **Step 3: Implement `iter_corpus` / `raster_corpus` / `format_report`**

- [ ] **Step 4: Tests pass**

- [ ] **Step 5: Commit**

```bash
git commit -m "feat(linear8): print Stage 1 results for every corpus drawing"
```

---

### Task 4: Run Stage 1 on the real 69 and record the printed totals

**Files:**
- No new code unless the run exposes a bug in Tasks 1–3.
- Output (gitignored): `.dev-data/linear8/stage1/`
- After the run, paste the **header line + duplicate block + empty-set block** into the reply to the user. Do not commit PNGs.

**Command:**

```bash
cd projects/shinrai/factory/linear8
uv run python -m linear8.corpus --root "D:/Ansh Gupta/downloads/SHINRAI/cad_drawings" --out "D:/Ansh Gupta/downloads/SHINRAI/.dev-data/linear8/stage1"
```

**Gate (what “done” means):**

| Check | Expected |
|---|---|
| `files` | **69** |
| `distinct_sha` | **68** |
| duplicate group | the 複雑 `900-… copy.pdf` pair |
| `empty` | 0 unless a file is actually unreadable — then list it, do not retry with a fallback renderer |
| `pages` | renderer count (spec guessed ~160; the printed number is the truth) |
| each drawing | a row with pages, pixel size(s), segment counts, seconds, sha8 |
| PNGs on disk | `{out}/{tier}/{stem}/page_XX.png` matching `pages` |

If `files != 69`, fix `iter_corpus` (wrong folder, zip files counted, `stl/` leaked in). Do not “close enough”.

- [ ] **Step 1: Run the command**
- [ ] **Step 2: Read the printed header. If files ≠ 69, fix walker and re-run**
- [ ] **Step 3: Spot-check 3 PNGs exist (one per tier)**
- [ ] **Step 4: Commit only code fixes, never the PNGs**

---

## Out of scope for this plan

- Stage 2 dual OCR, Stage 4 ink, Unlimited-OCR grounding
- Wiring into `POST /jobs`
- The no-`if` lint gate as a CI script (add when `linear8/` has more than one stage, or at the end of Task 2 if cheap)
- Scoring vs `drawing_truth.json` (no millimetres exist yet)

## Spec coverage

| Spec item | Task |
|---|---|
| page PNGs @200 dpi | 2 |
| single image = one-page set | 2 |
| vector extraction always runs, empty for rasters | 2 |
| `PageRaster` fields | 1–2 |
| unrenderable → zero pages | 2 |
| page manifest on all 69 | 3–4 |
| `(tier, filename)` + hash | 3 |
| printable per-drawing results | 3–4 |
