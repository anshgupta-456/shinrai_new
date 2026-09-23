"""P6 — a job that built no solid does not report clean.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Stage 8's contract is "a miss is skipped, never a gate", and that is right
for four of the five checks: `mass` cannot run without a density, `unfold`
without a bend, `redimension` without a driving dimension. Each is a check
that could not be ASKED.

`no_solid` is not that. It is the pipeline's whole output being absent, and
reporting it as `skipped` put it in `checks` with `ok: None`, which
`validate` filters out of `errors` — so a job that built nothing came back

    {"status": "proposed", "errors": (), "checks": [... "skipped": "no_solid" ...]}

an empty error list, indistinguishable from a part that verified. §11.5
calls this out for `redimension` already ("a green one that measured zero
dimensions is not a weaker check, it is a false one"); the same sentence
applies here with more force, because there is no part at all.
"""
from __future__ import annotations

from drawing_pipeline.cad import call


def _report(cad):
    return call("cad.validate", {"cad": cad, "ir": {}, "package": {}})


def test_no_solid_is_an_error_not_a_skip():
    out = _report({"solids": ()})
    assert "topology" in out["errors"]
    row = next(item for item in out["checks"] if item["name"] == "topology")
    assert row["ok"] is False
    assert row.get("no_solid") is True


def test_a_flag_only_solid_is_still_constructed():
    """An emitter that reports success without handing back a shape has
    built something; that was true before and stays true."""
    out = _report({"solids": ({"name": "cadquery", "imported": True},)})
    assert "topology" not in out["errors"]
    assert next(i for i in out["checks"] if i["name"] == "topology")["ok"] is True


def test_the_other_checks_still_skip_rather_than_fail():
    """Only `topology` changes. A missing mass or unfold is still a skip:
    those are checks that could not be asked, not an absent part."""
    out = _report({"solids": ()})
    names = {item["name"]: item for item in out["checks"]}
    assert names["mass"]["ok"] is None and names["mass"]["skipped"] == "no_mass"
    assert names["unfold_roundtrip"]["ok"] is None
    assert out["errors"] == ("topology",)
