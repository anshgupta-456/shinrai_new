# THIRD-PARTY-LICENSES — shinrai-ingest sidecar
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> GA shipping condition (INGEST-PLAN A3/C3 of the G0 license gate): this manifest ships with the SKU.
> **Re-audit rule (A4/C4): on EVERY `opendataloader-pdf` version bump, re-run `unzip -l` on the fat JAR
> + a license scan before merging the pin change.** 2.4.7 audited clean 2026-06-10 (G0, workflow wpd7v7t2w).

## Python (direct, exact-pinned in pyproject.toml)
| Package | Version | License |
|---|---|---|
| liteparse | 2.0.7 | **Apache-2.0** per the repo's LICENSE file. ⚠️ The installed WHEEL's metadata declares **MIT** and ships no license text (adversarial-verify finding) — so for the SHIPPED artifact, record Apache-2.0 from the source repo AND carry the wheel's MIT claim; reconcile with upstream before GA. The wheel vendors native **PDFium** (BSD-3-Clause) + **tesseract-rs/Tesseract** (Apache-2.0) — recorded here since the wheel omits them. |
| opendataloader-pdf | 2.4.7 | Apache-2.0 (top-level; see JAR section below) |
| pypdfium2 | 5.9.0 | Apache-2.0 OR BSD-3-Clause (binding: PDFium BSD-3-Clause) |
| fastapi | 0.136.3 | MIT |
| uvicorn | 0.49.0 | BSD-3-Clause |
| python-multipart | 0.0.32 | Apache-2.0 |
| pillow | 12.2.0 | MIT-CMU (HPND successor) |
| xlrd | 2.0.2 | BSD-3-Clause (pure Python, no network code; reads legacy `.xls` only — added 2026-10-15 so `.xls` no longer needs LibreOffice) |
| pytest (dev) | 9.0.3 | MIT |
| httpx (dev) | 0.28.1 | BSD-3-Clause |

## OCR server lane (separate image — ocr-server/)
| Package | Version | License | Note |
|---|---|---|---|
| paddleocr | 2.10.0 | Apache-2.0 | pinned |
| paddlepaddle | 3.3.1 | Apache-2.0 | pinned |
| PaddleOCR japan det/rec/cls models | baked at image build | Apache-2.0 | zero runtime egress (C5) |
| opencv-python / opencv-contrib-python / opencv-python-headless | 4.13.0.92 | Apache-2.0 (OpenCV) | **pulled transitively by paddleocr**. The prebuilt wheels bundle FFmpeg (LGPL-2.1) + OpenSSL. On-prem-internal use only; if redistributed, the LGPL FFmpeg dynamic-link terms apply — GA review item. |
| shapely / pyclipper / scikit-image / lmdb / numpy / pillow (transitive) | resolved at build | BSD/MIT/HPND | see note below |

> ⚠️ **Transitive pinning gap (adversarial-verify finding, GA item):** the OCR image's
> `requirements.txt` exact-pins only the top-level packages; PaddleOCR drags in ~18 unpinned
> transitives (opencv ×3, shapely, scikit-image, lmdb, …). For a shipped on-prem image, lock them:
> build once, `pip freeze > ocr-server/requirements.lock.txt`, and install from the lock (hash-pinned).
> Tracked for GA hardening (P8); the image is built on the WS from a controlled base meanwhile.

## Embedded in the OpenDataLoader-PDF 2.4.7 fat JAR (shipped UNMODIFIED, invoked subprocess-only)
**AUTHORITATIVE source = the JAR's own `META-INF/THIRD_PARTY/THIRD_PARTY_LICENSES.md` + `licenses/`
directory** (verified by listing the installed JAR, 2026-06-10). This table reflects the license
files ACTUALLY present in the 2.4.7 JAR — do not hand-edit it to disagree with the JAR; re-list on
every bump (C4). Package roots observed: `org/apache` (PDFBox, commons-cli), `com/fasterxml`
(Jackson), `org/mozilla` (Rhino), `net/sf/saxon` (Saxon), `org/verapdf` (veraPDF), `javax/activation`
+ `javax/xml` + Jakarta (JAXB/Activation), `okhttp3` (OkHttp), `org/xmlresolver`, `org/jetbrains`
(annotations), FastDoubleParser.
| License (file present in the JAR) | Components |
|---|---|
| Apache-2.0 (`META-INF/LICENSE`) | ODL, PDFBox, Jackson, commons-cli, OkHttp, JetBrains annotations |
| MPL-2.0 | veraPDF (Greenfield; elected UPSTREAM by Hancom — not a SHINRAI self-election), Rhino, Saxon |
| CDDL-1.1 + EDL-1.0 | JAXB, Jakarta Activation, jakarta.xml.bind |
| **LICENSE-JJ2000** | JJ2000 JPEG-2000 codec (PDFBox dependency) — **USE-RESTRICTED license; GA legal review required before redistribution** (was omitted from the prior manifest; adversarial-verify finding) |
| EPL-1.0 / EPL-2.0 | (transitive build/test tooling retained in the fat JAR) |
| BSD-2-Clause / BSD-3-Clause | xmlresolver, misc |
| Blue-Oak-1.0.0 | (annotation/util) |
| PSF-2.0 | (python-derived util) |
| ISC / MIT | misc |
| Plexus Classworlds License | classworlds launcher |

> Correction (adversarial-verify): the prior table claimed **BouncyCastle** — it is NOT in the 2.4.7
> JAR (no `org/bouncycastle` root). Removed. JJ2000 (use-restricted) added.

## Subprocess tools + fonts (container-installed)
| Tool | License | Note |
|---|---|---|
| default-jre-headless (OpenJDK) | GPL-2.0 + Classpath Exception | JVM for the ODL JAR; subprocess only |
| LibreOffice | MPL-2.0 | office→PDF funnel (LiteParse-managed, throwaway profiles) |
| ImageMagick | ImageMagick License (Apache-style) | image→PDF funnel; dangerous coders disabled via policy.xml (Dockerfile) |
| fonts-noto-cjk | **SIL OFL-1.1** | CJK rendering (was omitted — adversarial-verify finding) |
| **ghostscript** | — | **ASSERTED ABSENT** at build time. It is a *Recommends* of LibreOffice/ImageMagick, excluded by `--no-install-recommends` (verified: `ghostscript`/`libgs10` are NOT installed even with both present). The Dockerfile assertion matches the REAL packages (`ghostscript\|libgs[0-9]+\|libgs-common`), NOT a bare `libgs` substring — that earlier hit `libgssapi-krb5` (Kerberos, MIT) and was a false positive. |
| **ghostscript** | — | **ASSERTED ABSENT** at build time (AGPL — Dockerfile fails the build if present; replaces the old no-op `remove \|\| true`) |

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
