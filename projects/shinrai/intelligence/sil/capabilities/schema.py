"""Capability catalog schema validation (P4-M3)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from sil.dto.capability import Capability, LatencyClass, PlanConstraints
from sil.errors import ValidationError

_ALLOWED_PRODUCTS: frozenset[str] = frozenset({"corporate", "education", "factory"})
_LATENCY: frozenset[str] = frozenset({"realtime", "interactive", "batch"})


def parse_capability_record(raw: Mapping[str, Any], *, source: str) -> Capability:
    """Parse one capability mapping; reject digests and malformed fields."""
    if not isinstance(raw, Mapping):
        raise ValidationError(
            "sil.capability.invalid_record",
            f"capability record must be an object ({source})",
        )
    _reject_digest_keys(raw, where=f"capability:{source}")

    cap_id = raw.get("capability_id")
    if not isinstance(cap_id, str) or not cap_id.strip():
        raise ValidationError(
            "sil.capability.missing_id",
            f"capability_id required ({source})",
            field="capability_id",
        )
    cap_id = cap_id.strip()
    if "digest" in cap_id.lower():
        raise ValidationError(
            "sil.intent.digest_forbidden",
            "capability_id must not contain digest",
            field="capability_id",
        )

    requires = _str_tuple(raw.get("requires", []), field="requires", source=source)
    provides = _str_tuple(raw.get("provides", []), field="provides", source=source)
    degrade_to = _str_tuple(raw.get("degrade_to", []), field="degrade_to", source=source)
    products = _str_tuple(raw.get("products", []), field="products", source=source)
    if not products:
        raise ValidationError(
            "sil.capability.missing_products",
            f"products must be non-empty ({source})",
            field="products",
        )
    for p in products:
        if p not in _ALLOWED_PRODUCTS:
            raise ValidationError(
                "sil.capability.invalid_product",
                f"unknown product {p!r} in {source}",
                field="products",
            )

    constraints_raw = raw.get("constraints") or {}
    if not isinstance(constraints_raw, Mapping):
        raise ValidationError(
            "sil.capability.invalid_constraints",
            f"constraints must be an object ({source})",
            field="constraints",
        )
    _reject_digest_keys(constraints_raw, where=f"constraints:{source}")
    constraints = _parse_constraints(constraints_raw, source=source)

    return Capability(
        capability_id=cap_id,
        requires=requires,
        provides=provides,
        constraints=constraints,
        degrade_to=degrade_to,
        products=products,
    )


def _parse_constraints(raw: Mapping[str, Any], *, source: str) -> PlanConstraints:
    max_tokens = raw.get("max_tokens")
    if max_tokens is not None and (
        isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 0
    ):
        raise ValidationError(
            "sil.capability.invalid_constraints",
            f"max_tokens must be a non-negative int ({source})",
            field="constraints",
        )
    latency = raw.get("latency_class")
    if latency is not None and latency not in _LATENCY:
        raise ValidationError(
            "sil.capability.invalid_constraints",
            f"latency_class invalid ({source})",
            field="constraints",
        )
    latency_class = cast(LatencyClass | None, latency)
    return PlanConstraints(
        max_tokens=max_tokens,
        latency_class=latency_class,
        citation_required=bool(raw.get("citation_required", False)),
        moat_required=bool(raw.get("moat_required", False)),
    )


def _str_tuple(raw: object, *, field: str, source: str) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise ValidationError(
            "sil.capability.invalid_list",
            f"{field} must be a list ({source})",
            field=field,
        )
    out: list[str] = []
    for i, item in enumerate(raw):
        if not isinstance(item, str) or not item.strip():
            raise ValidationError(
                "sil.capability.invalid_list",
                f"{field}[{i}] must be a non-empty string ({source})",
                field=field,
            )
        if "digest" in item.lower():
            raise ValidationError(
                "sil.intent.digest_forbidden",
                f"{field} must not contain digest material",
                field=field,
            )
        out.append(item.strip())
    return tuple(out)


def _reject_digest_keys(payload: Mapping[str, Any], *, where: str) -> None:
    for key in payload:
        lowered = str(key).lower()
        if "digest" in lowered:
            raise ValidationError(
                "sil.intent.digest_forbidden",
                f"digest-related field {key!r} forbidden in {where}",
                field=str(key),
            )
