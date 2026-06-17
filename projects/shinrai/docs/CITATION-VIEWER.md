# Citation viewer — quote highlights in source PDFs

SHINRAI citations carry a **page + quoted excerpt** from the retrieved chunk. The UI does not draw bounding-box overlays on rasterized pages.

## Pattern (Mike-style, native implementation)

1. **BE** — `groundInBrain` maps each GBrain hit to `AnswerCitation.quote` (chunk `content`, clipped to 800 chars).
2. **FE** — `CitationDocPanel` shows:
   - `RelevantQuotes` — the quoted text above the viewer
   - `DocView` — pdf.js renders the stored original via `GET /agent/files/:id/content`
3. **Highlight** — `highlightQuote()` fuzzy-matches the quote against the PDF text layer (Unicode letter/digit aware for JA+EN), wraps spans in `.pdf-text-highlight` (blue `rgba(37, 99, 235, 0.2)`).

## Key files

| File | Purpose |
|------|---------|
| `frontend/src/lib/citations/highlightQuote.ts` | Quote → text-layer highlight |
| `frontend/src/components/sources/DocView.tsx` | PDF viewer + zoom + scroll-to-highlight |
| `frontend/src/components/sources/RelevantQuotes.tsx` | Quote card above viewer |
| `frontend/src/components/sources/CitationDocPanel.tsx` | Combined citation evidence panel |
| `BE/src/lib/brainClient.ts` | `quote` field on citations |
| `events/protocol.ts` | `AnswerCitation.quote` wire shape |

## Non-PDF originals

`DocView` shows PDFs from the blob store. Office formats without a PDF rendition display the quote card only; full file preview remains on the Files page.

## Note on AGPL reference

The UX follows the [Mike](https://github.com/willchen96/mike) legal-doc assistant pattern. Mike is AGPL-3.0 — SHINRAI reimplements the technique natively; no Mike source is copied into this tree.
