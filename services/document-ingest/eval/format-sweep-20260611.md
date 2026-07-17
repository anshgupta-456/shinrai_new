# Ingest format sweep — 2026-06-11 (LIVE chain: BE /agent/ingest → sidecar → GBrain)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Corpus: WS `/mnt/e/ai/datasets/doc-corpus` (internal-rag SME corpus 102 JA-gov PDFs +
> multimodal fixtures + S104; manifest provenance included). Real files, real deploy.

## Per-format verdicts (after the wave-C fixes, all re-verified live)
| format | fixture | verdict | chunks |
|---|---|---|---|
| pdf JA born-digital (flyer) | 102_J_Net21_Flyer | PASS | 3 (page+bbox anchors) |
| pdf JA lease (S104 family) | S104_chintai | PASS | 13 |
| pdf EN layout-rich | doclaynet_paper | PASS | 114 |
| pdf scanned (OCR path) | cord_receipt_scanned | PASS | 1 |
| pdf form | irs_fw9_form | PASS | 64 |
| png (standalone image) | cord_receipt_sample | **PASS** (wave C2: pypdfium2 wrap → OCR lane) | ✓ |
| docx | format_contract | PASS | 1 |
| xlsx | format_budget | PASS | 1 |
| csv (EN + JA) | format_budget / synth | PASS | 1 each |
| tsv JA | synth | PASS | 1 |
| txt JA / md JA / rtf | synth | PASS | 1 each |
| html JA | synth | **PASS** (wave C: stdlib tag/script-strip → plaintext) | 1 |
| json / yaml / xml / log | synth | **PASS** (wave C: text-family plaintext lane) | 1 each |
| svg | synth | REJECTED-BY-DESIGN (forbidden ext — script-capable) | — |
| binary (.bin/.exe class) | unit | honest 415 EN+JA (was a 500) | — |

## Bulk KB seed (10 real JA-gov PDFs → corp brain, all PASS)
029_kokusaitenkai 102 · 003_h23renkei 114 · 015_h21aspsaas 180 · 058_shinrenkei 21 ·
060_shinrenkei 10 · 038_jirei_servicemodel 50 · 030_shokuryouhinhanro 97 ·
005_kanrikaikei 101 · 019_saas 42 · 039_shinrenkei 26  (≈743 chunks, searchable with
page anchors; originals stored → page render + citation bbox work on all of them)

## Findings fixed during the sweep
1. text-family formats 500'd (`liteparse unsupported file format`) → plaintext fallback
   + honest bilingual 415 for undecodable binaries.
2. png 500'd: LiteParse image lane detours via ImageMagick→PDF; IM policy blocks the PDF
   coder (no ghostscript — the AGPL gate, correct) → standalone images now wrap into a
   1px=1pt PDF via pypdfium2 and ride the normal density-gated OCR lane.
3. The banned-deps gate REFUSED two network-client drafts (httpx, urllib.request) during
   the fix — zero egress primitives in the parse tree held under pressure.

## Open (recorded, not blocking)
- OCR server intermittently fails ~25% of pages on dense scans ("error decoding response
  body") — partial-results doctrine holds; root-cause at P9·3 with the NDL OCR corpus.
- P9·3 will widen coverage with NapierOne (pptx + modern office variants) per ROADMAP-P9.
