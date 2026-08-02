"""Capability registry — load, validate, resolve (P4-M3)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from sil.capabilities.schema import parse_capability_record
from sil.dto.capability import Capability
from sil.dto.session import Product
from sil.errors import ConfigError, ValidationError

_DEFAULT_CATALOG = Path(__file__).resolve().parent / "catalog"


class CapabilityRegistry:
    """Validated in-memory capability catalog."""

    def __init__(
        self,
        capabilities: dict[str, Capability],
        *,
        registry_version: str,
        catalog_path: Path,
    ) -> None:
        self._capabilities = capabilities
        self.registry_version = registry_version
        self.catalog_path = catalog_path

    @classmethod
    def load(cls, path: Path | None = None) -> CapabilityRegistry:
        catalog_path = path or catalog_dir()
        if not catalog_path.is_dir():
            raise ConfigError(
                "sil.capability.catalog_missing",
                f"catalog directory not found: {catalog_path}",
            )
        caps: dict[str, Capability] = {}
        for file in sorted(catalog_path.glob("*.yaml")):
            raw = yaml.safe_load(file.read_text(encoding="utf-8"))
            if raw is None:
                raise ValidationError(
                    "sil.capability.empty_file",
                    f"empty capability file: {file.name}",
                )
            if not isinstance(raw, dict):
                raise ValidationError(
                    "sil.capability.invalid_record",
                    f"capability file must be a mapping: {file.name}",
                )
            cap = parse_capability_record(raw, source=file.name)
            if cap.capability_id in caps:
                raise ValidationError(
                    "sil.capability.duplicate_id",
                    f"duplicate capability_id {cap.capability_id!r}",
                    field="capability_id",
                )
            if file.stem != cap.capability_id:
                raise ValidationError(
                    "sil.capability.id_filename_mismatch",
                    f"{file.name} capability_id {cap.capability_id!r} must match filename stem",
                    field="capability_id",
                )
            caps[cap.capability_id] = cap

        if not caps:
            raise ValidationError(
                "sil.capability.catalog_empty",
                f"no capabilities loaded from {catalog_path}",
            )
        validate_degrade_graph(caps)
        _validate_requires(caps)
        return cls(caps, registry_version=registry_version(), catalog_path=catalog_path)

    def get(self, capability_id: str) -> Capability:
        try:
            return self._capabilities[capability_id]
        except KeyError as exc:
            raise ValidationError(
                "sil.capability.unknown_id",
                f"unknown capability id: {capability_id!r}",
                field="capability_id",
            ) from exc

    def resolve(
        self, ids: list[str] | tuple[str, ...] | set[str] | frozenset[str]
    ) -> list[Capability]:
        """Resolve capability ids fail-closed; unknown id raises."""
        out: list[Capability] = []
        seen: set[str] = set()
        for cap_id in ids:
            if cap_id in seen:
                continue
            seen.add(cap_id)
            out.append(self.get(cap_id))
        return out

    def product_allows(self, product: Product, capability_id: str) -> bool:
        cap = self.get(capability_id)
        return product in cap.products

    def all_ids(self) -> frozenset[str]:
        return frozenset(self._capabilities)


def catalog_dir() -> Path:
    raw = os.environ.get("SIL_CAPABILITY_CATALOG_PATH", "").strip()
    if raw:
        return Path(raw)
    return _DEFAULT_CATALOG


def registry_version() -> str:
    return os.environ.get("SIL_CAPABILITY_REGISTRY_VERSION", "v1").strip() or "v1"


def validate_degrade_graph(capabilities: dict[str, Capability]) -> None:
    """degrade_to targets must exist; graph must be acyclic."""
    for cap_id, cap in capabilities.items():
        for target in cap.degrade_to:
            if target not in capabilities:
                raise ValidationError(
                    "sil.capability.degrade_missing",
                    f"{cap_id} degrade_to unknown target {target!r}",
                    field="degrade_to",
                )
            if target == cap_id:
                raise ValidationError(
                    "sil.capability.degrade_cycle",
                    f"{cap_id} degrade_to self",
                    field="degrade_to",
                )

    # DFS cycle detection over degrade edges.
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visited:
            return
        if node in visiting:
            raise ValidationError(
                "sil.capability.degrade_cycle",
                f"cycle detected in degrade_to at {node!r}",
                field="degrade_to",
            )
        visiting.add(node)
        for nxt in capabilities[node].degrade_to:
            visit(nxt)
        visiting.remove(node)
        visited.add(node)

    for cap_id in capabilities:
        visit(cap_id)


def _validate_requires(capabilities: dict[str, Capability]) -> None:
    for cap_id, cap in capabilities.items():
        for req in cap.requires:
            if req not in capabilities:
                raise ValidationError(
                    "sil.capability.requires_missing",
                    f"{cap_id} requires unknown {req!r}",
                    field="requires",
                )
