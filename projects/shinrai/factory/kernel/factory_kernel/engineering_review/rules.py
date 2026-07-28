"""Engineering rule validation (§9) and missing information (§12).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

A rule here is not a lint. Each one encodes something a design engineer would
refuse to sign off, and each violation carries four things or it does not ship:

    severity · responsible stage · engineering consequence · recommended repair

**Responsibility is derived, never guessed.** The stage named is the one whose IR
delta introduced the offending element — read out of the version chain by
:mod:`.context`, not the stage where the symptom happened to surface.

**These rules are advisory.** ``verify.py`` remains the sole authority on whether
geometry is emittable (ADR-0007). A ``blocking`` violation here means "a reviewer
should not release this", never "the pipeline should have refused" — the review
runs after the fact and changes nothing.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from factory_kernel.concepts import CONCEPTS, REQUIRED_PROPERTIES, concept_tokens_in_text
from factory_kernel.trace import StageId

from .context import ReviewContext
from .model import (
    Basis,
    MissingInformation,
    RuleViolation,
    Severity,
    TraceRef,
    TraceRefKind,
)


def _element_ref(key: str, stage: StageId | None, version: int | None = None,
                 detail: str = "") -> TraceRef:
    return TraceRef(kind=TraceRefKind.IR_ELEMENT, ref=key, stage=stage,
                    ir_version=version, detail_en=detail)


def _rule_ref(code: str) -> TraceRef:
    return TraceRef(kind=TraceRefKind.RULE, ref=code,
                    detail_en="deterministic engineering rule evaluated on the stored record")


# ── §9 rules ──────────────────────────────────────────────────────────────────

def _dimension_without_evidence(ctx: ReviewContext) -> list[RuleViolation]:
    out: list[RuleViolation] = []
    for hist in ctx.elements_in("dimensions"):
        if not hist.present_at_end or hist.evidenced:
            continue
        name = hist.key.split(":", 1)[-1]
        out.append(RuleViolation(
            code="dimension_without_drawing_evidence",
            title_en="Dimension created without drawing evidence",
            title_ja="図面根拠のない寸法",
            severity=Severity.CRITICAL,
            basis=Basis.VERIFIED,
            responsible_stage=hist.created_by,
            subject=hist.key,
            detail_en=(
                f"{name} was introduced into the model with no annotation on the drawing "
                "supporting its value."
            ),
            consequence_en=(
                "The size is an assumption presented as a specification. A part cut to it "
                "may be dimensionally wrong with nothing in the record showing why."
            ),
            consequence_ja=(
                "この寸法は仮定であり仕様ではありません。この値で加工すると寸法不良になる可能性があります。"
            ),
            repair_en=(
                "Re-read the drawing for the missing value, or have the operator confirm it "
                "so the dimension carries an explicit human source."
            ),
            repair_ja="図面を再読取するか、オペレーターが値を確認して根拠を明示してください。",
            blocking=True,
            provenance=[_element_ref(hist.key, hist.created_by, hist.created_version),
                        _rule_ref("dimension_without_drawing_evidence")],
        ))
    return out


def _feature_without_geometric_support(ctx: ReviewContext) -> list[RuleViolation]:
    """A feature must sit on something. A hole with no parent body is not a hole."""
    ir = ctx.final_ir or {}
    entity_ids = {
        str(e.get("id")) for e in (ir.get("entities") or [])
        if isinstance(e, dict) and e.get("id")
    }
    has_body = bool(entity_ids) or bool(ir.get("ops"))
    out: list[RuleViolation] = []
    for hist in ctx.elements_in("features"):
        if not hist.present_at_end:
            continue
        parent = hist.item.get("parent") or hist.item.get("entity_id") or hist.item.get("on")
        orphan = (not has_body) or (isinstance(parent, str) and parent and parent not in entity_ids)
        if not orphan:
            continue
        out.append(RuleViolation(
            code="feature_without_geometric_support",
            title_en="Feature has no supporting geometry",
            title_ja="支持形状のないフィーチャ",
            severity=Severity.MAJOR,
            basis=Basis.VERIFIED,
            responsible_stage=hist.created_by,
            subject=hist.key,
            detail_en=(
                f"{hist.element_type} {hist.key.split(':', 1)[-1]} references "
                + (f"'{parent}', which is not an element of this model."
                   if parent else "no body, and the model carries no body to place it on.")
            ),
            consequence_en=(
                "The feature cannot be located on the part. It will either be dropped at "
                "emit or placed at an arbitrary datum."
            ),
            consequence_ja="部品上に位置決めできず、出力時に欠落または任意位置になります。",
            repair_en="Re-establish the base body before feature placement, or bind the "
                      "feature to an existing face.",
            repair_ja="フィーチャ配置前に基本形状を確立するか、既存面に紐付けてください。",
            blocking=True,
            provenance=[_element_ref(hist.key, hist.created_by, hist.created_version),
                        _rule_ref("feature_without_geometric_support")],
        ))
    return out


def _constraint_references_missing_entity(ctx: ReviewContext) -> list[RuleViolation]:
    ir = ctx.final_ir or {}
    known = {
        str(item.get("id"))
        for collection in ("entities", "features", "dimensions")
        for item in (ir.get(collection) or [])
        if isinstance(item, dict) and item.get("id")
    }
    out: list[RuleViolation] = []
    for hist in ctx.elements_in("relationships"):
        if not hist.present_at_end:
            continue
        members = hist.item.get("members") or hist.item.get("refs") or []
        dangling = [m for m in members if isinstance(m, str) and m and m not in known]
        if not dangling:
            continue
        out.append(RuleViolation(
            code="constraint_references_missing_entity",
            title_en="Constraint references an element that does not exist",
            title_ja="存在しない要素を参照する拘束",
            severity=Severity.MAJOR,
            basis=Basis.VERIFIED,
            responsible_stage=hist.created_by,
            subject=hist.key,
            detail_en=(
                f"{hist.element_type} references {', '.join(dangling[:4])}, which "
                "no longer exist in the model."
            ),
            consequence_en=(
                "The relationship cannot be enforced, so the features it was meant to tie "
                "together are positioned independently and may drift."
            ),
            consequence_ja="拘束が適用されず、対象フィーチャの位置が独立して決まります。",
            repair_en="Rebuild the constraint graph after the feature set settled, so it "
                      "references only surviving elements.",
            repair_ja="フィーチャ確定後に拘束グラフを再構築してください。",
            blocking=False,
            provenance=[_element_ref(hist.key, hist.created_by, hist.created_version),
                        _rule_ref("constraint_references_missing_entity")],
        ))
    return out


def _duplicate_dimensions(ctx: ReviewContext) -> list[RuleViolation]:
    """Two dimensions describing the same thing is an over-constrained drawing —
    and in a reconstruction it usually means the same annotation was read twice."""
    buckets: dict[tuple[str, Any], list[str]] = defaultdict(list)
    for hist in ctx.elements_in("dimensions"):
        if not hist.present_at_end:
            continue
        item = hist.item
        kind = str(item.get("dim_type") or item.get("kind") or "")
        value = item.get("value")
        target = item.get("target") or item.get("ref") or item.get("of") or ""
        if value is None or not kind:
            continue
        buckets[(f"{kind}:{target}", value)].append(hist.key)

    out: list[RuleViolation] = []
    for (signature, value), keys in sorted(buckets.items()):
        if len(keys) < 2:
            continue
        stage = ctx.elements[keys[-1]].created_by
        out.append(RuleViolation(
            code="duplicate_dimension",
            title_en="The same dimension is stated more than once",
            title_ja="寸法の重複",
            severity=Severity.ADVISORY,
            basis=Basis.VERIFIED,
            responsible_stage=stage,
            subject=", ".join(keys),
            detail_en=f"{len(keys)} dimensions describe {signature} as {value}.",
            consequence_en=(
                "Over-constrained input. If the duplicates ever disagree after an edit, "
                "which one governs is undefined."
            ),
            consequence_ja="過拘束です。編集後に値が食い違った場合、どちらが優先されるか不定です。",
            repair_en="Keep the annotation nearest the feature and drop the duplicates.",
            repair_ja="フィーチャに最も近い記載を残し、重複を削除してください。",
            blocking=False,
            provenance=[_element_ref(k, ctx.elements[k].created_by) for k in keys[:4]]
                       + [_rule_ref("duplicate_dimension")],
        ))
    return out


def _floating_geometry(ctx: ReviewContext) -> list[RuleViolation]:
    """An entity nothing references and no operation consumes is not part of the part."""
    ir = ctx.final_ir or {}
    referenced: set[str] = set()
    for collection in ("features", "dimensions", "relationships", "ops"):
        for item in ir.get(collection) or []:
            if not isinstance(item, dict):
                continue
            for value in item.values():
                if isinstance(value, str):
                    referenced.add(value)
                elif isinstance(value, list):
                    referenced.update(v for v in value if isinstance(v, str))

    entities = [e for e in ctx.elements_in("entities") if e.present_at_end]
    if len(entities) < 2:
        return []                 # a single outline is the body, not floating

    out: list[RuleViolation] = []
    for hist in entities:
        eid = str(hist.item.get("id") or "")
        if not eid or eid in referenced:
            continue
        out.append(RuleViolation(
            code="floating_geometry",
            title_en="Geometry present but unused",
            title_ja="未使用の浮遊形状",
            severity=Severity.ADVISORY,
            basis=Basis.VERIFIED,
            responsible_stage=hist.created_by,
            subject=hist.key,
            detail_en=(
                f"Entity {eid} ({hist.element_type}) is not consumed by any operation, "
                "feature or dimension."
            ),
            consequence_en=(
                "Either a real drawing element was recognised and never used — a silent "
                "loss of intent — or spurious geometry was introduced. Both matter."
            ),
            consequence_ja="図面要素が未使用のまま失われたか、不要な形状が混入しています。",
            repair_en="Confirm whether this outline belongs to the part; if it does, bind "
                      "it to an operation.",
            repair_ja="この輪郭が部品に属するか確認し、必要なら操作に紐付けてください。",
            blocking=False,
            provenance=[_element_ref(hist.key, hist.created_by, hist.created_version),
                        _rule_ref("floating_geometry")],
        ))
    return out


def _broken_topology(ctx: ReviewContext) -> list[RuleViolation]:
    codes = ctx.warning_codes() & {
        "topology_mismatch", "feature_count_underfit", "qa_drawing_mismatch",
        "degraded_flat_plate", "degraded_disk", "degraded_shaft",
    }
    if not codes:
        return []
    stage = next(
        (st.stage for st in ctx.trace.stages
         if any(w.code in codes for w in st.warnings)),
        None,
    )
    return [RuleViolation(
        code="broken_topology",
        title_en="Reconstructed topology disagrees with the drawing",
        title_ja="位相が図面と一致しません",
        severity=Severity.MAJOR,
        basis=Basis.OBSERVED,
        responsible_stage=stage,
        subject=", ".join(sorted(codes)),
        detail_en=(
            "The reconstructed shape class or feature count does not match what the drawing "
            "shows; the run recorded the disagreement itself."
        ),
        consequence_en=(
            "The shape class of the reconstruction does not match what the drawing shows. "
            "Sizes measured on it describe a different part."
        ),
        consequence_ja="再構成された形状種別が図面と異なり、寸法は別部品を表しています。",
        repair_en="Re-run detection with the correct part family before trusting any "
                  "dimension on this model.",
        repair_ja="正しい部品種別で認識を再実行してください。",
        blocking=True,
        provenance=[TraceRef(kind=TraceRefKind.FINDING, ref=c, stage=stage) for c in sorted(codes)]
                   + [_rule_ref("broken_topology")],
    )]


def _conflicting_tolerance(ctx: ReviewContext) -> list[RuleViolation]:
    mfg = ctx.manufacturing
    tolerance = mfg.get("tolerance")
    if not tolerance:
        return []
    per_element = {
        hist.key: hist.item.get("tolerance")
        for hist in ctx.elements_in("dimensions")
        if hist.present_at_end and hist.item.get("tolerance")
    }
    conflicting = {
        k: v for k, v in per_element.items()
        if str(v).strip() and str(v).strip() != str(tolerance).strip()
    }
    # A per-dimension tolerance overriding a general note is normal practice; only
    # report when several disagree with the general note AND with each other.
    if len(set(map(str, conflicting.values()))) < 2:
        return []
    return [RuleViolation(
        code="conflicting_tolerance",
        title_en="Tolerance specifications conflict",
        title_ja="公差指定の矛盾",
        severity=Severity.MAJOR,
        basis=Basis.VERIFIED,
        responsible_stage=StageId.MECHANICAL_UNDERSTANDING,
        subject=", ".join(sorted(conflicting)),
        detail_en=(
            f"The general tolerance is {tolerance}, while individual dimensions carry "
            + ", ".join(sorted({str(v) for v in conflicting.values()}))
            + " with no stated precedence."
        ),
        consequence_en=(
            "Which tolerance governs is undefined, so the part may be inspected against a "
            "different limit than it was cut to."
        ),
        consequence_ja="適用される公差が不定で、加工と検査の基準が食い違う恐れがあります。",
        repair_en="Confirm the governing tolerance with the customer before quotation.",
        repair_ja="見積前に適用公差を客先に確認してください。",
        blocking=False,
        provenance=[_rule_ref("conflicting_tolerance")],
    )]


def _part_family_changed_without_evidence(ctx: ReviewContext) -> list[RuleViolation]:
    """The estimate and the parsed verdict may differ — that is the system working.
    A CHANGE after the geometry was already built is a different matter."""
    estimate = str(
        ctx.understanding(StageId.MECHANICAL_UNDERSTANDING).get("part_type") or ""
    ).strip().lower()
    settled = str(ctx.part_family or "").strip().lower()
    if not estimate or not settled or estimate == settled or settled == "unknown":
        return []

    # Only a problem when nothing in the drawing text supports the change.
    tokens = {k for k, _ in concept_tokens_in_text(ctx.ocr_text)}
    if tokens:
        return []
    return [RuleViolation(
        code="part_family_changed_without_evidence",
        title_en="Part family changed with no supporting evidence",
        title_ja="根拠のない部品種別変更",
        severity=Severity.MAJOR,
        basis=Basis.VERIFIED,
        responsible_stage=StageId.FEATURE_RECOGNITION,
        subject=f"{estimate} → {settled}",
        detail_en=(
            f"The part was first understood as '{estimate}' and reconstructed as "
            f"'{settled}', but the drawing text carries no feature annotation supporting "
            "the change."
        ),
        consequence_en=(
            "A wrong part family selects a wrong reconstruction strategy. Every size on the "
            "resulting model describes a shape the drawing may not show."
        ),
        consequence_ja="部品種別が誤ると再構成方針全体が誤り、寸法は別形状を表します。",
        repair_en="Confirm the part family with the operator before reconstruction proceeds.",
        repair_ja="再構成前にオペレーターへ部品種別を確認してください。",
        blocking=True,
        provenance=[
            TraceRef(kind=TraceRefKind.STAGE, ref=StageId.MECHANICAL_UNDERSTANDING.value,
                     stage=StageId.MECHANICAL_UNDERSTANDING, detail_en=f"estimated {estimate}"),
            _rule_ref("part_family_changed_without_evidence"),
        ],
    )]


def _incomplete_feature_specification(ctx: ReviewContext) -> list[RuleViolation]:
    """Detected but not machinable — the distinction the knowledge graph exists for."""
    out: list[RuleViolation] = []
    for concept, gaps in sorted(ctx.incomplete.items()):
        spec = CONCEPTS.get(concept)
        required = REQUIRED_PROPERTIES.get(concept, ())
        out.append(RuleViolation(
            code="incomplete_feature_specification",
            title_en="Feature recognised but not fully specified",
            title_ja="仕様が不完全なフィーチャ",
            severity=Severity.MAJOR if (spec and spec.structural) else Severity.ADVISORY,
            basis=Basis.VERIFIED,
            responsible_stage=spec.owner if spec else None,
            subject=concept,
            detail_en=(
                f"{spec.label_en if spec else concept} is present but missing "
                f"{', '.join(gaps)} (required: {', '.join(required) or 'n/a'})."
            ),
            consequence_en=(
                "The feature cannot be machined as stated — it is visible in the model but "
                "not manufacturable from it."
            ),
            consequence_ja="記載内容では加工できません。モデル上は見えても製造情報が不足しています。",
            repair_en=f"Recover {', '.join(gaps)} from the drawing, or ask the operator.",
            repair_ja=f"{'、'.join(gaps)} を図面から取得するか、オペレーターに確認してください。",
            blocking=bool(spec and spec.structural),
            provenance=[TraceRef(kind=TraceRefKind.CONCEPT, ref=concept,
                                 stage=spec.owner if spec else None),
                        _rule_ref("incomplete_feature_specification")],
        ))
    return out


#: Every rule, evaluated in order. Adding one is additive; none may mutate ``ctx``.
RULES = (
    _dimension_without_evidence,
    _feature_without_geometric_support,
    _constraint_references_missing_entity,
    _duplicate_dimensions,
    _floating_geometry,
    _broken_topology,
    _conflicting_tolerance,
    _part_family_changed_without_evidence,
    _incomplete_feature_specification,
)


def validate(ctx: ReviewContext) -> list[RuleViolation]:
    """Run every engineering rule. Deterministic and side-effect free."""
    out: list[RuleViolation] = []
    for rule in RULES:
        try:
            out.extend(rule(ctx))
        except Exception:  # noqa: BLE001 — one bad rule must not void the review
            continue
    out.sort(key=lambda v: (-_SEVERITY_SORT[v.severity], v.code, v.subject))
    return out


_SEVERITY_SORT = {
    Severity.INFO: 0, Severity.ADVISORY: 1, Severity.MAJOR: 2, Severity.CRITICAL: 3,
}


# ── §12 missing engineering information ───────────────────────────────────────

#: What a complete manufacturing drawing supplies, and what its absence costs.
#: Deliberately NOT added to the closed concept vocabulary — extending that is a
#: version bump that retroactively moves every coverage number (ADR-0008 §1).
_EXPECTED_INFORMATION: tuple[dict[str, Any], ...] = (
    {
        "key": "material", "label_en": "Material", "label_ja": "材質",
        "severity": Severity.CRITICAL, "blocking": True,
        "effect_en": "Nothing can be quoted or cut without it: stock, process and price all "
                     "depend on the material.",
        "effect_ja": "材質が不明では、素材・工程・価格のいずれも確定できません。",
        "hints": ("SPHC", "SS400", "SUS", "A5052", "材質", "MATERIAL"),
    },
    {
        "key": "tolerance", "label_en": "Dimensional tolerance", "label_ja": "寸法公差",
        "severity": Severity.MAJOR, "blocking": False,
        "effect_en": "Without a stated tolerance the shop applies its own general tolerance, "
                     "which may be looser than the fit requires.",
        "effect_ja": "公差の指定がないと、工場の一般公差が適用され嵌合精度を満たさない恐れがあります。",
        "hints": ("公差", "TOLERANCE", "±", "H7", "JIS B 0405"),
    },
    {
        "key": "surface_finish", "label_en": "Surface finish", "label_ja": "表面処理",
        "severity": Severity.ADVISORY, "blocking": False,
        "effect_en": "Affects cost and corrosion behaviour; omitted finishes are a common "
                     "source of post-delivery dispute.",
        "effect_ja": "コストと防錆に影響し、納入後のトラブル要因になります。",
        "hints": ("表面処理", "SURFACE", "Ra", "メッキ", "PLATING", "ANODIZ"),
    },
    {
        "key": "heat_treatment", "label_en": "Heat treatment", "label_ja": "熱処理",
        "severity": Severity.ADVISORY, "blocking": False,
        "effect_en": "Changes both the process route and the finished dimensions.",
        "effect_ja": "工程順と仕上がり寸法の双方に影響します。",
        "hints": ("熱処理", "焼入", "HEAT TREAT", "HRC"),
    },
    {
        "key": "datum", "label_en": "Datum reference", "label_ja": "データム",
        "severity": Severity.MAJOR, "blocking": False,
        "effect_en": "Without a datum, every position is measured from an assumed origin, so "
                     "inspection cannot reproduce the intent.",
        "effect_ja": "データムがないと基準が仮定となり、検査で意図を再現できません。",
        "hints": ("DATUM", "データム", "基準面"),
    },
    {
        "key": "thread_specification", "label_en": "Thread specification", "label_ja": "ねじ仕様",
        "severity": Severity.MAJOR, "blocking": False,
        "effect_en": "A tapped hole with no designation cannot be produced; pitch and class "
                     "are not inferable from the diameter alone.",
        "effect_ja": "呼びのないねじ穴は加工できません。ピッチと等級は径から推定できません。",
        "hints": ("M3", "M4", "M5", "M6", "M8", "M10", "M12", "タップ", "TAP"),
    },
    {
        "key": "hole_depth", "label_en": "Hole depth", "label_ja": "穴深さ",
        "severity": Severity.MAJOR, "blocking": False,
        "effect_en": "A blind hole with no depth is not manufacturable; a through hole must "
                     "say so explicitly.",
        "effect_ja": "深さのない止まり穴は加工できません。貫通の明示も必要です。",
        "hints": ("深さ", "DEPTH", "止まり穴", "BLIND"),
    },
    {
        "key": "centerline", "label_en": "Centreline / axis reference", "label_ja": "中心線",
        "severity": Severity.ADVISORY, "blocking": False,
        "effect_en": "Symmetry and hole positions become assumptions rather than "
                     "specifications.",
        "effect_ja": "対称性や穴位置が仕様ではなく仮定になります。",
        "hints": ("中心線", "CENTERLINE", "Cℓ", "対称"),
    },
)


def _information_relevant(ctx: ReviewContext, key: str) -> bool:
    """Does this part need this specification at all?

    A flat plate with no threads does not need a thread designation, and reporting
    one as "missing" turns the §12 list into noise that a reviewer learns to skip.
    Relevance is decided from the part itself, never from a global checklist.
    """
    features = [f for f in ctx.elements_in("features") if f.present_at_end]
    if key == "thread_specification":
        threaded = any(
            t in (f.element_type or "").lower() for f in features for t in ("thread", "tap")
        )
        return threaded or "thread" in ctx.expected_concepts()
    if key in ("datum", "centerline"):
        # Both only mean something once there is a feature whose POSITION matters.
        return bool(features)
    if key == "hole_depth":
        return any("hole" in (f.element_type or "").lower() for f in features)
    return True


def _information_present(ctx: ReviewContext, key: str) -> bool:
    mfg = ctx.manufacturing
    meta = ctx.metadata
    if mfg.get(key) or meta.get(key):
        return True
    if key == "thread_specification":
        return any(
            h.item.get("designation") or h.item.get("thread_spec")
            for h in ctx.elements_in("features") if h.present_at_end
        ) or "thread" in ctx.final_concepts
    if key == "hole_depth":
        holes = [
            h for h in ctx.elements_in("features")
            if h.present_at_end and "hole" in (h.element_type or "").lower()
        ]
        if not holes:
            return True                     # nothing needs a depth
        return any(h.item.get("depth") or (h.item.get("params") or {}).get("depth") for h in holes)
    if key == "datum":
        return any(
            "datum" in str(r.item.get("type") or r.item.get("kind") or "").lower()
            for r in ctx.elements_in("relationships") if r.present_at_end
        )
    if key == "centerline":
        return "symmetry" in ctx.final_concepts or "concentricity" in ctx.final_concepts
    return False


def missing_information(ctx: ReviewContext) -> list[MissingInformation]:
    """What a complete drawing supplies that this reconstruction does not carry.

    ``hinted_in_drawing`` is the sharp case: the annotation IS on the sheet and
    still did not reach the model. That is an extraction defect, not a customer
    question, and the two need different follow-up.
    """
    text = (ctx.ocr_text or "").upper()
    out: list[MissingInformation] = []
    for spec in _EXPECTED_INFORMATION:
        key = str(spec["key"])
        if not _information_relevant(ctx, key) or _information_present(ctx, key):
            continue
        hinted = any(str(h).upper() in text for h in spec["hints"]) if text else False
        effect = str(spec["effect_en"])
        if hinted:
            effect += (
                " The drawing appears to state it, so this is an extraction gap rather than "
                "a question for the customer."
            )
        out.append(MissingInformation(
            key=key,
            label_en=str(spec["label_en"]),
            label_ja=str(spec["label_ja"]),
            severity=spec["severity"],                       # type: ignore[arg-type]
            manufacturing_effect_en=effect,
            manufacturing_effect_ja=str(spec["effect_ja"]),
            hinted_in_drawing=hinted,
            blocking=bool(spec["blocking"]),
            provenance=[TraceRef(
                kind=TraceRefKind.OCR_SPAN if hinted else TraceRefKind.IR_VERSION,
                ref=key,
                detail_en=("matched in the drawing text but absent from the model"
                           if hinted else "absent from the committed model"),
            )],
        ))
    out.sort(key=lambda m: (-_SEVERITY_SORT[m.severity], m.key))
    return out
