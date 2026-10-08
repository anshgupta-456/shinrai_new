"""A page reply that has started repeating itself is stopped where it started.

MEASURED 2026-09-25 on 074-260702-7131-NAM (manual upload, one model slot). The doc lane
read page 1 as 36,528 characters and page 4 as 28,540. Nearly all of each was one line of
ASCII art, `|          |          |          |`, generated over and over until
`max_tokens` ran out. That took about 2 min 45 s per page, half of an 11-minute job. The
reply was waited for whole, so nothing could stop it.

`doc_text_looped` never saw it, and must not start to: it ignores table rules and borders
on purpose, because a bordered table repeats them by design. So the stop is made only
where letting the model run on would not change what any reader downstream concludes.
"""
from __future__ import annotations

import asyncio
import json

import pytest

pytest.importorskip("factory_kernel")

import pixelrag_doc as PX  # noqa: E402

HEAD = [
    "# 1. Title Block",
    "| Field | Value |",
    "| :--- | :--- |",
    "| **Material** | SS400 t=5 |",
    "## 2. Dimensions",
    "* **Total Length:** 306",
    "* **Total Width:** 50",
    "* **Threaded Holes:** 3-M12",
    "```text",
    "      10        143        143        10",
    "      |----------|----------|----------|",
]
ART = "      |          |          |          |"


class _Client:
    """A model server that streams a scripted reply one line per event and records how
    much of it was actually read before the connection was dropped."""

    def __init__(self, text, reasoning=""):
        self.text = text
        self.reasoning = reasoning
        self.sent = 0
        self.total = 0
        self.closed_early = False
        self.payload = None

    def stream(self, method, url, json):  # noqa: A002 - httpx's own parameter name
        self.payload = json
        return _Stream(self)


class _Stream:
    def __init__(self, client):
        self.c = client
        self.status_code = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.c.closed_early = self.c.sent < self.c.total
        return False

    async def aiter_lines(self):
        pieces = self.c.text.splitlines(keepends=True)
        self.c.total = len(pieces)
        if self.c.reasoning:
            yield "data: " + json.dumps(
                {"choices": [{"delta": {"reasoning_content": self.c.reasoning}}]})
        for piece in pieces:
            self.c.sent += 1
            yield "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]})
            yield ""
        yield "data: [DONE]"


def _ask(text, **kw):
    client = _Client(text, **kw)
    out = asyncio.run(PX._ask_once(client, "http://x/v1", {"model": "m", "temperature": 0}))
    return client, out


def test_an_ascii_art_loop_is_stopped_and_cut_back_to_one_line() -> None:
    reply = "\n".join(HEAD + [ART] * 800) + "\n"
    client, out = _ask(reply)
    assert client.closed_early, "the whole loop was read"
    assert client.sent < len(HEAD) + PX.LOOP_BLANK_LINES + 5, client.sent
    assert out.splitlines() == HEAD + [ART], out[-300:]


def test_what_came_before_the_loop_is_kept_whole() -> None:
    reply = "\n".join(HEAD + [ART] * 800) + "\n"
    _client, out = _ask(reply)
    for line in HEAD:
        assert line in out, line


def test_the_request_asks_for_a_stream() -> None:
    client, _ = _ask("a\nb\n")
    assert client.payload.get("stream") is True
    assert client.payload.get("temperature") == 0, "the greedy default was touched"


def test_a_counted_loop_is_stopped_only_once_it_already_reads_as_looped() -> None:
    """A repeating block the loop check COUNTS keeps its verdict: the model is stopped
    no earlier than the point where `doc_text_looped` already says looped, so the reply
    still reaches the retry and, if that loops too, the caller's discard."""
    block = ["## Top Section - 80 x 40 plate t3.2 bracket",
             "| Feature | Value | Note | measured |"]
    reply = "\n".join(HEAD + block * 400) + "\n"
    client, out = _ask(reply)
    assert client.closed_early
    assert PX.doc_text_looped(out)[0] is True


def test_a_clean_page_is_read_to_its_end() -> None:
    rows = []
    for i in range(40):
        rows += [f"| h{i} | {10 + i * 7} | {20 + i} | Ø9 through |", "|---|---|---|---|"]
    reply = "\n".join(HEAD + rows + ["```", "End of page."]) + "\n"
    client, out = _ask(reply)
    assert not client.closed_early
    assert out.endswith("End of page.")


