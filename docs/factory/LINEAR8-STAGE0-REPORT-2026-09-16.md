# Linear-8 Stage 0 report — Unlimited-OCR grounding

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
Date: **2026-09-16** · Branch: `feat/linear8-pipeline`
Spec: [`LINEAR-8-PIPELINE-2026-09-16.md`](LINEAR-8-PIPELINE-2026-09-16.md) §6 + §11 rows 0 / 0b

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

**0b — sidecar must actually answer.** `ops/unlimited-ocr-grounding-prove.py` hits a running sidecar: health, default parse has **no** `items` key, `?grounding=true` has an `items` list. Compose healthcheck added. `.env.example` forbids the `http://127.0.0.1:1` kill switch.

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
| Live `ops/unlimited-ocr-grounding-prove.py` | **exit 2** — `http://127.0.0.1:9011` connection refused on this laptop |

0b is not a code gap. The GPU container is not running here. On the WS:

1. Rebuild `shinrai-unlimited-ocr` so `grounding.py` is in the image.
2. Point `SHINRAI_UNLIMITED_OCR_URL` at `http://shinrai-unlimited-ocr:9010` (compose) or `http://127.0.0.1:9011` (host). Never `:1`.
3. `python ops/unlimited-ocr-grounding-prove.py`

Until that prove is green, Stage 2 Dual read still has one engine.

---

## Overlay fixture (what it proves)

A 400×200 white page with a blue block at `(80, 40, 180, 100)`. Convert that rectangle to 0–999, convert back, sample the centre pixel. It must be blue. The same box with Y flipped must fail. That is the same class of gate ingest already ships for LiteParse and ODL.

It does **not** prove the live model’s boxes. That is 0b, on a real `?grounding=true` answer against a known drawing PNG.

---

## Verdict

Stage 0 the parser and overlay exist and are gated. Stage 0b waits on a sidecar rebuild + a live prove. Next pipeline stage that does not need 0b is still **Stage 4 ink**. Dual read (Stage 2) needs 0b green first.
