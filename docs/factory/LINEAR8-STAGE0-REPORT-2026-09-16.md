# Linear-8 Stage 0 report — Unlimited-OCR grounding

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-17** · Branch: `feat/linear8-pipeline`
Spec: [`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md) §6 + §11 rows 0 / 0b
> **Numbering note.** "Stage 0" here is **[Linear-8](LINEAR-8-PIPELINE-2026-09-16.md)** numbering, which is
> **superseded**. The spec of record is
> **[`DRAWING-PIPELINE-SPEC-2026-09-16.md`](DRAWING-PIPELINE-SPEC-2026-09-16.md)**, where this work is
> **build-order step 0 (a prerequisite, not a stage)**. The full stage mapping is in the LINEAR-8 banner. Build new work from the spec of record.

This is sidecar work, not a ninth pipeline stage. Raster (Stage 1) does not call it. Dual read (Stage 2) does.

---

## What shipped

**0 — parse the boxes the model already emits.** Default `POST /v1/parse` is unchanged: `{markdown}` only, tags stripped. `POST /v1/parse?grounding=true` returns the same clean markdown plus `items: [{text, bbox, label, page, coord_space}]`.

Code:

- `projects/shinrai/ingest/unlimited-ocr/grounding.py` — tag parse + `x / 999 * page_width` (upstream `modeling_unlimitedocr.py`)
- `projects/shinrai/ingest/unlimited-ocr/overlay.py` — render-verified overlay
- `projects/shinrai/ingest/unlimited-ocr/server.py` — query param, grounding prompt `<|grounding|>`, health advertises `"grounding": true`
- `projects/shinrai/ingest/tests/test_uocr_grounding.py`

**Coordinate space.** Boxes are **0–999 over the page the caller sent**, converted to that page’s pixels. They are not pixels on the internal 1024 resize. `coord_space` on every item is `norm_999`. A Y-flip mutant fails the overlay test.

**0b — sidecar must actually answer.** `ops/unlimited-ocr-grounding-prove.py` hits a running sidecar: health, default parse has **no** `items` key, `?grounding=true` has an `items` list. Compose healthcheck requires `grounding: true`. `deploy/product/.env.example` sets `SHINRAI_UNLIMITED_OCR_URL=http://shinrai-unlimited-ocr:9010` (never `:1`). On 206 the live process is venv uvicorn `:9011` (CUDA 12.9 image vs driver 12.0).

**0c — `runtime/` (§7A), 2026-09-17.** Lives at `projects/shinrai/factory/drawing_pipeline/` as the spec module tree names it (not under Linear-8). Five modules: `fingerprint.py` · `canary.py` · `cache.py` · `lease.py` · `isolate.py`, wrapped by `envelope.run_job`. IR unknown-literal carry is `ir/engineering_ir.py` until the kernel tree is in this checkout.

```python
from drawing_pipeline.runtime import run_job, ResultCache
envelope = run_job(job_id, compute, cache=cache, probes=probes, canary_runner=canary, lease_dir=lease)
# envelope["suspect"] is True when before/after canaries disagree
# envelope["result"] is what test_same_input_same_output diffs, byte for byte
```

---

## Callable

```python
from grounding import parse_items, parse_response, norm_999_to_page_px

items = parse_items(raw_markdown, page_sizes=((2338, 1654),))
body = parse_response(raw_markdown, page_sizes=((2338, 1654),), grounding=True)
# body["items"][0]["bbox"]  →  page-pixel [x0, y0, x1, y1]
```

HTTP (after the sidecar is rebuilt and up):

```bash
curl -sS -F file=@page_01.png "http://127.0.0.1:9011/v1/parse"
# {"markdown": "<PAGE>\n..."}   — no items

curl -sS -F file=@page_01.png "http://127.0.0.1:9011/v1/parse?grounding=true"
# {"markdown": "<PAGE>\n...", "items": [{"text": "...", "bbox": [...], "label": "text", "page": 1, "coord_space": "norm_999"}]}
```

---

## Gates

| Gate | Result |
|---|---|
| Unit tests `test_uocr_grounding.py` | **15 passed** |
| Overlay lands on known ink | **pass** (blue rectangle; Y-flip does not land) |
| Default `/v1/parse` has no `items` | **pass** (TestClient, model stubbed) |
| `?grounding=true` returns items | **pass** (TestClient, model stubbed) |
| Live `ops/unlimited-ocr-grounding-prove.py` | **exit 0** on 206 (`http://127.0.0.1:9011` and from this laptop `http://192.168.30.206:9011`) |
| `drawing_pipeline` 0c suite | **10 passed** — `test_same_input_same_output` (incl. fresh process) · canary disagreement → SUSPECT · unknown literal does not null IR · killed run resumes identically · lease waits · down probe stays in the fingerprint |

0b is green on the box. Dual read from this laptop uses `--uocr-url http://192.168.30.206:9011`. A 69-file Dual read has **not** been re-run yet.

---

## Overlay fixture (what it proves)

A 400×200 white page with a blue block at `(80, 40, 180, 100)`. Convert that rectangle to 0–999, convert back, sample the centre pixel. It must be blue. The same box with Y flipped must fail. That is the same class of gate ingest already ships for LiteParse and ODL.

It does **not** prove the live model’s boxes. That is 0b, on a real `?grounding=true` answer against a known drawing PNG.

---

## Verdict

The drawing-spec 0-band is complete: **0** overlay, **0b** live sidecar, **0c** runtime spine. Next work numbered from this document is **step 2** (`page_renderer.py` / `preprocess.py` fields) and the rest of READ — not a ninth Linear-8 stage. Dual read can send both engines; the 69-run that scored uocr 0/0 predates the sidecar.
