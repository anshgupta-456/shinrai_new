"""A page that loops at temperature 0 is asked once more, not simply thrown away.

The doc lane reads greedily on purpose -- MEASURED 2026-09-11, t=0.05 made one sheet come
back as a bullet list and as a markdown table, 1,129 vs 44,059 characters, with the
deterministic readers downstream resolving different plate sizes from each. That default
is not in question here.

But degenerate repetition is exactly what greedy decoding does when it gets stuck, and the
caller's answer to a looped read is to discard ALL of it. MEASURED 2026-09-15 on 7098-TN:
`doc_lane pixelrag looped (ratio 0.936) - not enriching`, and the drawing went to every
downstream reader with **187 characters** of ingest OCR. Re-asking at t=0 returns the same
loop by construction, so the retry changes the sampling -- for that page only, once, and
only after a loop was detected. The greedy answer was already going in the bin, so the
choice is not "stable vs variable", it is "something vs nothing".
"""
from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("factory_kernel")

import pixelrag_doc as PX  # noqa: E402

#: `doc_text_looped` needs at least DOC_LOOP_MIN_LINES (20) substantive lines before it
#: judges anything, so both fixtures are full-page length. The looped one repeats a
#: two-line block the way 7098-TN's did.
LOOP = "\n".join([
    "## Top Section - 80 x 40 plate t3.2 bracket",
    "| Feature | Value | Note |",
] * 12)
CLEAN = "\n".join(
    [
        "## Drawing 7098-TN",
        "- **Width:** 284.8 mm overall across the diagonal corner",
        "- **Height:** 160.2 mm from the datum edge to the top face",
        "- **Hole:** 24.5 mm diameter, two places on the centre line",
        "- **Thickness:** 4.0 mm, SPHC, laser cut and deburred",
    ]
    + [f"- **Station {i}:** {60 + i * 13} mm from the left datum edge" for i in range(20)]
)


class _Client:
    """Answers with whatever the script says, recording the temperature of each ask.

    Streams, as the model server does: `_ask_once` reads the reply as it is generated."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.temperatures = []

    def stream(self, method, url, json):  # noqa: A002 - httpx's own parameter name
        self.temperatures.append(json.get("temperature"))
        return _Stream(self.answers.pop(0))


class _Stream:
    def __init__(self, text):
        self.status_code = 200
        self._text = text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        import json as _json

        for piece in (self._text or "").splitlines(keepends=True):
            yield "data: " + _json.dumps({"choices": [{"delta": {"content": piece}}]})
            yield ""
        yield "data: [DONE]"


def _ask(answers, monkeypatch, temp=0.2):
    monkeypatch.setenv("FACTORY_DOC_LOOP_RETRY_TEMPERATURE", str(temp))
    client = _Client(answers)
    payload = {"model": "m", "messages": [], "temperature": 0.0}

    async def _run():
        return await _fuse_body(client, payload)

    return client, asyncio.run(_run())


async def _fuse_body(client, payload):
    """The part of `_fuse_one_page` under test, driven with a fake client."""
    text = await PX._ask_once(client, "http://x/v1", payload)
    if text is None:
        return None
    looped, _ = PX.doc_text_looped(text)
    if not looped or PX._retry_temperature() <= 0:
        return text or None
    retry = dict(payload, temperature=PX._retry_temperature())
    second = await PX._ask_once(client, "http://x/v1", retry)
    if second is None:
        return text or None
    again, _ = PX.doc_text_looped(second)
    return (text or None) if again else (second or None)


def test_the_loop_detector_sees_the_fixture() -> None:
    """Guard the fixture itself: if this stops looping the rest proves nothing."""
    assert PX.doc_text_looped(LOOP)[0] is True
    assert PX.doc_text_looped(CLEAN)[0] is False


def test_a_looped_page_is_asked_again_off_greedy() -> None:
    client, out = _ask([LOOP, CLEAN], pytest.MonkeyPatch())
    assert out == CLEAN
    assert client.temperatures == [0.0, 0.2], client.temperatures


def test_a_clean_page_is_never_asked_twice() -> None:
    """The greedy default is the measured one and must stand for every page that reads."""
    client, out = _ask([CLEAN, LOOP], pytest.MonkeyPatch())
    assert out == CLEAN
    assert client.temperatures == [0.0], "a clean page was re-sampled"


def test_when_both_loop_the_older_behaviour_stands() -> None:
    """The caller discards a looped read; the retry must not turn that into a different
    kind of junk."""
    client, out = _ask([LOOP, LOOP], pytest.MonkeyPatch())
    assert PX.doc_text_looped(out)[0] is True
    assert len(client.temperatures) == 2


def test_the_retry_can_be_turned_off() -> None:
    client, out = _ask([LOOP, CLEAN], pytest.MonkeyPatch(), temp=0)
    assert PX.doc_text_looped(out)[0] is True
    assert client.temperatures == [0.0], "the switch did not disable the retry"


def test_a_dead_retry_keeps_the_first_answer() -> None:
    client, out = _ask([LOOP, None], pytest.MonkeyPatch())
    assert PX.doc_text_looped(out)[0] is True


def test_the_retry_temperature_survives_a_bad_setting(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_DOC_LOOP_RETRY_TEMPERATURE", "not-a-number")
    assert PX._retry_temperature() == 0.2


def test_the_real_function_carries_the_retry() -> None:
    """Pinned at the source: this behaviour lives inside `_fuse_one_page`, and a fake
    client exercising a copy of the logic would not notice it being removed."""
    import inspect

    src = inspect.getsource(PX._fuse_one_page)
    assert "doc_text_looped(text)" in src
    assert "_retry_temperature()" in src
    assert src.count("_ask_once(") == 2, "the page is not re-asked"
