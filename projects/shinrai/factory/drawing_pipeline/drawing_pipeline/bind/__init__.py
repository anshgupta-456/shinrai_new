"""Spec §5 name for Stage 5b BIND.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every BIND verb is a named function. Call it through `call(name, …)` or
`FUNCTIONS[name]`. A typo is KeyError — never a silent skip.

Why a stage and not a helper: the four jobs run BETWEEN understanding and
representing, and each needs both sides. Scale needs the read value and
the measured span. Roles need the reader's statement and the band the
binding found. Neither is available inside MEASURE, which is where a
quarter of this work has been living and where it could only ever see one
lane. The other three quarters were in `wire`, `scale` and `represent`.
"""
from drawing_pipeline.bind.rank import RANK, agree, merge, rank_of
from drawing_pipeline.bind.resolve import consistent, cross_check, resolve, roles

FUNCTIONS = {
    "bind.resolve": resolve,
    "bind.roles": roles,
    "bind.merge": merge,
    "bind.rank_of": rank_of,
    "bind.agree": agree,
    "bind.cross_check": cross_check,
    "bind.consistent": consistent,
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["FUNCTIONS", "RANK", "call"]
