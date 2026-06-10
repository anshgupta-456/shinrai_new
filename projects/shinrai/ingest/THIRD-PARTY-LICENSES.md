# THIRD-PARTY-LICENSES — shinrai-ingest sidecar
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> GA shipping condition (INGEST-PLAN A3/C3 of the G0 license gate): this manifest ships with the SKU.
> **Re-audit rule (A4/C4): on EVERY `opendataloader-pdf` version bump, re-run `unzip -l` on the fat JAR
> + a license scan before merging the pin change.** 2.4.7 audited clean 2026-06-10 (G0, workflow wpd7v7t2w).

## Python (direct, exact-pinned in pyproject.toml)
| Package | Version | License |
|---|---|---|
| liteparse | 2.0.7 | **Apache-2.0** (the repo LICENSE file governs; the upstream pyproject "MIT" string is a cosmetic mismatch — recorded per G0 A12) |
| opendataloader-pdf | 2.4.7 | Apache-2.0 (top-level; see JAR section below) |
| pypdfium2 | 5.9.0 | Apache-2.0 OR BSD-3-Clause (binding: PDFium BSD-3-Clause) |
| fastapi | 0.136.3 | MIT |
| uvicorn | 0.49.0 | BSD-3-Clause |
| python-multipart | 0.0.32 | Apache-2.0 |
| pillow | 12.2.0 | MIT-CMU (HPND successor) |
| pytest (dev) | 9.0.3 | MIT |
| httpx (dev) | 0.28.1 | BSD-3-Clause |

## OCR server lane (separate image — adapters/ocr-server)
| Package | Version | License |
|---|---|---|
| paddleocr | 2.10.0 | Apache-2.0 |
| paddlepaddle | 3.3.1 | Apache-2.0 |
| PaddleOCR japan det/rec/cls models | baked at image build | Apache-2.0 |

## Embedded in the OpenDataLoader-PDF 2.4.7 fat JAR (shipped UNMODIFIED, invoked subprocess-only)
Audited 2026-06-10 (G0). The CDDL + Rhino/Saxon entries were the ones both license agents missed —
caught by the adversary pass; do not drop them from this table.
| Component | License |
|---|---|
| PDFBox, Jackson, OkHttp, commons-cli, ODL itself | Apache-2.0 |
| veraPDF (Greenfield impl) | MPL-2.0 (elected UPSTREAM by Hancom — documented in the JAR's THIRD_PARTY_LICENSES.md; not a SHINRAI self-election) |
| Rhino | MPL-2.0 |
| Saxon | MPL-2.0 |
| JAXB, Jakarta Activation | CDDL-1.1 |
| BouncyCastle | MIT-style (Bouncy Castle licence) |

## Subprocess tools (container-installed, invoked as separate processes — no copyleft propagation)
| Tool | License | Note |
|---|---|---|
| default-jre-headless (OpenJDK) | GPL-2.0 + Classpath Exception | JVM for the ODL JAR; subprocess only |
| LibreOffice | MPL-2.0 | office→PDF funnel (LiteParse-managed, throwaway profiles) |
| ImageMagick | ImageMagick License (Apache-style) | image→PDF funnel |

## BANNED — never add (enforced by tests/test_banned_deps.py)
PyMuPDF/fitz (AGPL-3.0) · poppler/pdftoppm (GPL) · Ghostscript (AGPL) · MinerU (custom
"additional conditions") · pytesseract/bundled Tesseract path (first-use traineddata download = egress)
· google-generativeai / any cloud AI SDK (on-prem invariant #4).

## Code provenance (lifts, not deps)
- `shinrai_ingest/chunker.py` — lifted verbatim from IDEABOX internal-rag
  `backend/app/infrastructure/document_processing/chunker.py` @ 8b90cc7 (company-internal code, stdlib-only).
- `shinrai_ingest/types.py` (dataclass shapes), guards constants — ported from the same tree @ 8b90cc7.
- `adapters/odl_tables.py` walk/extract helpers — ported from internal-rag `opendataloader.py` @ 8b90cc7,
  with the SHINRAI-hardened spawn (direct child + timeout) replacing the upstream timeoutless Popen.
