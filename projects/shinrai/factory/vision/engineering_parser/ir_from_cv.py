"""Build SketchIR from deterministic CV geometry + OCR-authored numbers.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This is the join between the two halves of the TRUST split:

  * ``geometry_cv`` supplies **shape and topology** — the part outline and where
    its holes sit, in part-relative [0,1] coordinates. No millimetres.
  * OCR (``constraint_graph`` / ``harvest_sheet_thickness`` / hole-pattern parsing)
    supplies **numbers** — width, height, gauge, hole diameter.

Neither half can fabricate a part alone, which is exactly the property we want.
Without a mm reference this module returns an outline plus a
``dimension_reference_required`` clarify rather than a guessed size; without CV it
returns nothing and the existing OCR path is unaffected.

Why this is safe to add to a pipeline whose headline result is **zero false-ready**:
every entity carries ``source`` provenance, an IR built from CV alone is marked
``uncorroborated``, and the honesty scorer treats an uncorroborated IR as
not-quote-ready regardless of its verify score. A proposal lane that cannot claim
readiness on its own cannot manufacture a false-ready part.
"""
from __future__ import annotations

from typing import Any

from .geometry_cv import CVGeometry, resolve_scale

# A hole nearer than this fraction of the plate's short side to the edge is
# implausible for a real fastener hole and is dropped as a detection artefact.
EDGE_MARGIN_FRAC = 0.01


def _outline_entity(
    geom: CVGeometry, width_mm: float, height_mm: float
) -> dict[str, Any]:
    """The part profile in mm, preferring the measured polygon over a bare rect."""
    outline = geom.outline
    assert outline is not None
    # Near-circular outline (disk/flange) → circle entity, not a rect plate.
    if getattr(outline, "is_circular", False) or (
        abs(outline.aspect - 1.0) <= 0.12
        and outline.corner_count >= 6
        and not outline.is_rectangular
    ):
        od = max(float(width_mm), float(height_mm))
        return {
            "kind": "circle",
            "id": "disk",
            "center": [round(od / 2.0, 4), round(od / 2.0, 4)],
            "diameter": round(od, 4),
            "source": "cv",
        }
    if outline.is_rectangular or len(outline.points) < 3:
        return {
            "kind": "rect",
            "id": "plate",
            "corner": [0.0, 0.0],
            "width": round(width_mm, 4),
            "height": round(height_mm, 4),
            "source": "cv",
        }

    x0, y0, x1, y1 = outline.bbox
    bw, bh = (x1 - x0), (y1 - y0)
    if bw <= 0 or bh <= 0:
        return {
            "kind": "rect",
            "id": "plate",
            "corner": [0.0, 0.0],
            "width": round(width_mm, 4),
            "height": round(height_mm, 4),
            "source": "cv",
        }
    # Page-normalised polygon → part-relative → millimetres. Y is flipped: raster
    # rows increase downward, CAD Y increases upward.
    points = [
        [
            round(((px - x0) / bw) * width_mm, 4),
            round((1.0 - (py - y0) / bh) * height_mm, 4),
        ]
        for px, py in outline.points
    ]
    deduped: list[list[float]] = []
    for p in points:
        if not deduped or abs(p[0] - deduped[-1][0]) > 1e-6 or abs(p[1] - deduped[-1][1]) > 1e-6:
            deduped.append(p)
    if len(deduped) < 3:
        return {
            "kind": "rect",
            "id": "plate",
            "corner": [0.0, 0.0],
            "width": round(width_mm, 4),
            "height": round(height_mm, 4),
            "source": "cv",
        }
    return {"kind": "polygon", "id": "plate", "points": deduped, "source": "cv"}


def _hole_features(
    geom: CVGeometry, width_mm: float, height_mm: float, diameter_mm: float
) -> list[dict[str, Any]]:
    """CV hole positions × an OCR diameter. Position is CV's; the value is OCR's."""
    margin = min(width_mm, height_mm) * EDGE_MARGIN_FRAC
    out: list[dict[str, Any]] = []
    for i, hole in enumerate(geom.holes):
        cx = hole.u * width_mm
        cy = (1.0 - hole.v) * height_mm          # raster-down → CAD-up
        if not (margin <= cx <= width_mm - margin and margin <= cy <= height_mm - margin):
            continue
        out.append(
            {
                "kind": "hole",
                "id": f"cvh{i + 1}",
                "center": [round(cx, 4), round(cy, 4)],
                "diameter": round(float(diameter_mm), 4),
            }
        )
    return out


