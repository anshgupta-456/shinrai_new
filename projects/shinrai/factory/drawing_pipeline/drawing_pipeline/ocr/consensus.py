"""§4.2 2c — consensus is computed, not tested.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

After every treatment has been read by both engines, the settled text is the
argmax of treatments on which the engines agreed (after normalize). An
unresolved disagreement is never promoted: consensus is false, support is 0.

THREE OUTCOMES PER TREATMENT, NOT TWO. A rung that never ran is not a rung the
engines disagreed on. ESRGAN/SwinIR are undeployed on this machine, so four of
the twenty-four rungs produce nothing at all; recording those as dissent put
four phantom disagreements on EVERY region in the corpus and capped `agreement`
at 20/24 = 0.833, so a unanimous reading could never report as unanimous. The
spec makes dissent diagnostic — "a region that only agrees under the restored
variants is telling you the source ink is damaged" — and that diagnostic is
worthless if an absent rung is spelled the same way as a real disagreement.
`not_run` is its own list, and `agreement` is a fraction of the rungs that
actually spoke.

TWO READERS THAT SPOKE, OR IT IS NOT A CROSS-ENGINE RUNG. The test above used to be "did
ANY engine speak", which was the same thing while both engines read every rung.
They no longer do: Unlimited-OCR costs 12.5 s a call against PaddleOCR's 0.34 s,
so it reads `UOCR_TREATMENTS` -- 8 rungs -- while Paddle reads all 20. Under the
old test each of the 12 Paddle-only rungs looked like `("660", "")`, which is
not one string, so every one was filed as a DISAGREEMENT -- twelve phantom
dissents on every region in the corpus, the identical fault this docstring was
already written about, three times larger. A rung only one engine read cannot be
cross-engine agreement OR cross-engine disagreement; it is `not_run`. The text
is not discarded: `_self_consistency` reads `heard` directly, so a Paddle-only
rung still counts toward Paddle's own profile.

AGREEMENT IS A MAJORITY, NOT UNANIMITY, BECAUSE ONE READER OUT OF ITS DEPTH MUST
NOT VETO. There are three readers now -- PaddleOCR-japan, PaddleOCR-latin and
Unlimited-OCR -- and each is competent over a different alphabet. Measured on
page 1, the Latin engine does NOT stay quiet on Japanese text (an earlier note
here claimed it did, and that was wrong): it returns `HR` for `見積回答` and `*`
for `見積依頼`. Under a unanimity rule that noise would destroy an agreement the
other two genuinely reached, and every Japanese region in the corpus would go
unsettled for the sake of a reader that cannot read it.

The test is therefore: among the readers that produced text, does the most
common reading have at least two votes. A reader that said nothing, or said
something nobody else said, neither creates an agreement nor blocks one.

THE SUPPORT COLUMNS ARE WHAT SORT THE READERS OUT, and measured they do it
cleanly -- each engine is most self-consistent exactly where it is competent:

    見積依頼    paddle 10/24 | paddle_en  3/24 | uocr 6/8
    NO. 5735   paddle  3/24 | paddle_en  6/24 | uocr 1/8
    phone      paddle  3/24 | paddle_en  8/24 | uocr 5/8

This reduces exactly to the old rule for two engines: both speak and match ->
vote; both speak and differ -> dissent; one or none speaks -> not_run.

THE DENOMINATOR IS `len(TREATMENTS)`, NEVER A LITERAL. The spec promises that
adding a rung is additive — "a row in the grid, not a branch". A hardcoded 24
broke that promise quietly: a twenty-fifth rung yielded `agreement = 1.04`,
outside the [0,1] the spec states.

TWO PRODUCER SHAPES, ONE READING. `region_refiner.run_ladder` emits one row per
(treatment, engine) — 48 rows of `{treatment, engine, text}`. This module used
to read only the paired `{treatment, paddle, uocr}` shape, so the ladder's own
output collapsed to 24 rows keyed by treatment, every engine text came back
empty, and a region both engines read identically under all 24 rungs settled as
`consensus: false` with 24 dissents. Both halves were green in isolation because
each test built its own shape. `_voices` reads either.
"""

