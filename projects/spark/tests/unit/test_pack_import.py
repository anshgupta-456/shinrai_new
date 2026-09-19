from __future__ import annotations

import shutil
from pathlib import Path

from spark.common.result import is_err, unwrap
from spark.models.pack_io import OVERLAY_FILENAME, export_pack, import_pack, parse_overlay_env

CORP_BINDINGS = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""

CORP_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
exclude_plugins: [plugin-vision]
"""


def _make_registry(root: Path, names: tuple[str, ...]) -> None:
    for name in names:
        plugin_dir = root / name
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "model.yaml").write_text(f"n: {name}\n", encoding="utf-8")


def _export_corporate(tmp_path: Path) -> Path:
    registry = tmp_path / "registry"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(
        registry,
        ("plugin-genius", "plugin-embed", "plugin-rerank", "plugin-vision"),
    )
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(CORP_BINDINGS)
    archive = tmp_path / "archive"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=archive,
        )
    )
    return archive


def test_import_missing_rerank_dir_fails(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    shutil.rmtree(archive / "models" / "plugin-rerank")

    reg2 = tmp_path / "reg2"
    reg2.mkdir()
    outcome = import_pack(
        archive=archive,
        registry_root=reg2,
        bindings_path=reg2 / "bindings.yaml",
    )
    assert is_err(outcome)
    assert outcome.error.code == "plugin_missing"
    assert not any(reg2.iterdir())
    assert not (reg2 / "bindings.yaml").exists()


def test_import_round_trip_restores_three_plugins(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    reg2 = tmp_path / "reg2"
    reg2.mkdir()
    plan = unwrap(
        import_pack(
            archive=archive,
            registry_root=reg2,
            bindings_path=reg2 / "bindings.yaml",
        )
    )
    assert (reg2 / "plugin-embed" / "model.yaml").is_file()
    assert (reg2 / "plugin-genius" / "model.yaml").is_file()
    assert (reg2 / "plugin-rerank" / "model.yaml").is_file()
    assert (reg2 / "plugin-vision").exists() is False
    assert (reg2 / "bindings.yaml").is_file()
    assert (reg2 / OVERLAY_FILENAME).read_text(encoding="utf-8") == "SHINRAI_ALLOWED_PRODUCTS=corporate\n"
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")


def test_import_missing_overlay_fails_before_copy(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    (archive / OVERLAY_FILENAME).unlink()
    reg2 = tmp_path / "reg2"
    reg2.mkdir()
    outcome = import_pack(
        archive=archive,
        registry_root=reg2,
        bindings_path=reg2 / "bindings.yaml",
    )
    assert is_err(outcome)
    assert outcome.error.code == "overlay_missing"
    assert not any(reg2.iterdir())


def test_import_overlay_mismatch_fails_before_copy(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    (archive / OVERLAY_FILENAME).write_text("SHINRAI_ALLOWED_PRODUCTS=education\n", encoding="utf-8")
    reg2 = tmp_path / "reg2"
    reg2.mkdir()
    outcome = import_pack(
        archive=archive,
        registry_root=reg2,
        bindings_path=reg2 / "bindings.yaml",
    )
    assert is_err(outcome)
    assert outcome.error.code == "overlay_mismatch"
    assert not any(reg2.iterdir())


def test_import_overlay_refuses_extra_env_keys(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    (archive / OVERLAY_FILENAME).write_text(
        "SHINRAI_ALLOWED_PRODUCTS=corporate\nSHINRAI_MOAT_SECRET=nope\n",
        encoding="utf-8",
    )
    outcome = import_pack(
        archive=archive,
        registry_root=tmp_path / "reg2",
        bindings_path=tmp_path / "bindings.yaml",
    )
    assert is_err(outcome)
    assert outcome.error.code == "overlay_invalid"


def test_import_upserts_product_env_and_leaves_other_secrets(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    product_env = tmp_path / "product.env"
    product_env.write_text(
        "SUPABASE_JWT_SECRET=keep-me-32-chars-minimum-ok\nSHINRAI_ALLOWED_PRODUCTS=education\n",
        encoding="utf-8",
    )
    reg2 = tmp_path / "reg2"
    unwrap(
        import_pack(
            archive=archive,
            registry_root=reg2,
            bindings_path=reg2 / "bindings.yaml",
            product_env_path=product_env,
        )
    )
    text = product_env.read_text(encoding="utf-8")
    assert "SUPABASE_JWT_SECRET=keep-me-32-chars-minimum-ok" in text
    assert "SHINRAI_ALLOWED_PRODUCTS=corporate" in text
    assert "SHINRAI_ALLOWED_PRODUCTS=education" not in text


def test_overlay_only_pins_core_without_copying_weights(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    product_env = tmp_path / "product.env"
    product_env.write_text("RUNTIME_KEY_CORPORATE=secret-key\n", encoding="utf-8")
    reg2 = tmp_path / "reg2"
    reg2.mkdir()
    plan = unwrap(
        import_pack(
            archive=archive,
            registry_root=reg2,
            bindings_path=reg2 / "bindings.yaml",
            product_env_path=product_env,
            overlay_only=True,
        )
    )
    assert plan.allowed_products == ("corporate",)
    assert plan.plugins == ()
    assert not any(reg2.iterdir())
    assert "RUNTIME_KEY_CORPORATE=secret-key" in product_env.read_text(encoding="utf-8")
    assert "SHINRAI_ALLOWED_PRODUCTS=corporate" in product_env.read_text(encoding="utf-8")


def test_overlay_only_without_product_env_is_refused(tmp_path: Path) -> None:
    archive = _export_corporate(tmp_path)
    outcome = import_pack(
        archive=archive,
        registry_root=tmp_path / "reg2",
        bindings_path=tmp_path / "bindings.yaml",
        overlay_only=True,
    )
    assert is_err(outcome)
    assert outcome.error.code == "product_env_missing"


def test_parse_overlay_env_accepts_the_canonical_line() -> None:
    outcome = parse_overlay_env("SHINRAI_ALLOWED_PRODUCTS=corporate\n", ("corporate",))
    assert unwrap(outcome) == "SHINRAI_ALLOWED_PRODUCTS=corporate\n"


def test_import_restores_sidecar_plugins_into_sidecar_registry(tmp_path: Path) -> None:
    """Export --with-ocr must round-trip: bindings name the sidecar AND the plugin lands."""
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    ocr_dir = sidecars / "plugin-ocr"
    ocr_dir.mkdir(parents=True)
    (ocr_dir / "sidecar.yaml").write_text("n: plugin-ocr\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  ocr: plugin-ocr")
    )
    archive = tmp_path / "archive"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=archive,
            sidecar_root=sidecars,
            with_ocr=True,
        )
    )

    reg2 = tmp_path / "reg2"
    side2 = tmp_path / "side2"
    b2 = tmp_path / "imported-bindings.yaml"
    unwrap(
        import_pack(
            archive=archive,
            registry_root=reg2,
            bindings_path=b2,
            sidecar_root=side2,
        )
    )
    assert (side2 / "plugin-ocr" / "sidecar.yaml").is_file()
    assert "ocr: plugin-ocr" in b2.read_text(encoding="utf-8")
    assert not (reg2 / "plugin-ocr").exists()


def test_import_refuses_sidecar_bindings_without_sidecar_root(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    ocr_dir = sidecars / "plugin-ocr"
    ocr_dir.mkdir(parents=True)
    (ocr_dir / "sidecar.yaml").write_text("n: plugin-ocr\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  ocr: plugin-ocr")
    )
    archive = tmp_path / "archive"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=archive,
            sidecar_root=sidecars,
            with_ocr=True,
        )
    )
    outcome = import_pack(
        archive=archive,
        registry_root=tmp_path / "reg2",
        bindings_path=tmp_path / "bindings2.yaml",
    )
    assert is_err(outcome)
    assert outcome.error.code == "invalid_entry"
    assert outcome.error.detail == "sidecar_root"
