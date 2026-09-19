"""§4.2 2a OCR-A — PaddleOCR. Named so a dump of ENGINES lists it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Wrap of `linear8.dual_ocr.parse_paddle`. No second parser.
"""

NAME = "paddle"


def parse_body(page, body):
    from linear8.dual_ocr import parse_paddle

    return parse_paddle(page, body)
