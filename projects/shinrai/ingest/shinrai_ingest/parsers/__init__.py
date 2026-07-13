"""Native format parsers (document-first RAG, Stage 1).

Each parser implements ``interfaces.TextParser`` (``parse(data, filename) ->
ParsedDocument``) for ONE format family, replacing the LibreOffice→PDF funnel
with direct, structure-preserving extraction:

    docx     → python-docx   (paragraphs + tables, reading order)
    xlsx     → openpyxl       (each worksheet = one page)
    csv      → csv (stdlib)   (encoding-aware, tab-separated rows)
    markdown → stdlib         (raw markdown preserved verbatim for citation)

PDF, images, pptx and plain text remain on the LiteParse lane (the router
delegates them there verbatim). These parsers produce the SAME ParsedDocument
shape the LiteParse lane produces today — Stage 1 is routing only; the section
tree lands additively in Stage 2. bbox stays null for office/text formats
(no rendered page — INGEST-PLAN TRUST law: office chunks ship bbox-null, and
that is correct, not a gap to "fix").
"""
