"""SKU pack export/import filesystem IO (no model family names)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

from spark.common.result import Err, Ok, Outcome, is_err
from spark.models.bindings import RoleBindings, bindings_to_yaml, parse_bindings
from spark.models.packs import PackError, PackPlan, load_pack, resolve_pack_plan
from spark.models.roles import ProductRole, is_sidecar_role

OVERLAY_FILENAME = "overlay.env"
OVERLAY_KEY = "SHINRAI_ALLOWED_PRODUCTS"


def overlay_line(products: tuple[str, ...]) -> str:
    return f"{OVERLAY_KEY}={','.join(products)}\n"


def parse_overlay_env(raw: str, expected: tuple[str, ...]) -> Outcome[str, PackError]:
    """Exactly one assignment, matching the pack's allowed_products. Extra keys refuse."""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(lines) != 1:
        return Err(PackError("overlay_invalid", "expected exactly one assignment"))
    key, sep, value = lines[0].partition("=")
    if sep == "" or key.strip() != OVERLAY_KEY:
        return Err(PackError("overlay_invalid", lines[0]))
    tokens = tuple(part.strip() for part in value.split(",") if part.strip())
    if tokens != expected:
        return Err(PackError("overlay_mismatch", value.strip()))
    return Ok(overlay_line(expected))


def _read_archive_overlay(archive: Path, expected: tuple[str, ...]) -> Outcome[str, PackError]:
    path = archive / OVERLAY_FILENAME
    if not path.is_file():
        return Err(PackError("overlay_missing", OVERLAY_FILENAME))
    return parse_overlay_env(path.read_text(encoding="utf-8"), expected)


def upsert_allowed_products(path: Path, line: str) -> Outcome[None, PackError]:
    """Replace or append SHINRAI_ALLOWED_PRODUCTS. Never create the file. Never touch other keys."""
    if path.is_symlink() or not path.is_file():
        return Err(PackError("product_env_missing", str(path)))
    existing = path.read_text(encoding="utf-8")
    assignment = line if line.endswith("\n") else f"{line}\n"
    prefix = f"{OVERLAY_KEY}="
    out: list[str] = []
    replaced = False
    for raw_line in existing.splitlines(keepends=True):
        stripped = raw_line.lstrip()
        if stripped.startswith(prefix):
            out.append(assignment)
            replaced = True
        else:
            out.append(raw_line)
    if not replaced:
        if existing and not existing.endswith("\n"):
            out.append("\n")
        out.append(assignment)
    path.write_text("".join(out), encoding="utf-8")
    return Ok(None)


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
    for name in pack.sidecars:
        try:
            role = ProductRole(name)
        except ValueError:
            return Err(PackError("unknown_role", name))
        if not is_sidecar_role(role):
            return Err(PackError("invalid_entry", name))
        plugin = bindings.roles.get(role)
        if plugin is None:
            return Err(PackError("missing_required_role", role.value))
        to_copy[role] = plugin
    if any(enabled for enabled, _ in sidecar_flags) or with_all_sidecars or pack.sidecars:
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
    (dest / OVERLAY_FILENAME).write_text(overlay_line(pack.allowed_products), encoding="utf-8")

    for plugin in plan.plugins:
        shutil.copytree(registry_root / plugin, models_dir / plugin)

    if sidecar_copies:
        sidecars_dir = dest / "sidecars"
        sidecars_dir.mkdir(parents=True, exist_ok=True)
        for plugin, source in sidecar_copies:
            shutil.copytree(source, sidecars_dir / plugin)

    return Ok(plan)


def import_pack(  # noqa: PLR0911,PLR0912 — one return per refusal, by design
    *,
    archive: Path,
    registry_root: Path,
    bindings_path: Path,
    product_env_path: Path | None = None,
    overlay_only: bool = False,
    sidecar_root: Path | None = None,
) -> Outcome[PackPlan, PackError]:
    pack_path = archive / "pack.yaml"
    archive_bindings_path = archive / "bindings.yaml"
    if not pack_path.is_file():
        return Err(PackError("plugin_missing", "pack.yaml"))
    if not overlay_only and not archive_bindings_path.is_file():
        return Err(PackError("plugin_missing", "bindings.yaml"))

    pack_outcome = load_pack(pack_path)
    if is_err(pack_outcome):
        return pack_outcome
    pack = pack_outcome.value

    overlay_outcome = _read_archive_overlay(archive, pack.allowed_products)
    if is_err(overlay_outcome):
        return overlay_outcome
    overlay = overlay_outcome.value

    if overlay_only:
        if product_env_path is None:
            return Err(PackError("product_env_missing", "overlay_only"))
        upsert = upsert_allowed_products(product_env_path, overlay)
        if is_err(upsert):
            return upsert
        return Ok(
            PackPlan(
                sku=pack.sku,
                allowed_products=pack.allowed_products,
                plugins=(),
                roles={},
            )
        )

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

    sidecar_plugins = tuple(
        plugin for role, plugin in bindings.roles.items() if is_sidecar_role(role)
    )
    # Dedupe while preserving order (same plugin may fill one role only today).
    seen_sidecars: set[str] = set()
    sidecar_plugins_unique: list[str] = []
    for plugin in sidecar_plugins:
        if plugin in seen_sidecars:
            continue
        seen_sidecars.add(plugin)
        sidecar_plugins_unique.append(plugin)

    archive_sidecars = archive / "sidecars"
    if sidecar_plugins_unique:
        if sidecar_root is None:
            return Err(PackError("invalid_entry", "sidecar_root"))
        if not archive_sidecars.is_dir():
            return Err(PackError("plugin_missing", "sidecars"))
        for plugin in sidecar_plugins_unique:
            source = archive_sidecars / plugin
            if not source.is_dir():
                return Err(PackError("plugin_missing", plugin))

    if product_env_path is not None and (
        product_env_path.is_symlink() or not product_env_path.is_file()
    ):
        return Err(PackError("product_env_missing", str(product_env_path)))

    registry_root.mkdir(parents=True, exist_ok=True)
    for plugin in plan.plugins:
        dest_plugin = registry_root / plugin
        if dest_plugin.exists():
            return Err(PackError("dest_not_empty", plugin))
        shutil.copytree(models_dir / plugin, dest_plugin)

    if sidecar_plugins_unique:
        assert sidecar_root is not None  # guarded above
        sidecar_root.mkdir(parents=True, exist_ok=True)
        for plugin in sidecar_plugins_unique:
            dest_plugin = sidecar_root / plugin
            if dest_plugin.exists():
                return Err(PackError("dest_not_empty", plugin))
            shutil.copytree(archive_sidecars / plugin, dest_plugin)

    bindings_path.parent.mkdir(parents=True, exist_ok=True)
    if bindings_path.exists():
        shutil.copy2(bindings_path, Path(str(bindings_path) + ".bak"))
    shutil.copy2(archive_bindings_path, bindings_path)
    (bindings_path.parent / OVERLAY_FILENAME).write_text(overlay, encoding="utf-8")

    if product_env_path is not None:
        upsert = upsert_allowed_products(product_env_path, overlay)
        if is_err(upsert):
            return upsert

    return Ok(plan)
