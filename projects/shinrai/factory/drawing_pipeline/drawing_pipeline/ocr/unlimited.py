"""§4.2 2a OCR-B — Unlimited-OCR. Named so a dump of ENGINES lists it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Wrap of `linear8.dual_ocr.parse_uocr`. No second parser. Bboxes are never
fabricated — that lives in the linear8 parse (missing coord_space → drop).
"""

NAME = "uocr"


def parse_body(page, body):
    from linear8.dual_ocr import parse_uocr

    return parse_uocr(page, body)
