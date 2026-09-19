"""Sidecar plugins: product HTTP services that stay off the Spark engine.

A sidecar plugin is a drop-in folder with ``sidecar.yaml``. It never occupies a Spark
alias and never counts against ``max_llm_residents``. Swap is still bind-by-role.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

import yaml
from yaml import YAMLError

from spark.common.result import Err, Ok, Outcome
from spark.models.bindings import is_plugin_directory_name
from spark.models.roles import ProductRole, RoleFitError, is_sidecar_role

API_VERSION: Final = "shinrai.sidecar/v1"
KIND: Final = "SidecarPlugin"
MAX_BYTES: Final = 64 * 1024
PLANE: Final = "sidecar"

_ALLOWED_TOP: Final = frozenset(
    {"apiVersion", "kind", "metadata", "runtime", "capabilities", "privacy"}
)
_ALLOWED_META: Final = frozenset({"name", "version", "license", "producer"})
_ALLOWED_RUNTIME: Final = frozenset({"plane", "endpoint", "default_url", "env"})
_ALLOWED_CAPS: Final = frozenset({"modalities", "features", "languages"})
_ALLOWED_PRIVACY: Final = frozenset({"stateless"})


@dataclass(frozen=True, slots=True)
class SidecarError:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class SidecarMetadata:
    name: str
    version: str
    license: str
    producer: str


@dataclass(frozen=True, slots=True)
class SidecarRuntime:
    plane: str
    endpoint: str
    default_url: str
    env: str


@dataclass(frozen=True, slots=True)
class SidecarCapabilities:
    modalities: tuple[str, ...]
    features: tuple[str, ...]
    languages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SidecarManifest:
    metadata: SidecarMetadata
    runtime: SidecarRuntime
    capabilities: SidecarCapabilities


def _unknown_fields(
    document: dict[str, Any], allowed: frozenset[str]
) -> Outcome[None, SidecarError]:
    extra = set(document) - allowed
    if extra:
        return Err(SidecarError("unknown_field", ",".join(sorted(extra))))
    return Ok(None)


def _require_str(document: dict[str, Any], key: str) -> Outcome[str, SidecarError]:
    value = document.get(key)
    if not isinstance(value, str) or not value.strip():
        return Err(SidecarError("invalid_entry", key))
    return Ok(value.strip())


def _require_str_list(document: dict[str, Any], key: str) -> Outcome[tuple[str, ...], SidecarError]:
    value = document.get(key)
    if not isinstance(value, list) or not value:
        return Err(SidecarError("invalid_entry", key))
    items: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or not entry:
            return Err(SidecarError("invalid_entry", key))
        items.append(entry)
    return Ok(tuple(items))


def _loopback_url(url: str) -> bool:
    return url.startswith(("http://127.0.0.1:", "http://localhost:"))


def parse_sidecar(  # noqa: PLR0911,PLR0912,PLR0915 — one return per schema refusal, by design
    raw: bytes,
) -> Outcome[SidecarManifest, SidecarError]:
    if len(raw) > MAX_BYTES:
        return Err(SidecarError("too_large", f"{len(raw)} bytes"))
    try:
        document = yaml.safe_load(raw)
    except (YAMLError, UnicodeDecodeError):
        return Err(SidecarError("not_yaml", "safe_load failed"))
    if not isinstance(document, dict):
        return Err(SidecarError("not_a_mapping", type(document).__name__))
    extra = _unknown_fields(document, _ALLOWED_TOP)
    if isinstance(extra, Err):
        return extra
    if document.get("apiVersion") != API_VERSION:
        return Err(SidecarError("unsupported_api_version", str(document.get("apiVersion"))))
    if document.get("kind") != KIND:
        return Err(SidecarError("unsupported_kind", str(document.get("kind"))))

    metadata_raw = document.get("metadata")
    if not isinstance(metadata_raw, dict):
        return Err(SidecarError("missing_field", "metadata"))
    meta_extra = _unknown_fields(metadata_raw, _ALLOWED_META)
    if isinstance(meta_extra, Err):
        return meta_extra
    name = _require_str(metadata_raw, "name")
    version = _require_str(metadata_raw, "version")
    license_ = _require_str(metadata_raw, "license")
    producer = _require_str(metadata_raw, "producer")
    if isinstance(name, Err):
        return name
    if isinstance(version, Err):
        return version
    if isinstance(license_, Err):
        return license_
    if isinstance(producer, Err):
        return producer
    if not is_plugin_directory_name(name.value):
        return Err(SidecarError("invalid_entry", "name"))

    runtime_raw = document.get("runtime")
    if not isinstance(runtime_raw, dict):
        return Err(SidecarError("missing_field", "runtime"))
    run_extra = _unknown_fields(runtime_raw, _ALLOWED_RUNTIME)
    if isinstance(run_extra, Err):
        return run_extra
    plane = _require_str(runtime_raw, "plane")
    endpoint = _require_str(runtime_raw, "endpoint")
    default_url = _require_str(runtime_raw, "default_url")
    env = _require_str(runtime_raw, "env")
    if isinstance(plane, Err):
        return plane
    if isinstance(endpoint, Err):
        return endpoint
    if isinstance(default_url, Err):
        return default_url
    if isinstance(env, Err):
        return env
    if plane.value != PLANE:
        return Err(SidecarError("wrong_plane", plane.value))
    if not endpoint.value.startswith("/"):
        return Err(SidecarError("invalid_entry", "endpoint"))
    if not _loopback_url(default_url.value):
        return Err(SidecarError("invalid_entry", "default_url"))
    if not env.value.replace("_", "").isalnum() or env.value != env.value.upper():
        return Err(SidecarError("invalid_entry", "env"))

    caps_raw = document.get("capabilities")
    if not isinstance(caps_raw, dict):
        return Err(SidecarError("missing_field", "capabilities"))
    caps_extra = _unknown_fields(caps_raw, _ALLOWED_CAPS)
    if isinstance(caps_extra, Err):
        return caps_extra
    modalities = _require_str_list(caps_raw, "modalities")
    features = _require_str_list(caps_raw, "features")
    languages = _require_str_list(caps_raw, "languages")
    if isinstance(modalities, Err):
        return modalities
    if isinstance(features, Err):
        return features
    if isinstance(languages, Err):
        return languages

    privacy_raw = document.get("privacy")
    if not isinstance(privacy_raw, dict):
        return Err(SidecarError("missing_field", "privacy"))
    priv_extra = _unknown_fields(privacy_raw, _ALLOWED_PRIVACY)
    if isinstance(priv_extra, Err):
        return priv_extra
    if privacy_raw.get("stateless") is not True:
        return Err(SidecarError("stateful_model", "stateless must be true"))

    return Ok(
        SidecarManifest(
            metadata=SidecarMetadata(
                name=name.value,
                version=version.value,
                license=license_.value,
                producer=producer.value,
            ),
            runtime=SidecarRuntime(
                plane=plane.value,
                endpoint=endpoint.value,
                default_url=default_url.value,
                env=env.value,
            ),
            capabilities=SidecarCapabilities(
                modalities=modalities.value,
                features=features.value,
                languages=languages.value,
            ),
        )
    )


SIDECAR_NEED: Final[dict[ProductRole, tuple[str, str, str]]] = {
    ProductRole.OCR: ("/v1/parse", "parse", "vision"),
    ProductRole.ASR: ("/transcribe", "transcribe", "audio"),
    ProductRole.HERMES: ("/v1/runs", "runs", "text"),
    ProductRole.HERMES_EDUCATION: ("/v1/runs", "runs", "text"),
    ProductRole.HERMES_FACTORY: ("/v1/runs", "runs", "text"),
    ProductRole.INGEST: ("/ingest", "ingest", "vision"),
    ProductRole.SEARCH: ("/search", "search", "text"),
    ProductRole.RENDER: ("/render", "render", "text"),
    ProductRole.COMPILE: ("/compile", "compile", "text"),
}


def sidecar_fits(  # noqa: PLR0911 — one return per refusal reason, by design
    role: ProductRole, manifest: SidecarManifest
) -> Outcome[None, RoleFitError]:
    if not is_sidecar_role(role):
        return Err(RoleFitError(role, "wrong_plane", "sidecar"))
    langs = frozenset(manifest.capabilities.languages)
    feats = frozenset(manifest.capabilities.features)
    mods = frozenset(manifest.capabilities.modalities)
    for lang in ("ja", "en"):
        if lang not in langs:
            return Err(RoleFitError(role, "missing_language", lang))
    need = SIDECAR_NEED.get(role)
    if need is None:
        return Err(RoleFitError(role, "unknown_role", role.value))
    endpoint, feature, modality = need
    if manifest.runtime.endpoint != endpoint:
        return Err(RoleFitError(role, "wrong_endpoint", manifest.runtime.endpoint))
    if feature not in feats:
        return Err(RoleFitError(role, "missing_feature", feature))
    if modality not in mods:
        return Err(RoleFitError(role, "missing_modality", modality))
    return Ok(None)