def build_cv_ir(
    geom: CVGeometry,
    *,
    width_mm: float | None = None,
    height_mm: float | None = None,
    thickness_mm: float | None = None,
    hole_diameter_mm: float | None = None,
    units: str = "mm",
    corroborated: bool = False,
) -> dict[str, Any] | None:
    """Assemble a SketchIR dict from CV shape + OCR numbers.

    Returns ``None`` when there is no CV outline to build from — callers then keep
    whatever the OCR/VLM path produced. Never raises on partial input: missing
    numbers become clarify codes, not guesses.
    """
    if not geom.available or geom.outline is None:
        return None

    clarify: list[dict[str, str]] = []
    scale = resolve_scale(geom.outline, width_mm=width_mm, height_mm=height_mm)

    if scale is None:
        # Shape is known, size is not. Report what was actually seen and ask for one
        # reference dimension — strictly more useful than `no_entities`, and it does
        # not invent a number.
        return {
            "units": units,
            "view": "front",
            "entities": [],
            "dimensions": [],
            "features": [],
            "ops": [],
            "clarify": [
                {
                    "code": "dimension_reference_required",
                    "message_en": (
                        f"Detected a part outline ({geom.outline.corner_count} corners) "
                        f"with {len(geom.holes)} circular feature(s), but no reference "
                        f"dimension was readable. Confirm the overall width or height."
                    ),
                    "message_ja": (
                        f"外形（{geom.outline.corner_count} 角）と円形フィーチャー "
                        f"{len(geom.holes)} 個を検出しましたが、基準寸法が読み取れません。"
                        f"全体の幅または高さをご確認ください。"
                    ),
                }
            ],
            "metadata": {
                **geom.to_metadata(),
                "cv_scale_resolved": False,
                "geometry_source": "cv",
                "geometry_corroborated": False,
            },
        }

    w_mm, h_mm = scale
    t_mm = float(thickness_mm) if thickness_mm and 0.2 <= float(thickness_mm) <= 50.0 else None
    if t_mm is None:
        clarify.append(
            {
                "code": "thickness_required",
                "message_en": "Material thickness was not readable; confirm the plate gauge.",
                "message_ja": "板厚が読み取れませんでした。材料の板厚をご確認ください。",
            }
        )

    entities = [_outline_entity(geom, w_mm, h_mm)]
    is_disk = bool(entities and entities[0].get("kind") == "circle")
    if is_disk:
        # Square envelope for hole UV → mm (matches disk IR convention).
        od = float(entities[0]["diameter"])
        w_mm = h_mm = od
    features: list[dict[str, Any]] = []
    if geom.holes:
        if hole_diameter_mm and float(hole_diameter_mm) > 0:
            features = _hole_features(geom, w_mm, h_mm, float(hole_diameter_mm))
        else:
            # TRUST: CV owns the count and where they are; it must not invent Ø.
            clarify.append(
                {
                    "code": "hole_diameter_required",
                    "message_en": (
                        f"{len(geom.holes)} circular feature(s) detected and positioned, "
                        f"but no diameter was readable. Confirm the hole diameter."
                    ),
                    "message_ja": (
                        f"円形フィーチャーを {len(geom.holes)} 個検出し位置を特定しましたが、"
                        f"直径が読み取れません。穴径をご確認ください。"
                    ),
                }
            )

    profile_id = "disk" if is_disk else "plate"
    ops: list[dict[str, Any]] = []
    if t_mm is not None:
        ops.append({"kind": "extrude", "profile": profile_id, "height": round(t_mm, 4)})

    if is_disk:
        dimensions = [
            {"type": "diameter", "id": "d_outer", "value": round(w_mm, 4), "target": "outer",
             "source": "cv"},
            {"type": "diameter", "id": "d_disk", "value": round(w_mm, 4), "target": "disk",
             "source": "cv"},
        ]
    else:
        dimensions = [
            {"type": "linear", "id": "w", "value": round(w_mm, 4), "target": "plate.w",
             "source": "cv"},
            {"type": "linear", "id": "h", "value": round(h_mm, 4), "target": "plate.h",
             "source": "cv"},
        ]

    return {
        "units": units,
        "view": "front",
        "entities": entities,
        "dimensions": dimensions,
        "features": features,
        "ops": ops,
        "clarify": clarify,
        "metadata": {
            **geom.to_metadata(),
            "cv_scale_resolved": True,
            "geometry_source": "cv",
            # Corroboration is the guard that keeps a proposal lane from ever
            # claiming readiness by itself. Set by the caller when an independent
            # lane (OCR dimensions or the VLM) agrees with the CV shape.
            "geometry_corroborated": bool(corroborated),
            "cv_width_mm": round(w_mm, 4),
            "cv_height_mm": round(h_mm, 4),
            "cv_derived_from": (
                "width" if (width_mm and not height_mm)
                else "height" if (height_mm and not width_mm)
                else "both"
            ),
        },
    }


def corroborates(geom: CVGeometry, *, ocr_hole_count: int | None, aspect_mm: float | None) -> bool:
    """Does an independent lane agree with what CV saw?

    Two cheap, meaningful checks: the hole count matches OCR's expectation, and the
    outline's measured pixel aspect ratio matches the aspect implied by the OCR
    dimensions. Agreement between independent lanes is what upgrades a CV proposal
    from "seen" to "trusted"; disagreement leaves it a proposal.
    """
    agreed = False
    if ocr_hole_count is not None and geom.holes:
        if int(ocr_hole_count) == len(geom.holes):
            agreed = True
        else:
            return False                     # explicit disagreement is disqualifying
    if aspect_mm and geom.outline is not None:
        px_aspect = geom.outline.aspect
        if px_aspect > 0:
            rel = abs(px_aspect - float(aspect_mm)) / float(aspect_mm)
            if rel <= 0.15:
                agreed = True
            else:
                return False
    return agreed