def test_a_tall_drawn_box_is_not_a_loop() -> None:
    """A stop is final: what the model would have written after it is never read. A box
    whose border runs a screenful and then gives way to the hole table must be read
    whole -- the hole table is the point."""
    art = [ART] * 60 + ["      |----------|----------|----------|"]
    holes = [f"* **Hole {i}:** Ø{9 + i} at x={20 * i}" for i in range(10)]
    reply = "\n".join(HEAD + art + holes) + "\n"
    client, out = _ask(reply)
    assert not client.closed_early
    assert out.endswith(holes[-1])
    assert out.count(ART.strip()) == 60


def test_a_repeated_part_table_is_not_a_loop() -> None:
    """A multi-part sheet really does repeat its part table. Three copies must be read
    whole, even though, mid-reply, they briefly look like repetition."""
    table = [f"| {n} | bracket plate t3.2 SPHC | 2 pcs |" for n in "ABCDEFGH"]
    # Guard the fixture: three copies are long enough to be a repeating tail, and DO
    # read as looped by the time the third ends, so it is the copy count, not the
    # length or the ratio, that has to hold the stop back.
    assert PX.repeating_tail(HEAD + table * 3) == (len(table), 3)
    assert PX.doc_text_looped("\n".join(HEAD + table * 3))[0] is True
    reply = "\n".join(HEAD + table * 3 + ["* **Notes:** deburr all edges"]) + "\n"
    client, out = _ask(reply)
    assert not client.closed_early
    assert out.endswith("deburr all edges")


def test_a_stop_never_changes_the_loop_verdict() -> None:
    """A counted block is not stopped while the page as a whole still reads as a
    reading. Here a long hole table dilutes eight copies of a note below the loop ratio,
    and the page carries on afterwards -- so it is read to its end."""
    holes = [f"| h{i} | Ø{9 + i % 5} | x={20 + 7 * i} | y={15 + 3 * i} |" for i in range(100)]
    note = ["* **Note:** deburr all edges after laser cutting",
            "* **Note:** remove burrs from every tapped hole",
            "* **Note:** surface finish Ra 6.3 unless stated"]
    body = HEAD + holes + note * PX.LOOP_COUNTED_COPIES
    assert PX.repeating_tail(body) == (len(note), PX.LOOP_COUNTED_COPIES)
    assert PX.doc_text_looped("\n".join(body))[0] is False
    reply = "\n".join(body + ["End of page."]) + "\n"
    client, out = _ask(reply)
    assert not client.closed_early
    assert out.endswith("End of page.")


def test_short_numeric_lines_repeat_a_long_way_before_they_are_stopped() -> None:
    """`| 10 |` is below what `doc_text_looped` counts. A short numeric block can repeat
    innocently a few times, so it is only stopped after LOOP_SHORT_LINES."""
    few = HEAD + ["| 10 |", "| 20 |"] * 30
    assert PX.loop_cut(few) is None
    many = HEAD + ["| 10 |", "| 20 |"] * (PX.LOOP_SHORT_LINES // 2 + 1)
    cut = PX.loop_cut(many)
    assert cut is not None
    assert cut[0] == "\n".join(many), "a content line was dropped"


def test_the_whole_request_deadline_still_holds(monkeypatch) -> None:
    monkeypatch.setattr(PX, "FUSE_TIMEOUT", -1.0)
    _client, out = _ask("\n".join(HEAD) + "\n")
    assert out is None


def test_a_thinking_only_reply_is_still_read() -> None:
    _client, out = _ask("", reasoning="**Total Length:** 306")
    assert out == "**Total Length:** 306"


def test_the_stop_is_recorded() -> None:
    notes: dict = {}
    client = _Client("\n".join(HEAD + [ART] * 800) + "\n")
    asyncio.run(PX._ask_once(client, "http://x/v1", {"model": "m"}, label="page 1", notes=notes))
    stop = notes.get("repetition_stopped")
    assert stop and stop["period"] == 1 and stop["copies"] >= 3, notes


def test_the_real_page_read_uses_the_streamed_ask() -> None:
    import inspect

    src = inspect.getsource(PX._fuse_one_page)
    assert "notes=notes" in src, "the page read does not record a stop"
    assert "client.post(" not in inspect.getsource(PX._ask_once), "the reply is waited for whole"