from __future__ import annotations

from drawing_pipeline.ocr.normalize import normalize
from drawing_pipeline.ocr.region_refiner import ENGINES, TREATMENTS


def settle(readings: tuple[dict, ...]) -> dict:
    heard = _heard(readings)
    votes: dict[str, list[str]] = {}
    dissenting: list[dict] = []
    not_run: list[str] = []
    flat: list[dict] = []
    for name in TREATMENTS:
        voices = heard.get(name, {})
        texts = tuple(str(voices.get(engine, "")) for engine in ENGINES)
        flat.extend(
            {"treatment": name, "engine": engine, "text": text}
            for engine, text in zip(ENGINES, texts)
        )
        folded = tuple(normalize(text)["normalized_text"] for text in texts)
        spoken = tuple(text for text in folded if text != "")
        best, count = _modal(spoken)
        _RECORD[(len(spoken) >= 2, count >= 2)](
            votes, dissenting, not_run, name, best, texts
        )
    ran = len(TREATMENTS) - len(not_run)
    head = _FINISH[bool(votes)](votes, ran)
    head["treatments_run"] = ran
    head["treatments_available"] = len(TREATMENTS)
    head["not_run"] = tuple(not_run)
    head["readings"] = tuple(flat)
    head["dissenting"] = tuple(dissenting)
    head.update(_self_consistency(heard))
    return head


def _self_consistency(heard: dict[str, dict[str, str]]) -> dict:
    """What each engine said TO ITSELF, across every rung it answered.

    THE CROSS-ENGINE VOTE IS SILENT ON MOST REGIONS, SO SOMETHING ELSE HAS TO
    SPEAK. Measured on the corpus: page 1 settled 2 regions of 18, page 2 one of
    7. The engines rarely agree because they are not two spellings of one
    reader -- PaddleOCR is a detector that returns every fragment it localises,
    Unlimited-OCR is a generative document model that reads about a third of the
    tiles it is handed. So `consensus: false` is the ordinary outcome, and
    before this it discarded all 48 readings and returned `text: ""`.

    That threw away a real measurement. A region where one engine returned the
    same string under 15 of 24 independent treatments -- deskewed, upscaled,
    binarised, restored -- and the other returned nothing is NOT the same fact
    as a region nobody could read, and `settle` recorded both identically.
    Agreement across treatments is evidence in exactly the way agreement across
    engines is: 24 different images of the same ink.

    IT RANKS, IT NEVER PROMOTES. `consensus` still means the engines agreed and
    is untouched here; these fields are the tie-break available to the caller
    when it did not. Support is counted only over rungs where the engine
    actually produced text, so an engine that answered twice and agreed with
    itself twice reports `ran: 2` -- not a unanimous 24 -- and a reader can see
    the difference between confident and merely quiet.
    """
    return {
        key: value
        for engine in ENGINES
        for key, value in _profile(heard, engine).items()
    }


def _profile(heard: dict[str, dict[str, str]], engine: str) -> dict:
    said = tuple(
        normalize(str(heard.get(name, {}).get(engine, "")))["normalized_text"]
        for name in TREATMENTS
    )
    spoken = tuple(text for text in said if text != "")
    tally: dict[str, int] = {}
    for text in spoken:
        tally[text] = tally.get(text, 0) + 1
    return _SELF[bool(tally)](engine, tally, len(spoken))


def _spoke(engine: str, tally: dict[str, int], ran: int) -> dict:
    text = max(tally, key=lambda key: tally[key])
    return {
        f"{engine}_text": text,
        f"{engine}_support": tally[text],
        f"{engine}_ran": ran,
    }


