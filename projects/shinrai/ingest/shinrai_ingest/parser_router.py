"""Native document router (document-first RAG, Stage 1).

Routes by REAL file extension to native format parsers (python-docx, openpyxl,
xlrd for legacy .xls, csv, markdown) and delegates EVERYTHING else — PDF, images, pptx, plain text,
unknown/extensionless — to the LiteParse lane VERBATIM (the fallback). It
implements the ``interfaces.TextParser`` protocol, so ``server.py``'s
``text_parser`` seam (and the health-wedge DI test) keep working unchanged: the
router simply IS a TextParser.

Doctrine:
- **Fail-closed for owned formats.** A native parser that cannot read its file
  raises ``GuardRejection`` (→ 422). We do NOT silently fall back to LiteParse
  for a format we own — that would mask a corrupt upload AND re-run the very
  LO→PDF funnel this router exists to retire.
- **Fallback is verbatim.** Non-owned extensions reach ``LiteParseTextParser``
  exactly as before (PDF spine, image OCR, native pptx, plain-text family) —
  zero behavior change for those lanes.
- **Output shape is unchanged.** Native parsers emit the same ``ParsedDocument``
  the LiteParse lane emits today; the section tree is a Stage-2 additive layer.
"""
from __future__ import annotations

from shinrai_ingest.adapters.liteparse_text import LiteParseTextParser
from shinrai_ingest.interfaces import TextParser
from shinrai_ingest.parsers.csv import CsvParser
from shinrai_ingest.parsers.docx import DocxParser
from shinrai_ingest.parsers.markdown import MarkdownParser
from shinrai_ingest.parsers.xls import XlsParser
from shinrai_ingest.parsers.xlsx import XlsxParser
from shinrai_ingest.types import ParsedDocument


def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


class ParserRouter:
    """A TextParser that dispatches by extension to native parsers, else LiteParse.

    ``fallback`` is injectable for tests; production uses a real
    ``LiteParseTextParser`` (env-wired OCR url via its own __init__).
    """

    def __init__(self, fallback: TextParser | None = None) -> None:
        self._fallback: TextParser = fallback or LiteParseTextParser()
        # The pictures inside a Word / Excel file are read by the same OCR lane the fallback owns (one reader per document:
        # the budgets are per document). A fallback without one (a test double) means no pictures are read.
        images = getattr(self._fallback, "new_image_reader", None)
        self._native: dict[str, TextParser] = {
            "docx": DocxParser(image_reader_factory=images),
            "xlsx": XlsxParser(image_reader_factory=images),
            "xls": XlsParser(xlsx_parser=XlsxParser(image_reader_factory=images)),
            "csv": CsvParser(),
            "md": MarkdownParser(),
            "markdown": MarkdownParser(),
        }

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        parser = self._native.get(_ext(filename))
        if parser is not None:
            # GuardRejection (bad upload) and any other error propagate to the
            # server's fail-closed handlers — never masked by a fallback.
            return parser.parse(data, filename)
        return self._fallback.parse(data, filename)
