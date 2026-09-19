"""§6.1.1 — every learned producer always runs. Model numbers are never stored.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A model that is not deployed contributes `()`. Injected proposals (tests,
or a live decoder) are re-fit; keys a model might emit as measurements
are stripped.
"""
from __future__ import annotations

from drawing_pipeline.geometry.fitting import fit
from drawing_pipeline.geometry.learned import attention as attention_mod
from drawing_pipeline.geometry.learned import handwriting, layout, mlsd, restore, sam, symbols
from drawing_pipeline.geometry.learned.decode import decode as decode_live
from drawing_pipeline.geometry.learned.weights import present as weights_present

FORBIDDEN = frozenset(
    {
        "model_radius",
        "model_center",
        "model_box",
        "diameter_mm",
        "radius_mm",
        "px_per_mm",
    }
)

PRODUCERS = {
    "sam": sam.propose,
    "mlsd": mlsd.propose,
    "symbols": symbols.propose,
    "layout": layout.propose,
    "restore": restore.propose,
    "attention": attention_mod.propose,
    "handwriting": handwriting.propose,
}


def _strip(entity):
    return {key: value for key, value in entity.items() if key not in FORBIDDEN}


def _refit_circle_or_line(candidate):
    fitted = fit(candidate["kind"], candidate["points"])
    return _strip({**fitted, "producer": candidate.get("producer")})


def _keep_label(candidate):
    return _strip(candidate)


REFIT = {
    "circle": _refit_circle_or_line,
    "line": _refit_circle_or_line,
    "symbol": _keep_label,
    "layout": _keep_label,
    "title_block": _keep_label,
    "table": _keep_label,
    "view_frame": _keep_label,
    "handwritten": _keep_label,
    "printed": _keep_label,
    "strike": _keep_label,
}


def _refit(candidate):
    return REFIT.get(candidate.get("kind"), _keep_label)(candidate)


def _one(name, page_kwargs, proposals):
    image = page_kwargs["gray"] if page_kwargs.get("gray") is not None else page_kwargs.get("binary")
    live = decode_live(name, image=image, weights=page_kwargs.get("weights"))
    payload = {**page_kwargs, **proposals.get(name, {})}
    injected = PRODUCERS[name](**payload)
    return tuple(_refit(item) for item in live + injected)


def measure(*, proposals=None, weights=None, binary=None, gray=None):
    proposals = proposals or {}
    page_kwargs = {"weights": weights, "binary": binary, "gray": gray}
    return {name: _one(name, page_kwargs, proposals) for name in PRODUCERS}


apply_attention = attention_mod.apply
look = attention_mod.look
present = weights_present
decode = decode_live
