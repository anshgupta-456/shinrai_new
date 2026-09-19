"""Product roles: frozen slots a plugin may fill.

The runtime still does not know any model family. A role is a capability predicate
plus the gateway alias names Core already calls. Binding a plugin is
``role_fits`` then an admin flip of ``aliases_for(role)``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from spark.common.result import Err, Ok, Outcome
from spark.interfaces.runner import Feature, Modality
from spark.models.manifest import ModelManifest, ResidencyClass, RunnerKind

COMPONENT: Final = "models.roles"


class ProductRole(StrEnum):
    GENIUS = "genius"
    EMBED = "embed"
    RERANK = "rerank"
    FASTLANE = "fastlane"
    VISION = "vision"
    FACTORY_VISION_12B = "factory-vision-12b"
    OCR = "ocr"
    ASR = "asr"
    HERMES = "hermes"
    INGEST = "ingest"
    SEARCH = "search"
    RENDER = "render"
    COMPILE = "compile"
    HERMES_EDUCATION = "hermes-education"
    HERMES_FACTORY = "hermes-factory"


BOOT_ORDER: Final[tuple[ProductRole, ...]] = (
    ProductRole.EMBED,
    ProductRole.RERANK,
    ProductRole.GENIUS,
    ProductRole.VISION,
    ProductRole.FACTORY_VISION_12B,
    ProductRole.FASTLANE,
)

_SKU_REQUIRED: Final[dict[str, tuple[ProductRole, ...]]] = {
    "corporate": (ProductRole.EMBED, ProductRole.RERANK, ProductRole.GENIUS),
    "education": (ProductRole.EMBED, ProductRole.RERANK, ProductRole.GENIUS),
    "factory": (
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
        ProductRole.VISION,
    ),
}

_GENIUS_RUNNERS: Final[frozenset[RunnerKind]] = frozenset(
    {RunnerKind.LLAMACPP, RunnerKind.VLLM}
)


@dataclass(frozen=True, slots=True)
class RoleFitError:
    role: ProductRole
    code: str
    detail: str


def aliases_for(role: ProductRole) -> tuple[str, ...]:  # noqa: PLR0911 — one return per role
    if role is ProductRole.GENIUS:
        return ("genius", "shinrai-genius")
    if role is ProductRole.EMBED:
        return ("embed",)
    if role is ProductRole.RERANK:
        return ("rerank",)
    if role is ProductRole.FASTLANE:
        return ("shinrai-fast",)
    if role is ProductRole.VISION:
        return ("factory-vlm",)
    if role is ProductRole.FACTORY_VISION_12B:
        return ("factory-vision-12b", "factory-vision")
    if is_sidecar_role(role):
        return ()
    raise RuntimeError(f"unhandled role {role}")


def is_sidecar_role(role: ProductRole) -> bool:
    return role in {
        ProductRole.OCR,
        ProductRole.ASR,
        ProductRole.HERMES,
        ProductRole.INGEST,
        ProductRole.SEARCH,
        ProductRole.RENDER,
        ProductRole.COMPILE,
        ProductRole.HERMES_EDUCATION,
        ProductRole.HERMES_FACTORY,
    }


def required_roles(sku: str) -> tuple[ProductRole, ...]:
    try:
        return _SKU_REQUIRED[sku]
    except KeyError:
        raise ValueError(f"unknown sku: {sku}") from None


def role_fits(  # noqa: PLR0911,PLR0912 — one return per refusal reason, by design
    role: ProductRole, manifest: ModelManifest
) -> Outcome[None, RoleFitError]:
    langs = frozenset(manifest.capabilities.languages)
    feats = frozenset(manifest.capabilities.features)
    mods = frozenset(manifest.capabilities.modalities)
    runner = manifest.runtime.runner

    if role is ProductRole.GENIUS:
        if runner not in _GENIUS_RUNNERS:
            return Err(
                RoleFitError(role, "wrong_runner", f"genius requires llamacpp|vllm, got {runner}")
            )
        for need in (Feature.CHAT, Feature.TOOLS):
            if need not in feats:
                return Err(RoleFitError(role, "missing_feature", need.value))
        for lang in ("ja", "en"):
            if lang not in langs:
                return Err(RoleFitError(role, "missing_language", lang))
        if manifest.policy.residency_class is not ResidencyClass.LLM:
            return Err(
                RoleFitError(role, "wrong_residency", manifest.policy.residency_class.value)
            )
        return Ok(None)

    if role is ProductRole.EMBED:
        if runner is not RunnerKind.EMBEDDINGS:
            return Err(
                RoleFitError(role, "wrong_runner", f"embed requires embeddings, got {runner}")
            )
        if Modality.EMBEDDING not in mods:
            return Err(RoleFitError(role, "missing_modality", "embedding"))
        return Ok(None)

    if role is ProductRole.RERANK:
        if runner is not RunnerKind.RERANK:
            return Err(RoleFitError(role, "wrong_runner", f"rerank requires rerank, got {runner}"))
        if Modality.RERANK not in mods:
            return Err(RoleFitError(role, "missing_modality", "rerank"))
        return Ok(None)

    if role is ProductRole.VISION:
        if Modality.VISION not in mods:
            return Err(RoleFitError(role, "missing_modality", "vision"))
        return Ok(None)

    if role is ProductRole.FACTORY_VISION_12B:
        if runner not in _GENIUS_RUNNERS:
            return Err(
                RoleFitError(
                    role,
                    "wrong_runner",
                    f"factory-vision-12b requires llamacpp|vllm, got {runner}",
                )
            )
        if Modality.VISION not in mods:
            return Err(RoleFitError(role, "missing_modality", "vision"))
        if Feature.CHAT not in feats:
            return Err(RoleFitError(role, "missing_feature", Feature.CHAT.value))
        if manifest.policy.residency_class is not ResidencyClass.AUXILIARY:
            return Err(
                RoleFitError(
                    role,
                    "wrong_residency",
                    manifest.policy.residency_class.value,
                )
            )
        return Ok(None)

    if role is ProductRole.FASTLANE:
        if runner not in _GENIUS_RUNNERS:
            return Err(
                RoleFitError(
                    role, "wrong_runner", f"fastlane requires llamacpp|vllm, got {runner}"
                )
            )
        if Feature.CHAT not in feats:
            return Err(RoleFitError(role, "missing_feature", Feature.CHAT.value))
        if manifest.policy.residency_class is not ResidencyClass.AUXILIARY:
            return Err(
                RoleFitError(
                    role,
                    "wrong_residency",
                    manifest.policy.residency_class.value,
                )
            )
        return Ok(None)

    if is_sidecar_role(role):
        return Err(RoleFitError(role, "wrong_plane", "sidecar"))

    return Err(RoleFitError(role, "unknown_role", role.value))
