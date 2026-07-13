"""CSV → ParsedDocument via the stdlib csv module (native; no LibreOffice).

Encoding-aware for Japanese files (Shift-JIS / EUC-JP / UTF-16 in addition to
UTF-8) — UTF-8 is tried strict first (a valid UTF-8 decode is authoritative),
then the JA legacy encodings, then a lossy UTF-8 replace as the last resort so
a mangled file never 500s. Rows render as tab-separated lines. One logical page.
"""
from __future__ import annotations

import csv as _csv
import io

from shinrai_ingest.guards import GuardRejection, scrub_nul
from shinrai_ingest.types import ParsedDocument, TextSegment

# order matters: strict UTF-8 first (authoritative when it succeeds), then the
# common Japanese legacy encodings, then UTF-16.
_ENCODINGS = ("utf-8-sig", "utf-8", "shift_jis", "euc-jp", "utf-16")


def _decode(data: bytes) -> str:
    for enc in _ENCODINGS:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


class CsvParser:
    """interfaces.TextParser for ``.csv`` (stdlib csv)."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        decoded = scrub_nul(_decode(data))
        rows: list[str] = []
        reader = _csv.reader(io.StringIO(decoded))
        try:
            for row in reader:
                cells = [scrub_nul(c).replace("\n", " ").replace("\t", " ") for c in row]
                while cells and cells[-1] == "":
                    cells.pop()
                if any(c.strip() for c in cells):
                    rows.append("\t".join(cells))
        except _csv.Error as exc:
            raise GuardRejection(
                422,
                "could not parse the .csv file",
                "csv ファイルを解析できませんでした",
            ) from exc

        text = "\n".join(rows).strip()
        segments = (
            [TextSegment(kind="page", index=0, char_start=0, char_end=len(text))]
            if text
            else []
        )
        return ParsedDocument(
            text=text,
            segments=segments,
            source_kind="text",
            page_count=1 if text else None,
            ocr_used=False,
            parser_meta={"parser": "csv", "rows": len(rows)},
        )
