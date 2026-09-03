"""CADIMPROVEMENTPLAN §3.5 — the four EUD passes share one prefix, and pass 4 can see.

Two defects, one file:

* Every pass carried its own system prompt AND put its varying instruction BEFORE
  the images, so the prompt diverged at token 0. The four calls therefore re-sent
  and re-prefilled the same pages — 4x the vision prefill per document, with no
  prefix-cache reuse possible even in principle.
* Pass 4 was asked to separate pen from print while being given neither the OCR
  text nor the topology. "Printed vs handwritten" is a contrast and it had one
  side of it.

The prefix property is invisible in any model response — a document still comes
back, just four times more expensively — so it is asserted here. Moving the
instruction back above the images reads more natural and would silently undo it.
"""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import extract_eud_multipass as mp

URLS = ["data:image/png;base64,PAGE1", "data:image/png;base64,PAGE2"]
ASKS = (mp._ASK_VIEWS, mp._ASK_GEOMETRY, mp._ASK_DIMS, mp._ASK_HAND)


def _prefix(parts):
    """Everything the model sees before the pass-specific instruction."""
    return [(p.get("type"), p.get("text") or p.get("image_url", {}).get("url")) for p in parts[:-1]]


# ── the prefill property ────────────────────────────────────────────────────

def test_every_pass_shares_a_byte_identical_prefix():
    prefixes = [tuple(_prefix(mp.build_pass_parts(URLS, a))) for a in ASKS]
    assert len(set(prefixes)) == 1, (
        "the four passes must present the SAME system+images prefix, or --cache-reuse "
        "has nothing to reuse and each pass re-prefills every page"
    )


def test_the_instruction_is_last_and_the_images_come_before_it():
    for ask in ASKS:
        parts = mp.build_pass_parts(URLS, ask)
        assert parts[-1] == {"type": "text", "text": ask}
        assert parts[-2]["type"] == "image_url", "an image must not follow the instruction"


def test_every_page_is_present_and_ordered():
    parts = mp.build_pass_parts(URLS, "ask")
    urls = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    assert urls == URLS
    labels = [p["text"] for p in parts if p["type"] == "text"][:-1]
    assert labels == ["Drawing page 1", "Drawing page 2"]


def test_one_shared_system_prompt_not_four():
    """The role sentence lived four times in four diverging system prompts; the
    divergence is what broke the prefix, so there is now exactly one."""
    assert isinstance(mp._SYS_SHARED, str) and mp._SYS_SHARED.strip()
    for dead in ("_SYS_VIEWS", "_SYS_GEOMETRY", "_SYS_DIMS", "_SYS_HAND"):
        assert not hasattr(mp, dead), f"{dead} is back — the prefix has diverged again"


def test_no_images_in_the_instruction_tail():
    """A page appended after the instruction would break the prefix for every
    later pass while still 'working'."""
    parts = mp.build_pass_parts(URLS, "ask")
    assert all(p["type"] == "text" for p in parts[-1:])


# ── pass 4 is no longer blind ───────────────────────────────────────────────

def test_the_handwriting_pass_asks_for_the_printed_contrast():
    """It must be told the OCR is the PRINTED side, so what is absent is the pen."""
    ask = mp._ASK_HAND.lower()
    assert "handwritten" in ask or "pen" in ask


def test_the_handwriting_instruction_is_built_with_ocr_and_topology(monkeypatch):
    """The orchestration hands pass 4 the OCR text and the entity ids from pass 2.

    Driven through the real coroutine with the network faked, because the defect was
    in the ORCHESTRATION — the prompt constant was always fine.
    """
    seen: list[str] = []

    async def fake_pass(client, url, model, *, instruction, image_urls, max_tokens=None, pass_name=""):
        seen.append(instruction)
        if "topology" in instruction.lower() and "part family" in instruction.lower():
            return {"geometry": {"entities": [{"id": "plate"}, {"id": "h1"}]}}
        return {}

    monkeypatch.setattr(mp, "_pass", fake_pass)
    monkeypatch.setattr(mp, "_image_to_data_url", lambda p: "data:image/png;base64,X")
    monkeypatch.setattr(mp, "_as_image_paths", lambda p: [Path("a.png")])
    monkeypatch.setattr(mp, "resolve_vision_url", lambda u: "http://127.0.0.1:9")
    monkeypatch.setattr(mp, "resolve_vision_model", lambda m: "test-model")

    import asyncio

    asyncio.run(mp.extract_eud_multipass(Path("a.png"), ocr_markdown="PLATE SPHC 3.2t 120x80"))

    hand = seen[-1]
    assert "PLATE SPHC 3.2t 120x80" in hand, "pass 4 still cannot see the printed text"
    assert "plate" in hand and "h1" in hand, "pass 4 still cannot see the topology ids"


def test_pages_are_encoded_once_per_document_not_once_per_pass(monkeypatch):
    """Four passes over a 4-page drawing read and base64-encoded the same files
    sixteen times. The encode moved out of the pass."""
    calls = {"n": 0}

    def counting_encode(p):
        calls["n"] += 1
        return "data:image/png;base64,X"

    async def fake_pass(client, url, model, *, instruction, image_urls, max_tokens=None, pass_name=""):
        return {}

    monkeypatch.setattr(mp, "_pass", fake_pass)
    monkeypatch.setattr(mp, "_image_to_data_url", counting_encode)
    monkeypatch.setattr(mp, "_as_image_paths", lambda p: [Path("a.png"), Path("b.png")])
    monkeypatch.setattr(mp, "resolve_vision_url", lambda u: "http://127.0.0.1:9")
    monkeypatch.setattr(mp, "resolve_vision_model", lambda m: "test-model")

    import asyncio

    asyncio.run(mp.extract_eud_multipass([Path("a.png"), Path("b.png")]))
    assert calls["n"] == 2, f"2 pages should encode twice, not {calls['n']} times"
