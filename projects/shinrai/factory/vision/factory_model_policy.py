"""Factory model-pool policy.

The models are specialists in one evidence workflow, not competing CAD
authorities. The policy is intentionally pure so the API, evaluator, and WS
model switcher can make the same routing decision.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    role: str
    url_env: str
    default_url: str
    model_env: str
    default_model: str
    eval_only: bool = False
    # warm_required = product plane keeps it resident; cold_ok = may auto-warm.
    residency: str = "warm_required"


MODEL_POOL: dict[str, ModelSpec] = {
    "gemma12b": ModelSpec(
        key="gemma12b",
        label="Gemma 4 12B native vision",
        role="fast_visual_requirements",
        url_env="FACTORY_12B_VISION_URL",
        default_url="http://127.0.0.1:8005/v1",
        model_env="FACTORY_12B_VISION_MODEL",
        default_model="factory-vision",
        residency="cold_ok",  # eval / mutual-exclusion window — not product default
    ),
    "supernova7b": ModelSpec(
        key="supernova7b",
        label="SenseNova-Vision 7B MoT",
        role="geometry_independent_check",
        url_env="FACTORY_SUPERNOVA_VL_URL",
        default_url="http://127.0.0.1:8012/v1",
        model_env="FACTORY_SUPERNOVA_VL_MODEL",
        default_model="sensenova/SenseNova-Vision-7B-MoT",
        eval_only=True,
        residency="cold_ok",
    ),
    "gemma26b": ModelSpec(
        key="gemma26b",
        label="Gemma 4 26B-A4B",
        role="deep_visual_verifier",
        url_env="FACTORY_GENIUS_URL",
        default_url="http://127.0.0.1:8003/v1",
        model_env="FACTORY_VISION_MODEL",
        default_model="gemma-4-26b",
        residency="warm_required",
    ),
}

ALIASES = {
    "gemma": "gemma26b",
    "production": "gemma26b",
    "26b": "gemma26b",
    "12b": "gemma12b",
    "vision12b": "gemma12b",
    "supernova": "supernova7b",
    "7b": "supernova7b",
}


def normalize_model_key(value: str) -> str:
    key = (value or "").strip().lower()
    return ALIASES.get(key, key)


def model_spec(value: str) -> ModelSpec:
    key = normalize_model_key(value)
    try:
        return MODEL_POOL[key]
    except KeyError as exc:
        raise ValueError(f"unknown Factory model: {value!r}") from exc


def model_pool_turns(
    *,
    page_count: int,
    complexity: str = "complex",
    available: set[str] | None = None,
) -> list[str]:
    """Return the ordered model turns for one document.

    12B is the fast visual reader. Supernova is an independent geometry
    opinion for evaluation/licensed deployments. 26B arbitrates conflicts and
    performs deep review. CAD emission remains deterministic after this list.
    """
    candidates = ["gemma12b"]
    if complexity == "complex" or page_count > 1:
        candidates.append("supernova7b")
    candidates.append("gemma26b")
    if available is None:
        return candidates
    normalized = {normalize_model_key(item) for item in available}
    return [key for key in candidates if key in normalized]


def model_pool_decision(rows: list[dict[str, object]], requested: list[str]) -> str:
    """Choose a conservative disposition from sequential model results."""
    requested_keys = [normalize_model_key(item) for item in requested]
    seen = {normalize_model_key(str(row.get("model") or "")) for row in rows}
    if any(key not in seen for key in requested_keys):
        return "incomplete_model_pool"
    families = {str(row.get("part_family") or "unknown") for row in rows}
    statuses = {str(row.get("status") or "failed") for row in rows}
    if len(families) > 1 or len(statuses) > 1:
        return "escalate_to_26b_or_human"
    if any(not bool(row.get("ok")) for row in rows):
        return "human_review"
    return "deterministic_verify_then_emit"
