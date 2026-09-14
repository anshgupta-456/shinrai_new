"""A folded part shown as a flat blank has to say so.

MEASURED 2026-09-14 on 452-260702-100-KS-452. Page 2 is `t3.2 Z曲げ` and page 3 is
`t3.2 L曲げ`, and each forms correctly when that page is read on its own -- both come
back with a `polygon` profile. Joined into one document, the operator was shown three
FLAT plates, with nothing anywhere saying a bend had been removed.

The removal is forced: a `sheet_bend` owns the whole solid in the emitter, so two of
them on one IR is a typed refusal, and a multi-part fax produces exactly that.
`combine_page_irs` therefore drops them -- and dropping them in silence is the part that
was not forced. The page's own record now keeps what was taken off it, and a part built
flat from a drawing that folds it is not a part to quote.
"""
from __future__ import annotations

from factory_kernel.clarify_policy import is_blocking
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.standing_notes import standing_notes


def _page_ir(pid: str, *, bend: bool):
    ops = [{"kind": "extrude", "profile": pid, "height": 3.2, "op": "add"}]
    if bend:
        ops.append({"kind": "sheet_bend", "profile": pid, "angle": 90.0, "radius": 3.0})
    return {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": pid, "corner": [0.0, 0.0],
                      "width": 300.0, "height": 70.0}],
        "dimensions": [{"type": "linear", "id": f"{pid}_w", "value": 300.0,
                        "target": f"{pid}.w"}],
        "features": [],
        "ops": ops,
    }


def test_the_join_records_every_bend_it_removes() -> None:
    out = combine_page_irs([
        (1, _page_ir("plate", bend=False)),
        (2, _page_ir("plate", bend=True)),
        (3, _page_ir("plate", bend=True)),
    ])
    dropped = (out.get("metadata") or {}).get("bends_dropped_on_join")
    assert dropped, out.get("metadata")
    assert [d["page"] for d in dropped] == [2, 3], dropped
    assert all(d["ops"] == ["sheet_bend"] for d in dropped), dropped


def test_no_bend_no_record() -> None:
    out = combine_page_irs([(1, _page_ir("plate", bend=False)),
                            (2, _page_ir("plate", bend=False))])
    assert "bends_dropped_on_join" not in (out.get("metadata") or {})


def test_the_bends_really_are_gone_from_the_ops() -> None:
    """The record is a note about a removal that still has to happen -- the emitter
    forms one solid, and two `sheet_bend` ops on one IR is a typed refusal."""
    out = combine_page_irs([(1, _page_ir("plate", bend=True)),
                            (2, _page_ir("plate", bend=True))])
    kinds = {str(o.get("kind")) for o in (out.get("ops") or [])}
    assert kinds == {"extrude"}, kinds


def test_the_operator_is_told_which_pages() -> None:
    out = combine_page_irs([(1, _page_ir("plate", bend=False)),
                            (2, _page_ir("plate", bend=True)),
                            (3, _page_ir("plate", bend=True))])
    notes = standing_notes(out)
    note = next(n for n in notes if n["code"] == "bend_dropped_on_join")
    assert "p2, p3" in note["message_en"], note
    assert note["message_ja"].strip(), "the operator may be reading Japanese"


def test_a_flat_part_the_drawing_folds_is_not_quote_ready() -> None:
    """Always emit -- the blank is still built and still reviewable -- and never claim:
    a part whose fold was dropped is not a part to quote."""
    assert is_blocking(["bend_dropped_on_join"])


def test_a_junk_record_is_not_a_crash() -> None:
    for junk in ("p2", [{"page": None}], [{}], [42]):
        codes = {n["code"] for n in standing_notes(
            {"features": [], "metadata": {"bends_dropped_on_join": junk}})}
        assert "bend_dropped_on_join" in codes or codes == set(), junk
