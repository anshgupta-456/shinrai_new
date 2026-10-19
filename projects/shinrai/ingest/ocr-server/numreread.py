"""Numbers whose commas the page-wide read lost, read again as a close-up (pure helpers; server.py runs the OCR).

MEASURED on the model box (YEIDA brochure p10, 2026-10-18): the row "Plot No. 43,44,45,47,48,65,66,67" came back from the page-wide read as
"43,4445,4748.65,66,67" (English engine) and "43444547" (primary engine). The same number cut out of the page and read ALONE came back
perfect at native size and at 4x ("43,44,45,47,48,65,66,67"); 2x and 3x lost commas again. So a suspicious number is read as a close-up at
1x and 4x, and its text is replaced only by a reading with the SAME digits and MORE separators.
"""
from __future__ import annotations

import re

RUN = re.compile(r"\d[\d,.]*\d")
_SEPARATORS = re.compile(r"[,.]")


def digits(token: str) -> str:
    return re.sub(r"\D", "", token)


def separators(token: str) -> int:
    return len(_SEPARATORS.findall(token))


def suspicious(token: str) -> bool:
    """A run with separators in which a later digit group is 4+ long ("4445,4748.65"): a comma that was there is gone.

    Well-formed numbers pass untouched: "1,284,000", "10.00", "3.2", "0.9995" (one period: an ordinary decimal), "01.09.2023" (a date),
    "1569" (no separator).
    """
    if not _SEPARATORS.search(token):
        return False
    if re.fullmatch(r"\d{1,2}[,.]\d{1,2}[,.]\d{4}", token):
        return False
    if "," not in token and separators(token) < 2:
        return False
    return any(len(group) >= 4 for group in _SEPARATORS.split(token)[1:])


def crop_box(bbox: list[float], text: str, span: tuple[int, int], image_size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Where the number at `span` of `text` sits inside the item's box (by character position), with some margin, inside the image."""
    x0, y0, x1, y1 = bbox
    n = max(len(text), 1)
    width, height = x1 - x0, y1 - y0
    margin = width * 0.03 + 12
    left = x0 + width * span[0] / n - margin
    right = x0 + width * span[1] / n + margin
    pad = height * 0.4
    w, h = image_size
    return (int(max(left, 0)), int(max(y0 - pad, 0)), int(min(right, w)), int(min(y1 + pad, h)))


def _trims(run: str):
    """The run itself and every sub-run that starts and ends at a separator boundary ("0.43,44,45" -> "43,44,45")."""
    parts = re.split("([,.])", run)
    groups, seps = parts[0::2], parts[1::2]
    for i in range(len(groups)):
        for j in range(i, len(groups)):
            yield "".join(g + (seps[k] if k < j else "") for k, g in zip(range(i, j + 1), groups[i:j + 1]))


def best_candidate(original: str, readings: list[str]) -> str | None:
    """The close-up reading of `original`: same digits, the most separators, and more than the original had. None if no reading qualifies."""
    want = digits(original)
    best: str | None = None
    for reading in readings:
        # a close-up can come back as two boxes ("43,44,45,47," and "48,65,66,67"): a separator at the end of one and a digit at the start
        # of the next belong to the same number
        reading = re.sub(r"(\d[,.])\s+(?=\d)", r"\1", reading)
        for run in RUN.findall(reading):
            for cand in _trims(run):
                if digits(cand) == want and separators(cand) > separators(original) and (best is None or separators(cand) > separators(best)):
                    best = cand
    return best
