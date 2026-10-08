"""The model already counted the parts on the page. Write that down.

`page_triage` asks every page for `{kind, parts_drawn, has_dimensions}` and the pipeline
used only the first field. The split is decided by `detect_parts_on_page` (ink contours)
and `extract_part_catalog` (OCR ①②③ markers), so the one independent opinion about HOW
MANY PARTS ARE DRAWN was being thrown away.

WHY THAT ASYMMETRY MATTERS: a wrong split is unrecoverable. Every lane after the crop --
ink, the n-φ parser, the VLM, the silhouette -- reads the crop, so the model never sees the
whole sheet again and can never say "that was one part" or "you cut my part in half".

WHY THE VETO IS OFF BY DEFAULT: the corpus does not yet say it should be on. Swept over
eleven drawings and eighteen pages, exactly ONE page splits, so ink false-positives are
rare and the veto's expected benefit is small -- while its risk is undoing a measured win
(KS-452 went from three flat rectangles to four parts on the strength of that split).
So the disagreement is RECORDED on every run and acted on by nobody until a measured run
says which reader to believe.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402
from factory_kernel.page_report import build_page_report  # noqa: E402
from page_triage import drawing_map, parts_drawn_map  # noqa: E402

DRAWING_PAGE = "図番 KN-RK2 尺度 1:2 | 400 x 120 | t3.2 | 2-Ø6 | 4-Ø3 | 部品名称 ブラケット"


# ------------------------------------------------------------------ keeping the answer

def test_both_halves_of_one_answer_survive() -> None:
    verdicts = {1: {"kind": "drawing", "parts_drawn": 2, "has_dimensions": True}}
    assert drawing_map(verdicts) == {1: True}
    assert parts_drawn_map(verdicts) == {1: 2}


def test_no_opinion_stays_no_opinion() -> None:
    """A failed or disabled look must not read as "zero parts drawn"."""
    assert parts_drawn_map({1: None}) == {1: None}
    assert parts_drawn_map({}) == {}


def test_a_count_that_is_not_a_number_is_no_opinion() -> None:
    assert parts_drawn_map({1: {"parts_drawn": "two"}}) == {1: None}
    assert parts_drawn_map({1: {"kind": "drawing"}}) == {1: None}


def test_the_page_record_carries_it() -> None:
    rep = build_page_report([DRAWING_PAGE], parts_drawn={1: 2})
    assert rep.pages[0].parts_drawn == 2
    assert rep.to_dict()["pages"][0]["parts_drawn"] == 2


def test_a_page_nothing_looked_at_records_none() -> None:
    rep = build_page_report([DRAWING_PAGE])
    assert rep.pages[0].parts_drawn is None
    assert rep.to_dict()["pages"][0]["parts_drawn"] is None


# ------------------------------------------------------------------ the veto, off

def test_the_veto_is_off_by_default(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_PARTS_DRAWN_VETO", raising=False)
    assert FP.parts_drawn_veto_enabled() is False


def test_off_means_the_ink_still_decides(monkeypatch) -> None:
    """THE default. Two parts in the ink is two parts, whatever the model counted."""
    monkeypatch.delenv("FACTORY_PARTS_DRAWN_VETO", raising=False)
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True, looked_parts=1) is True


def test_on_it_withholds_a_split_the_model_contradicts(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_PARTS_DRAWN_VETO", "1")
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True, looked_parts=1) is False


def test_on_it_agrees_when_they_agree(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_PARTS_DRAWN_VETO", "1")
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True, looked_parts=2) is True


def test_it_can_never_invent_a_part(monkeypatch) -> None:
    """DOWNWARD ONLY. A model saying three where the ink found one changes nothing --
    otherwise a hallucinated count would start cutting a sheet into pieces."""
    monkeypatch.setenv("FACTORY_PARTS_DRAWN_VETO", "1")
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=1, pages_one_part=True, looked_parts=3) is False
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=0, pages_one_part=True, looked_parts=9) is False


def test_a_model_counting_MORE_than_the_ink_does_not_withhold_the_split(
    monkeypatch,
) -> None:
    """The case that pins "downward only" rather than "disagreement".

    Ink located two parts, the model says three. They disagree, but the model is not
    saying "this is one part" -- it is saying there is MORE here than the ink found, and
    refusing to split on that would leave two located parts modelled as one object. A
    veto written as `looked_parts != lone_page_parts` passes every other test in this
    file and gets this one wrong.
    """
    monkeypatch.setenv("FACTORY_PARTS_DRAWN_VETO", "1")
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True, looked_parts=3) is True
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True, looked_parts=4) is True


def test_no_opinion_never_vetoes(monkeypatch) -> None:
    """A look that failed, or `FACTORY_PAGE_TRIAGE=0`, leaves the ink exactly as it was."""
    monkeypatch.setenv("FACTORY_PARTS_DRAWN_VETO", "1")
    assert FP._document_has_several_parts(
        page_count=1, lone_page_parts=2, pages_one_part=True, looked_parts=None) is True


def test_the_multi_page_route_is_untouched(monkeypatch) -> None:
    """The veto is about a LONE page's ink split. Pages that state different overall
    sizes are a different question and the model's per-page count says nothing about it."""
    monkeypatch.setenv("FACTORY_PARTS_DRAWN_VETO", "1")
    assert FP._document_has_several_parts(
        page_count=3, lone_page_parts=0, pages_one_part=False, looked_parts=1) is True


# ------------------------------------------------------------------ the wiring

def _src() -> str:
    import inspect

    return inspect.getsource(FP._run_factory_fugu_pipeline)


def test_the_pipeline_keeps_the_raw_verdicts() -> None:
    """`triage_pages` collapses the answer to a bool and loses the count."""
    src = _src()
    assert "triage_pages_verdicts(" in src
    assert "parts_drawn_map(" in src


def test_the_record_is_written_whether_or_not_the_veto_is_on() -> None:
    """The point of wiring this now: the next measured run has to be able to answer which
    reader to believe, and it can only do that if the disagreements were written down."""
    src = _src()
    # Rides a ContextVar, NOT `source_pages`: MEASURED 2026-09-15, `source_pages` is
    # absent from `ir.metadata` on a single-page job, so this record was invisible on
    # 6 of the 9 corpus drawings and a whole sweep reported no disagreements at all.
    assert '_observe("parts_disagreement"' in src
    assert 'source_pages["parts_disagreement"]' not in src
    # The condition that OPENS the recording block, read as source lines rather than by
    # hunting backwards for "if " -- the veto's name also appears inside the log line it
    # prints, which is reporting, not gating.
    lines = src.splitlines()
    # TWO recording sites since audit 2026-09-24 (G4): the ink-found-several case below,
    # and a lone page the MODEL says draws several where the ink found none. Neither may
    # be gated on the veto.
    sites = [i for i, ln in enumerate(lines) if '_observe("parts_disagreement"' in ln]
    conditions = []
    for at in sites:
        opener = max(i for i in range(at) if lines[i].strip().startswith("if "))
        # The condition only: from the `if` to the line that closes it with a colon.
        end = next(i for i in range(opener, at) if lines[i].rstrip().endswith(":"))
        conditions.append(" ".join(lines[opener:end + 1]))
    assert any("_seen_on_1 is not None" in c for c in conditions), conditions
    assert any("_looked_alone" in c for c in conditions), conditions
    for condition in conditions:
        assert "veto" not in condition, (
            "the disagreement is only recorded when the veto is on"
        )


def test_the_count_reaches_the_page_record() -> None:
    assert "parts_drawn=_parts_seen" in _src()
