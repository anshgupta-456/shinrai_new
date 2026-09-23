"""Spec §5 name for Stage 4 ASSEMBLE.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every ASSEMBLE verb is a named function. Call it through `call(name, …)`
or `FUNCTIONS[name]`. A typo is KeyError — never a silent skip.
"""
from drawing_pipeline.evidence.builder import assemble
from drawing_pipeline.evidence.models import empty_document, empty_page
from drawing_pipeline.evidence.provenance import drop_unresolvable, index, mark_unresolved, mint, resolve
from drawing_pipeline.evidence.wire import document, from_measure, wire
from drawing_pipeline.ir.parts import assign, relabel

FUNCTIONS = {
    "evidence.empty_document": empty_document,
    "evidence.empty_page": empty_page,
    "provenance.mint": mint,
    "provenance.index": index,
    "provenance.resolve": resolve,
    "provenance.drop_unresolvable": drop_unresolvable,
    "provenance.mark_unresolved": mark_unresolved,
    "evidence.assemble": assemble,
    "evidence.from_measure": from_measure,
    "evidence.wire": wire,
    "evidence.document": document,
    "parts.assign": assign,
    "parts.relabel": relabel,
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["FUNCTIONS", "call"]
