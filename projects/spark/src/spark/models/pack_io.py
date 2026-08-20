"""SKU pack export/import filesystem IO (no model family names)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

from spark.common.result import Err, Ok, Outcome, is_err
from spark.models.bindings import RoleBindings, bindings_to_yaml, parse_bindings
from spark.models.packs import PackError, PackPlan, load_pack, resolve_pack_plan
from spark.models.roles import ProductRole, is_sidecar_role


def export_pack(  # noqa: PLR0911,PLR0912,PLR0913 — one return per refusal, by design
    *,
    pack_path: Path,
    bindings_path: Path,
    packs_dir: Path,
    registry_root: Path,
    dest: Path,
    sidecar_root: Path | None = None,
    with_ocr: bool = False,
    with_asr: bool = False,
    with_hermes: bool = False,
    with_ingest: bool = False,
    with_search: bool = False,
    with_render: bool = False,
    with_compile: bool = False,
    with_all_sidecars: bool = False,
) -> Outcome[PackPlan, PackError]:
    if dest.exists() and any(dest.iterdir()):
        return Err(PackError("dest_not_empty", str(dest)))

    pack_outcome = load_pack(pack_path)
    if is_err(pack_outcome):
        return pack_outcome
    pack = pack_outcome.value

    bindings_outcome = parse_bindings(bindings_path.read_bytes())
    if is_err(bindings_outcome):
        return Err(PackError(bindings_outcome.error.code, bindings_outcome.error.detail))
    bindings = bindings_outcome.value

    related = None
    if pack.plugins_from is not None:
        related_path = packs_dir / f"{pack.plugins_from}.yaml"
        if not related_path.is_file():
            return Err(PackError("plugins_from_missing", pack.plugins_from))
        related_outcome = load_pack(related_path)
        if is_err(related_outcome):
            return related_outcome
        related = related_outcome.value

    plan_outcome = resolve_pack_plan(pack, bindings, related=related)
    if is_err(plan_outcome):
        return plan_outcome
    plan = plan_outcome.value

    for plugin in plan.plugins:
        source = registry_root / plugin
        if not source.is_dir():
            return Err(PackError("plugin_missing", plugin))

    sidecar_copies: list[tuple[str, Path]] = []
    dest_roles = dict(plan.roles)
    sidecar_flags: tuple[tuple[bool, ProductRole], ...] = (
        (with_ocr, ProductRole.OCR),
        (with_asr, ProductRole.ASR),
        (with_hermes, ProductRole.HERMES),
        (with_ingest, ProductRole.INGEST),
        (with_search, ProductRole.SEARCH),
        (with_render, ProductRole.RENDER),
        (with_compile, ProductRole.COMPILE),
    )
    to_copy: dict[ProductRole, str] = {}
    if with_all_sidecars:
        to_copy = {
            role: plugin for role, plugin in bindings.roles.items() if is_sidecar_role(role)
        }
    if any(enabled for enabled, _ in sidecar_flags) or with_all_sidecars:
        if sidecar_root is None:
            return Err(PackError("invalid_entry", "sidecar_root"))
        for enabled, role in sidecar_flags:
            if not enabled:
                continue
            plugin = bindings.roles.get(role)
            if plugin is None:
                return Err(PackError("missing_required_role", role.value))
            to_copy[role] = plugin
        for role, plugin in to_copy.items():
            source = sidecar_root / plugin
            if not source.is_dir():
                return Err(PackError("plugin_missing", plugin))
            sidecar_copies.append((plugin, source))
            dest_roles[role] = plugin

    dest.mkdir(parents=True, exist_ok=True)
    models_dir = dest / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    (dest / "pack.yaml").write_bytes(pack_path.read_bytes())
    dest_bindings = RoleBindings(sku=pack.sku, roles=dest_roles)
    (dest / "bindings.yaml").write_text(bindings_to_yaml(dest_bindings), encoding="utf-8")
    products = ",".join(pack.allowed_products)
    (dest / "overlay.env").write_text(f"SHINRAI_ALLOWED_PRODUCTS={products}\n", encoding="utf-8")

    for plugin in plan.plugins:
        shutil.copytree(registry_root / plugin, models_dir / plugin)

    if sidecar_copies:
        sidecars_dir = dest / "sidecars"
        sidecars_dir.mkdir(parents=True, exist_ok=True)
        for plugin, source in sidecar_copies:
            shutil.copytree(source, sidecars_dir / plugin)

    return Ok(plan)


def import_pack(  # noqa: PLR0911 — one return per refusal, by design
    *,
    archive: Path,
    registry_root: Path,
    bindings_path: Path,
) -> Outcome[PackPlan, PackError]:
    pack_path = archive / "pack.yaml"
    archive_bindings_path = archive / "bindings.yaml"
    if not pack_path.is_file():
        return Err(PackError("plugin_missing", "pack.yaml"))
    if not archive_bindings_path.is_file():
        return Err(PackError("plugin_missing", "bindings.yaml"))

    pack_outcome = load_pack(pack_path)
    if is_err(pack_outcome):
        return pack_outcome
    pack = pack_outcome.value

    bindings_outcome = parse_bindings(archive_bindings_path.read_bytes())
    if is_err(bindings_outcome):
        return Err(PackError(bindings_outcome.error.code, bindings_outcome.error.detail))
    bindings = bindings_outcome.value

    # Archive already filtered; ignore plugins_from so related corporate.yaml is not required.
    effective = replace(pack, plugins_from=None)
    plan_outcome = resolve_pack_plan(effective, bindings)
    if is_err(plan_outcome):
        return plan_outcome
    plan = plan_outcome.value

    models_dir = archive / "models"
    for plugin in plan.plugins:
        source = models_dir / plugin
        if not source.is_dir():
            return Err(PackError("plugin_missing", plugin))

    registry_root.mkdir(parents=True, exist_ok=True)
    for plugin in plan.plugins:
        dest_plugin = registry_root / plugin
        if dest_plugin.exists():
            return Err(PackError("dest_not_empty", plugin))
        shutil.copytree(models_dir / plugin, dest_plugin)

    bindings_path.parent.mkdir(parents=True, exist_ok=True)
    if bindings_path.exists():
        shutil.copy2(bindings_path, Path(str(bindings_path) + ".bak"))
    shutil.copy2(archive_bindings_path, bindings_path)

    return Ok(plan)
