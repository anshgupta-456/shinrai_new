"""Read the near-JSON a vision model actually emits, not the JSON we asked for.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE METHODOLOGY CHANGE, and the measurement that forced it (2026-09-03).

Scored against five customer drawings with ground-truth STLs, the vision lane returned
0/5 — every one reported as a vision failure. It was not a reading failure. On
``complex_drawing_1`` the model's own first line is::

    {"units":"mm","view":"front","entities":[{"id":"plate","kind":"rect",
      "corner":[0,0],"width":495,"height":660 ]

495 x 660, and the sheet says t6. The customer's ground-truth STL is **495 x 660 x 6**.
The model read the part exactly right and then closed the entity object with ``]``
instead of ``}``. One character, at char 137, IDENTICALLY on every retry — three
attempts with three different seeds produced the same byte. It is deterministic, so
retrying cannot help, and a correct reading was being thrown away by a bracket.

So: stop requiring a perfect serialisation of a model whose GEOMETRY is right and whose
PUNCTUATION is not. Three routes were considered and this is why this one:

* ``response_format: {"type": "json_object"}`` is already sent and does NOT constrain
  this build — if it did, an unbalanced bracket could not be emitted at all.
* A GBNF grammar WOULD make it unrepresentable and is the principled fix, but it depends
  on the serving build accepting a grammar (this one rejected the first one offered) and
  it helps only llama.cpp. It remains the right long-term answer.
* A deterministic repair works on every backend, needs nothing from the server, and is
  testable offline. That is what this is.

WHAT IT WILL AND WILL NOT DO. It repairs SYNTAX and never content: mismatched closers,
missing closers, trailing commas, unquoted keys, single quotes, code fences. It does not
guess values, insert fields, or reinterpret numbers — a repair that invents data would be
fabrication wearing a helpful face, and every number here still belongs to OCR under the
TRUST law. Anything it cannot repair by those rules raises, exactly as before.
"""
from __future__ import annotations

import json
import re
from typing import Any

_OPEN = {"{": "}", "[": "]"}
_CLOSE = {"}": "{", "]": "["}


class JsonRepairError(ValueError):
    """The text could not be made into JSON by syntax repair alone."""


def strip_fences(text: str) -> str:
    """Drop a ``` fence and any language tag."""
    t = text.strip()
    if not t.startswith("```"):
        return t
    lines = t.splitlines()[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def largest_json_span(text: str) -> str:
    """The outermost ``{ … }`` span, so prose either side is ignored."""
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return text


def fix_brackets(text: str) -> str:
    """Make every closer match its opener, and close whatever is still open.

    THE BUG THIS EXISTS FOR: ``"height": 660 ]`` where an object wanted ``}``. Scanning
    with an explicit stack, a closer that disagrees with the innermost open container is
    simply the wrong character — the structure the model was building is unambiguous from
    the stack, so the repair is determined rather than guessed.

    String-aware, because a ``}`` inside ``"a}b"`` is data and must not be counted; that
    is the classic way a bracket balancer corrupts a document it was asked to save.
    """
    stack: list[str] = []
    out: list[str] = []
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            continue
        if ch in _OPEN:
            stack.append(ch)
            out.append(ch)
            continue
        if ch in _CLOSE:
            if not stack:
                # A closer with nothing open is stray punctuation; dropping it is the
                # only repair that cannot change the structure.
                continue
            expected = _OPEN[stack[-1]]
            out.append(expected)  # the character the stack says belongs here
            stack.pop()
            continue
        out.append(ch)
    if in_string:
        out.append('"')
    while stack:
        out.append(_OPEN[stack.pop()])
    return "".join(out)


def drop_trailing_commas(text: str) -> str:
    return re.sub(r",(\s*[}\]])", r"\1", text)


def quote_bare_keys(text: str) -> str:
    """``{ type: linear }`` → ``{ "type": "linear" }``.

    Seen when a frequency penalty starves the quote character (measured at 0.5). Only
    identifier-shaped keys and bareword values are touched; a number or a keyword is left
    alone, because quoting ``6`` into ``"6"`` would change a dimension's type.
    """
    text = re.sub(r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)(\s*:)', r'\1"\2"\3', text)
    return re.sub(
        r'(:\s*)([A-Za-z_][A-Za-z0-9_\-\.]*)(\s*[,}\]])',
        lambda m: m.group(0)
        if m.group(2) in ("true", "false", "null")
        else f'{m.group(1)}"{m.group(2)}"{m.group(3)}',
        text,
    )


def single_to_double_quotes(text: str) -> str:
    if '"' in text:
        return text
    return text.replace("'", '"')


#: Applied in order, each on the result of the last. Ordered cheapest-and-safest first so
#: a document that only needed a fence stripped is never put through key rewriting.
_STAGES = (
    ("strip_fences", strip_fences),
    ("largest_json_span", largest_json_span),
    ("drop_trailing_commas", drop_trailing_commas),
    ("fix_brackets", fix_brackets),
    ("single_quotes", single_to_double_quotes),
    ("quote_bare_keys", quote_bare_keys),
)


def repair_json_detailed(raw: str) -> tuple[Any, list[str], str]:
    """``(parsed, stages_applied, text_that_parsed)``. Strict parse first; repair only if
    it fails.

    The stage list is returned rather than logged so the caller can record WHAT was
    repaired, and the text that finally parsed is returned so the caller can record what
    the pipeline actually consumed. A document that needed ``fix_brackets`` is evidence
    about the model, and a silent repair would hide the very defect that motivated this
    file.
    """
    text = raw.strip()
    try:
        return json.loads(text), [], text
    except json.JSONDecodeError:
        pass

    applied: list[str] = []
    for name, stage in _STAGES:
        candidate = stage(text)
        if candidate != text:
            applied.append(name)
            text = candidate
        try:
            return json.loads(text), applied, text
        except json.JSONDecodeError:
            continue

    raise JsonRepairError(
        f"unrepairable after {', '.join(applied) or 'no'} stage(s): {text[:160]!r}"
    )


def repair_json(raw: str) -> tuple[dict[str, Any], list[str]]:
    """``(parsed, stages_applied)`` — the original surface, kept for callers that do not
    record."""
    data, stages, _ = repair_json_detailed(raw)
    return data, stages
