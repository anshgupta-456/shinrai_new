"""SKU pack parse — role filter for export/import."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

import yaml
from yaml import YAMLError

from spark.common.result import Err, Ok, Outcome
from spark.models.bindings import RoleBindings, is_plugin_directory_name
from spark.models.roles import ProductRole, required_roles

API_VERSION: Final = "shinrai.pack/v1"
KIND: Final = "SkuPack"
MAX_BYTES: Final = 64 * 1024

_ALLOWED_PRODUCTS: Final[frozenset[str]] = frozenset({"corporate", "education", "factory"})
_ALLOWED_KEYS: Final[frozenset[str]] = frozenset(
    {
        "apiVersion",
        "kind",
        "sku",
        "allowed_products",
        "roles",
        "sidecars",
        "exclude_plugins",
        "plugins_from",
    }
)


@dataclass(frozen=True, slots=True)
class PackError:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class SkuPack:
    sku: str
    allowed_products: tuple[str, ...]
    roles: tuple[ProductRole, ...]
    exclude_plugins: tuple[str, ...]
    plugins_from: str | None
    sidecars: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PackPlan:
    sku: str
    allowed_products: tuple[str, ...]
    plugins: tuple[str, ...]
    roles: dict[ProductRole, str]


def load_pack(path: Path) -> Outcome[SkuPack, PackError]:
    return parse_pack(path.read_bytes())


def resolve_pack_plan(  # noqa: PLR0911 — one return per refusal, by design
    pack: SkuPack,
    bindings: RoleBindings,
    *,
    related: SkuPack | None = None,
) -> Outcome[PackPlan, PackError]:
    if pack.plugins_from is not None:
        if related is None:
            return Err(PackError("plugins_from_missing", pack.plugins_from))
        if related.sku != pack.plugins_from:
            return Err(PackError("plugins_from_mismatch", related.sku))
    role_list = related.roles if related is not None else pack.roles
    exclude = set(pack.exclude_plugins)
    if related is not None:
        exclude.update(related.exclude_plugins)
    roles_map: dict[ProductRole, str] = {}
    plugins: list[str] = []
    seen: set[str] = set()
    for role in role_list:
        plugin = bindings.roles.get(role)
        if plugin is None:
            return Err(PackError("missing_required_role", role.value))
        if not is_plugin_directory_name(plugin):
            return Err(PackError("invalid_entry", plugin))
        if plugin in exclude:
            return Err(PackError("excluded_plugin", plugin))
        roles_map[role] = plugin
        if plugin not in seen:
            plugins.append(plugin)
            seen.add(plugin)
    for role in required_roles(pack.sku):
        if role not in roles_map:
            return Err(PackError("missing_required_role", role.value))
    return Ok(
        PackPlan(
            sku=pack.sku,
            allowed_products=pack.allowed_products,
            plugins=tuple(plugins),
            roles=roles_map,
        )
    )


def _parse_string_list(
    value: object,
    *,
    field: str,
    require_non_empty_entries: bool,
) -> Outcome[tuple[str, ...], PackError]:
    if not isinstance(value, list):
        return Err(PackError("invalid_entry", field))
    items: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or (require_non_empty_entries and not entry):
            return Err(PackError("invalid_entry", repr(entry)))
        if field == "exclude_plugins" and not is_plugin_directory_name(entry):
            return Err(PackError("invalid_entry", repr(entry)))
        items.append(entry)
    return Ok(tuple(items))


def parse_pack(  # noqa: PLR0911,PLR0912 — one return per schema refusal, by design
    raw: bytes,
) -> Outcome[SkuPack, PackError]:
    if len(raw) > MAX_BYTES:
        return Err(PackError("too_large", f"{len(raw)} bytes"))
    try:
        document = yaml.safe_load(raw)
    except (YAMLError, UnicodeDecodeError):
        return Err(PackError("not_yaml", "safe_load failed"))
    if not isinstance(document, dict):
        return Err(PackError("not_a_mapping", type(document).__name__))
    if not {"apiVersion", "kind", "sku", "roles"}.intersection(document):
        return Err(PackError("not_a_mapping", "missing pack schema"))
    extra = set(document) - _ALLOWED_KEYS
    if extra:
        return Err(PackError("unknown_field", ",".join(sorted(extra))))
    if document.get("apiVersion") != API_VERSION:
        return Err(PackError("unsupported_api_version", str(document.get("apiVersion"))))
    if document.get("kind") != KIND:
        return Err(PackError("unsupported_kind", str(document.get("kind"))))
    sku = document.get("sku")
    if not isinstance(sku, str):
        return Err(PackError("unknown_sku", repr(sku)))
    try:
        need = required_roles(sku)
    except ValueError:
        return Err(PackError("unknown_sku", sku))
    allowed_outcome = _parse_string_list(
        document.get("allowed_products"),
        field="allowed_products",
        require_non_empty_entries=True,
    )
    if isinstance(allowed_outcome, Err):
        return allowed_outcome
    allowed_products = allowed_outcome.value
    if not allowed_products:
        return Err(PackError("invalid_entry", "allowed_products"))
    for product in allowed_products:
        if product not in _ALLOWED_PRODUCTS:
            return Err(PackError("invalid_entry", product))
    roles_raw = document.get("roles")
    if not isinstance(roles_raw, list) or not roles_raw:
        return Err(PackError("invalid_entry", "roles"))
    roles: list[ProductRole] = []
    for entry in roles_raw:
        if not isinstance(entry, str):
            return Err(PackError("invalid_entry", repr(entry)))
        try:
            roles.append(ProductRole(entry))
        except ValueError:
            return Err(PackError("unknown_role", entry))
    roles_tuple = tuple(roles)
    for role in need:
        if role not in roles_tuple:
            return Err(PackError("missing_required_role", role.value))
    exclude_outcome = _parse_string_list(
        document.get("exclude_plugins", []),
        field="exclude_plugins",
        require_non_empty_entries=True,
    )
    if isinstance(exclude_outcome, Err):
        return exclude_outcome
    sidecars_outcome = _parse_string_list(
        document.get("sidecars", []),
        field="sidecars",
        require_non_empty_entries=False,
    )
    if isinstance(sidecars_outcome, Err):
        return sidecars_outcome
    plugins_from_raw = document.get("plugins_from")
    plugins_from: str | None = None
    if plugins_from_raw is not None:
        if not isinstance(plugins_from_raw, str) or not plugins_from_raw:
            return Err(PackError("invalid_entry", repr(plugins_from_raw)))
        try:
            required_roles(plugins_from_raw)
        except ValueError:
            return Err(PackError("invalid_entry", plugins_from_raw))
        if plugins_from_raw == sku:
            return Err(PackError("invalid_entry", "plugins_from equals sku"))
        plugins_from = plugins_from_raw
    return Ok(
        SkuPack(
            sku=sku,
            allowed_products=allowed_products,
            roles=roles_tuple,
            exclude_plugins=exclude_outcome.value,
            plugins_from=plugins_from,
            sidecars=sidecars_outcome.value,
        )
    )