def _silent(engine: str, tally: dict[str, int], ran: int) -> dict:
    return {f"{engine}_text": "", f"{engine}_support": 0, f"{engine}_ran": 0}


#: (the engine produced text on at least one rung)
_SELF = {True: _spoke, False: _silent}


def _modal(spoken: tuple[str, ...]) -> tuple[str, int]:
    """The most common reading among the readers that spoke, and its count."""
    tally: dict[str, int] = {}
    for text in spoken:
        tally[text] = tally.get(text, 0) + 1
    return _MODAL[bool(tally)](tally)


def _most(tally: dict[str, int]) -> tuple[str, int]:
    best = max(tally, key=lambda key: tally[key])
    return best, tally[best]


def _silence(tally: dict[str, int]) -> tuple[str, int]:
    return "", 0


_MODAL = {True: _most, False: _silence}


def _heard(readings: tuple[dict, ...]) -> dict[str, dict[str, str]]:
    """{treatment: {engine: text}} from either producer shape."""
    out: dict[str, dict[str, str]] = {}
    for row in readings:
        out.setdefault(row["treatment"], {}).update(_voices(row))
    return out


def _voices(row: dict) -> dict[str, str]:
    """The engine texts in one row, whichever shape it carries."""
    paired = {name: str(row[name]) for name in ENGINES if name in row}
    return {**paired, **_SINGLE[("engine" in row)](row)}


def _one_engine(row: dict) -> dict[str, str]:
    return {str(row["engine"]): str(row.get("text", ""))}


def _no_engine(row: dict) -> dict[str, str]:
    return {}


_SINGLE = {True: _one_engine, False: _no_engine}


def _record_vote(votes, dissenting, not_run, name, text, texts) -> None:
    votes.setdefault(text, []).append(name)


def _record_dissent(votes, dissenting, not_run, name, text, texts) -> None:
    dissenting.append(
        {"treatment": name, **dict(zip(ENGINES, texts))}
    )


def _record_absent(votes, dissenting, not_run, name, text, texts) -> None:
    not_run.append(name)


#: (the rung produced readings, the engines agreed)
_RECORD = {
    (True, True): _record_vote,
    (True, False): _record_dissent,
    (False, True): _record_absent,
    (False, False): _record_absent,
}


def _settled(votes: dict[str, list[str]], ran: int) -> dict:
    text = max(votes, key=lambda key: len(votes[key]))
    support = len(votes[text])
    return {
        "text": text,
        "consensus": True,
        "agreement_support": support,
        "agreement": support / max(ran, 1),
        "settled_by": tuple(votes[text]),
    }


def _unresolved(votes: dict[str, list[str]], ran: int) -> dict:
    return {
        "text": "",
        "consensus": False,
        "agreement_support": 0,
        "agreement": 0.0,
        "settled_by": (),
    }


_FINISH = {True: _settled, False: _unresolved}


def prefer_settled(settled: dict, region: dict) -> tuple[str, str | None]:
    """The ladder's answer, or what the engine already read on the page.

    A FALLBACK, NEVER A VOTE. `settle` needs two engines agreeing within one
    treatment before it records anything, and that is stronger evidence than
    a single pass over a whole page — so a settled reading always wins. This
    only fills a region the ladder left EMPTY, and names which it was.

    It lives here rather than in `pipeline.py` because choosing between two
    accounts of the same region is this module's business, and because the
    spine is held under 200 lines by a guard that is right to hold it.
    """
    ladder = str(settled.get("text") or "").strip()
    return _PREFER[len(ladder) > 0](ladder, region)


def _page_text(_ladder: str, region: dict) -> tuple[str, str | None]:
    joined = " ".join(item["text"] for item in (region.get("engine_readings") or ()))
    return _PAGE_TEXT[len(joined) > 0](joined)


_PAGE_TEXT = {True: lambda joined: (joined, "page_context"), False: lambda _j: ("", None)}
_PREFER = {True: lambda ladder, _r: (ladder, "ladder"), False: _page_text}
