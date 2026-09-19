"""Durable role → plugin pointer. Alias table is in-memory; this file is restart truth."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml
from yaml import YAMLError

from spark.common.result import Err, Ok, Outcome
from spark.models.manifest import ManifestParser
from spark.models.registry import compute_digest
from spark.models.roles import BOOT_ORDER, ProductRole, aliases_for, required_roles, role_fits

PARSER = ManifestParser()

API_VERSION: Final = "shinrai.bindings/v1"
KIND: Final = "RoleBindings"
MAX_BYTES: Final = 64 * 1024


def is_plugin_directory_name(name: str) -> bool:
    """Plugin ids are a single directory component (no traversal)."""
    return bool(name) and name not in {".", ".."} and "/" not in name and "\\" not in name


@dataclass(frozen=True, slots=True)
class BindingsError:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class RoleBindings:
    sku: str
    roles: dict[ProductRole, str]


@dataclass(frozen=True, slots=True)
class RolePlanStep:
    role: ProductRole
    plugin: str
    aliases: tuple[str, ...]
    digest: str
    manifest_path: str


@dataclass(frozen=True, slots=True)
class RolePlan:
    sku: str
    steps: tuple[RolePlanStep, ...]


def parse_bindings(  # noqa: PLR0911,PLR0912 — one return per schema refusal, by design
    raw: bytes,
) -> Outcome[RoleBindings, BindingsError]:
    if len(raw) > MAX_BYTES:
        return Err(BindingsError("too_large", f"{len(raw)} bytes"))
    try:
        document = yaml.safe_load(raw)
    except (YAMLError, UnicodeDecodeError):
        return Err(BindingsError("not_yaml", "safe_load failed"))
    if not isinstance(document, dict):
        return Err(BindingsError("not_a_mapping", type(document).__name__))
    if not {"apiVersion", "kind", "sku", "roles"}.intersection(document):
        return Err(BindingsError("not_a_mapping", "missing bindings schema"))
    allowed = {"apiVersion", "kind", "sku", "roles"}
    extra = set(document) - allowed
    if extra:
        return Err(BindingsError("unknown_field", ",".join(sorted(extra))))
    if document.get("apiVersion") != API_VERSION:
        return Err(BindingsError("unsupported_api_version", str(document.get("apiVersion"))))
    if document.get("kind") != KIND:
        return Err(BindingsError("unsupported_kind", str(document.get("kind"))))
    sku = document.get("sku")
    if not isinstance(sku, str):
        return Err(BindingsError("unknown_sku", repr(sku)))
    try:
        need = required_roles(sku)
    except ValueError:
        return Err(BindingsError("unknown_sku", sku))
    roles_raw = document.get("roles")
    if not isinstance(roles_raw, dict):
        return Err(BindingsError("roles_not_a_mapping", type(roles_raw).__name__))
    roles: dict[ProductRole, str] = {}
    for key, value in roles_raw.items():
        if not isinstance(key, str) or not isinstance(value, str) or not value:
            return Err(BindingsError("invalid_role_entry", f"{key!r}={value!r}"))
        if not is_plugin_directory_name(value):
            return Err(BindingsError("invalid_role_entry", f"{key!r}={value!r}"))
        try:
            role = ProductRole(key)
        except ValueError:
            return Err(BindingsError("unknown_role", key))
        roles[role] = value
    for role in need:
        if role not in roles:
            return Err(BindingsError("missing_required_role", role.value))
    return Ok(RoleBindings(sku=sku, roles=roles))


def build_role_plan(raw: bytes, registry_root: Path) -> Outcome[RolePlan, BindingsError]:
    parsed = parse_bindings(raw)
    if isinstance(parsed, Err):
        return parsed
    bindings = parsed.value
    steps: list[RolePlanStep] = []
    for role in BOOT_ORDER:
        plugin = bindings.roles.get(role)
        if plugin is None:
            continue
        directory = registry_root / plugin
        manifest_path = directory / "model.yaml"
        if not manifest_path.is_file():
            return Err(BindingsError("plugin_missing", str(manifest_path)))
        file_bytes = manifest_path.read_bytes()
        if b"[UNMEASURED]" in file_bytes:
            return Err(BindingsError("plugin_unmeasured", plugin))
        manifest_outcome = PARSER.parse(file_bytes)
        if isinstance(manifest_outcome, Err):
            return Err(BindingsError("manifest_invalid", manifest_outcome.error.code))
        manifest = manifest_outcome.value
        if manifest.metadata.name != plugin:
            return Err(
                BindingsError(
                    "name_mismatch",
                    f"{plugin} != {manifest.metadata.name}",
                )
            )
        fit = role_fits(role, manifest)
        if isinstance(fit, Err):
            return Err(BindingsError("role_unfit", f"{role.value}:{fit.error.code}"))
        steps.append(
            RolePlanStep(
                role=role,
                plugin=plugin,
                aliases=aliases_for(role),
                digest=str(compute_digest(file_bytes)),
                manifest_path=str(manifest_path),
            )
        )
    return Ok(RolePlan(sku=bindings.sku, steps=tuple(steps)))


def role_plan_to_json(plan: RolePlan) -> dict[str, Any]:
    return {
        "sku": plan.sku,
        "steps": [
            {
                "role": step.role.value,
                "plugin": step.plugin,
                "aliases": list(step.aliases),
                "digest": step.digest,
                "manifest_path": step.manifest_path,
            }
            for step in plan.steps
        ],
    }


def with_role(bindings: RoleBindings, role: ProductRole, plugin: str) -> RoleBindings:
    roles = dict(bindings.roles)
    roles[role] = plugin
    return RoleBindings(sku=bindings.sku, roles=roles)


def bindings_to_yaml(bindings: RoleBindings) -> str:
    roles = {role.value: plugin for role, plugin in bindings.roles.items()}
    document = {
        "apiVersion": API_VERSION,
        "kind": KIND,
        "sku": bindings.sku,
        "roles": roles,
    }
    dumped: str = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    return dumped
