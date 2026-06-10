# Adversarial verification — P4·6 (the doc-ingest sidecar)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> 5 attacker lenses (upload-edge · process-isolation · network-egress · ns/data · license/supply-chain),
> each finding independently adjudicated by a refutation pass against the actual code. **20 raised →
> all survived refutation** (no false positives; several were duplicate views of the same defect from
> different lenses). The distinct, in-our-control defects are FIXED below; the rest are recorded as
> defense-in-depth / GA items with explicit reasoning. Workflow: w40nil470.

## Confirmed + FIXED (code, with regression gates)
1. **Zip-bomb guard fail-open via non-PK prefix (MEDIUM, DoS).** `check_zip_bomb` gated the entire
   pre-expand inspection (5000-member / 200MB-decompressed caps) behind `data.startswith(b"PK")`.
   ZIP is tail-anchored (readers find the EOCD from the end), so prepending any junk byte skips the
   guard while LibreOffice still expands the bomb through the office funnel.
   **FIX:** always attempt `zipfile.ZipFile` inspection; `BadZipFile` → not-a-zip passes through.
   Gate: `test_adversarial_fixes.py::test_zip_bomb_caught_even_with_non_pk_prefix`.

2. **The HIGH pixel-budget fix was DEAD on the live path (MEDIUM, DoS).** `check_pixel_budget` had
   one call site — `screenshot_pages`, which no route invokes. The live `/ingest` → `parse()` path,
   where LiteParse rasterizes scanned/low-density pages at the OCR dpi, was unguarded: a huge-MediaBox
   PDF (tiny on disk) renders to a multi-hundred-MPix bitmap → OOM.
   **FIX:** `liteparse_text._guard_pdf_pixels()` checks page-count + per-page pixel budget at the OCR
   dpi BEFORE the native render, called at the top of `parse()` for PDFs.
   Gate: `test_server_e2e.py::test_huge_mediabox_rejected_on_live_ingest_path` (413 at the route).

3. **NUL bytes survived into `tables[].cells` (LOW, hygiene invariant).** `scrub_nul` covered table
   markdown/raw_text but not the structured `rows[][]` cells — Postgres TEXT rejects 0x00 downstream.
   **FIX:** scrub each cell in `tables_from_odl_json`. Gate: `test_adversarial_fixes::test_nul_scrubbed_from_table_cells`.

4. **OCR engine shared, non-thread-safe across concurrent requests (MEDIUM, cross-tenant corruption).**
   The OCR server held one PaddleOCR predictor per language and called `.ocr()` concurrently; the
   predictor carries mutable per-call state → cross-request (cross-tenant) result corruption.
   **FIX:** a per-engine `threading.Lock` serializes `.ocr()`; engine construction guarded too.

5. **OCR `language` → runtime model download = egress (MEDIUM, on-prem invariant #4 / C5).** Any
   non-baked language code made PaddleOCR fetch a model at runtime — an egress violation that also
   grew an unbounded engine cache.
   **FIX:** `ALLOWED_PADDLE_LANGS` allowlist (default `japan,en`, the baked set) → non-baked codes
   rejected 400, never constructed.

6. **No heap cap / no concurrency bound on ODL JVM spawns (MEDIUM, DoS).** A fresh JVM per call with
   no `-Xmx` and unbounded fan-out → concurrent uploads exhaust host memory.
   **FIX:** `-Xmx` (env `SHINRAI_ODL_XMX`, default 1024m) + a process-wide `threading.Semaphore`
   (env `SHINRAI_ODL_CONCURRENCY`, default 2) around the spawn.

7. **`tenant_id` accepted control/ANSI chars → log injection (LOW).** The guard rejected only
   CR/LF/NUL. **FIX:** reject all C0/C1 control chars + DEL (ord<0x20 or 0x7F–0x9F).
   Gate: `test_adversarial_fixes::test_ns_rejects_control_chars`.

8. **Ghostscript exclusion was a no-op (`apt-get remove … || true`) (LOW, AGPL gate).**
   **FIX:** a build-time assertion that fails the image if real ghostscript appears.
   ⚠️ **Follow-up self-catch:** the first assertion regex `libgs` was too broad — it matched the base
   image's `libgssapi-krb5-2` (Kerberos, MIT) and falsely failed the build, which nearly led to
   dropping LibreOffice/ImageMagick. Verified on the WS that the REAL `ghostscript`/`libgs10` packages
   are a *Recommends* excluded by `--no-install-recommends` (NOT installed even with LO+IM present).
   Tightened the assertion to match package identity (`ghostscript|libgs[0-9]+|libgs-common`,
   word-bounded). The office/image funnel STAYS; the image is AGPL-clean. Lesson: a too-broad license
   grep is itself a defect — assert on package identity, not a substring.

9. **License manifest disagreed with the actual ODL 2.4.7 JAR (MEDIUM, GA license correctness).**
   Claimed BouncyCastle (NOT in the JAR); omitted use-restricted **JJ2000** + EDL-1.0/EPL/Blue-Oak/
   ISC/PSF. Also: opencv ×3 wheels (LGPL FFmpeg) unlisted, fonts-noto-cjk (OFL-1.1) unlisted,
   liteparse wheel metadata is MIT (not "cosmetic") and ships no license text + vendors PDFium/
   tesseract natives.
   **FIX:** manifest rewritten against the JAR's own authoritative
   `META-INF/THIRD_PARTY/THIRD_PARTY_LICENSES.md` (verified by listing the installed JAR); opencv,
   fonts, liteparse-natives, and the JJ2000 GA-review flag added; BouncyCastle removed.

## Recorded as defense-in-depth / GA-hardening (reasoned, not silently dropped)
- **ImageMagick ImageTragick-class coders (MEDIUM).** The office/image funnel could reach dangerous
  delegates. **Mitigated** by a Dockerfile `policy.xml` edit disabling HTTP(S)/URL/FTP/MSL/EPHEMERAL/
  PS/EPS/PDF/XPS coders. Full coverage validated at the WS image build (P4·6 step 8 WS gate).
- **LiteParse OCR client follows redirects, no host allowlist / size cap (LOW, SSRF on the OCR seam).**
  We own BOTH ends on the compose-internal network; `SHINRAI_OCR_URL` is operator-set, not user input.
  A hardened OCR client is a vendored-Rust change — deferred to a LiteParse bump (VENDOR-tracked).
- **Upload size enforced after spooling (LOW).** FastAPI spools to a bounded temp file; the 20MB cap
  applies post-read. The caller is the trusted key-gated BE on loopback. A streaming Content-Length
  pre-check is a P8 hardening item.
- **OCR transitive deps unpinned (MEDIUM, supply-chain).** Top-level pins only; PaddleOCR drags ~18
  unpinned transitives. GA fix: `pip freeze` → hash-pinned lock. Tracked in the manifest + P8.

## Gates after fixes
- Mac: `uv run pytest` **93/93** (incl. the new `test_adversarial_fixes.py` + the live-path
  huge-MediaBox 413). Mutants A–H still RED-verified (step 9).
- WS: image rebuild + the real-engine eval re-run after these fixes (see STATUS.md for numbers).
