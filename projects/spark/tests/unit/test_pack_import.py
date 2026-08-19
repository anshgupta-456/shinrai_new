from __future__ import annotations

import shutil
from pathlib import Path

from spark.common.result import is_err, unwrap
from spark.models.pack_io import export_pack, import_pack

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
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")
