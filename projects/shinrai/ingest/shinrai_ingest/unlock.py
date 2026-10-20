"""unlock.py — read a password-protected PDF with the owner's password.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Bank, depository and tax statements arrive as PDFs locked with the account holder's PAN or date of birth. The parsers cannot
read them, so they were stored as "failed". With the password the owner gives, this returns an UNLOCKED COPY of the bytes that
every later step (text, tables, OCR, render) reads like any other PDF.

How: PDFium opens the locked file with the password and its pages are imported into a fresh document. PDFium's own "save"
keeps the encryption marker, so a plain save would still be locked (measured); a fresh document has none (RC4-128, AES-128 and
AES-256 all measured: no /Encrypt left, the text identical).

The password lives in this call and nowhere else: it is not logged, not stored, not part of any error text. A file that is not
locked is returned unchanged and the password is ignored.
"""
from __future__ import annotations

import io

import pypdfium2 as pdfium

# FPDF_ERR_PASSWORD: the code PDFium reports when a document needs a password, or the one given is wrong.
_ERR_PASSWORD = 4


class WrongPassword(Exception):
    """The PDF is locked and the password does not open it."""


def is_locked(data: bytes) -> bool:
    """True when the PDF needs a password to open. A damaged file is not "locked": its own error surfaces later."""
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        return getattr(exc, "err_code", None) == _ERR_PASSWORD
    pdf.close()
    return False


def unlock_pdf(data: bytes, password: str) -> bytes:
    """An unlocked copy of a locked PDF, or `data` itself when it is not locked. Raises WrongPassword when the password fails.

    PDFium is not thread-safe: the caller holds the server's PDFium lock (server.py `_PDFIUM_LOCK`).
    """
    if not is_locked(data):
        return data
    try:
        source = pdfium.PdfDocument(data, password=password)
    except pdfium.PdfiumError as exc:
        if getattr(exc, "err_code", None) == _ERR_PASSWORD:
            raise WrongPassword("the password does not open this PDF") from None
        raise
    try:
        target = pdfium.PdfDocument.new()
        try:
            target.import_pages(source)
            out = io.BytesIO()
            target.save(out)
            return out.getvalue()
        finally:
            target.close()
    finally:
        source.close()
