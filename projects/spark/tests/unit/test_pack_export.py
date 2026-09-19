from __future__ import annotations

from pathlib import Path

from spark.common.result import is_err, unwrap
from spark.models.pack_io import export_pack
from spark.models.packs import parse_pack

REPO = Path(__file__).resolve().parents[4]

CORP_BINDINGS = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""

FACTORY_BINDINGS = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: factory
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
  vision: plugin-vision
"""

CORP_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
exclude_plugins: [plugin-vision]
"""

EDU_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
"""

FACTORY_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: factory
allowed_products: [factory]
roles: [genius, embed, rerank, vision]
sidecars: []
exclude_plugins: []
"""


def _make_registry(root: Path, names: tuple[str, ...]) -> None:
    for name in names:
        plugin_dir = root / name
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "model.yaml").write_text(f"n: {name}\n", encoding="utf-8")


def test_corporate_export_copies_three_plugins_excludes_vision(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(
        registry,
        ("plugin-genius", "plugin-embed", "plugin-rerank", "plugin-vision", "extra-vision"),
    )
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(CORP_BINDINGS)
    dest = tmp_path / "out"

    plan = unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
        )
    )
    models = dest / "models"
    assert sorted(p.name for p in models.iterdir()) == [
        "plugin-embed",
        "plugin-genius",
        "plugin-rerank",
    ]
    assert not (models / "plugin-vision").exists()
    assert not (models / "extra-vision").exists()
    assert (dest / "pack.yaml").read_bytes() == CORP_PACK
    overlay = dest / "overlay.env"
    assert overlay.read_text(encoding="utf-8") == "SHINRAI_ALLOWED_PRODUCTS=corporate\n"
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")


def test_education_export_rewrites_bindings_sku(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank", "plugin-vision"))
    (packs_dir / "corporate.yaml").write_bytes(CORP_PACK)
    pack_path = packs_dir / "education.yaml"
    pack_path.write_bytes(EDU_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(CORP_BINDINGS)
    dest = tmp_path / "out"

    plan = unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
        )
    )
    assert plan.sku == "education"
    assert sorted(p.name for p in (dest / "models").iterdir()) == [
        "plugin-embed",
        "plugin-genius",
        "plugin-rerank",
    ]
    bindings_text = (dest / "bindings.yaml").read_text(encoding="utf-8")
    assert "sku: education" in bindings_text
    assert "plugin-vision" not in bindings_text
    assert (dest / "overlay.env").read_text(encoding="utf-8") == "SHINRAI_ALLOWED_PRODUCTS=education\n"


def test_factory_export_includes_vision(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank", "plugin-vision"))
    pack_path = packs_dir / "factory.yaml"
    pack_path.write_bytes(FACTORY_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(FACTORY_BINDINGS)
    dest = tmp_path / "out"

    plan = unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
        )
    )
    assert sorted(p.name for p in (dest / "models").iterdir()) == [
        "plugin-embed",
        "plugin-genius",
        "plugin-rerank",
        "plugin-vision",
    ]
    assert "plugin-vision" in plan.plugins


def test_shipped_corporate_pack_parses() -> None:
    path = REPO / "deploy" / "model-plane" / "packs" / "corporate.yaml"
    pack = unwrap(parse_pack(path.read_bytes()))
    assert pack.sku == "corporate"
    assert "qwen35-9b-vision" in pack.exclude_plugins
    assert "gemma-4-12b-it" in pack.exclude_plugins


def test_with_ocr_copies_bound_sidecar_plugin(tmp_path: Path) -> None:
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
    dest = tmp_path / "out"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
            sidecar_root=sidecars,
            with_ocr=True,
        )
    )
    assert (dest / "sidecars" / "plugin-ocr" / "sidecar.yaml").is_file()
    assert not (dest / "models" / "plugin-ocr").exists()


def test_with_ocr_without_binding_is_refused(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(CORP_BINDINGS)
    dest = tmp_path / "out"
    outcome = export_pack(
        pack_path=pack_path,
        bindings_path=bindings_path,
        packs_dir=packs_dir,
        registry_root=registry,
        dest=dest,
        sidecar_root=tmp_path / "sidecars",
        with_ocr=True,
    )
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_with_hermes_copies_bound_sidecar_plugin(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    hermes_dir = sidecars / "plugin-hermes"
    hermes_dir.mkdir(parents=True)
    (hermes_dir / "sidecar.yaml").write_text("n: plugin-hermes\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(
            b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  hermes: plugin-hermes"
        )
    )
    dest = tmp_path / "out"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
            sidecar_root=sidecars,
            with_hermes=True,
        )
    )
    assert (dest / "sidecars" / "plugin-hermes" / "sidecar.yaml").is_file()
    assert not (dest / "models" / "plugin-hermes").exists()


def test_with_ingest_copies_bound_sidecar_plugin(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    ingest_dir = sidecars / "plugin-ingest"
    ingest_dir.mkdir(parents=True)
    (ingest_dir / "sidecar.yaml").write_text("n: plugin-ingest\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(
            b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  ingest: plugin-ingest"
        )
    )
    dest = tmp_path / "out"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
            sidecar_root=sidecars,
            with_ingest=True,
        )
    )
    assert (dest / "sidecars" / "plugin-ingest" / "sidecar.yaml").is_file()
    assert not (dest / "models" / "plugin-ingest").exists()


def test_with_search_copies_bound_sidecar_plugin(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    search_dir = sidecars / "plugin-search"
    search_dir.mkdir(parents=True)
    (search_dir / "sidecar.yaml").write_text("n: plugin-search\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(
            b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  search: plugin-search"
        )
    )
    dest = tmp_path / "out"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
            sidecar_root=sidecars,
            with_search=True,
        )
    )
    assert (dest / "sidecars" / "plugin-search" / "sidecar.yaml").is_file()
    assert not (dest / "models" / "plugin-search").exists()


def test_pack_sidecars_field_copies_bound_sidecar_without_cli_flag(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    ocr_dir = sidecars / "plugin-ocr"
    ocr_dir.mkdir(parents=True)
    (ocr_dir / "sidecar.yaml").write_text("n: plugin-ocr\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(
        CORP_PACK.replace(b"exclude_plugins: [plugin-vision]", b"sidecars: [ocr]\nexclude_plugins: [plugin-vision]")
    )
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  ocr: plugin-ocr")
    )
    dest = tmp_path / "out"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
            sidecar_root=sidecars,
        )
    )
    assert (dest / "sidecars" / "plugin-ocr" / "sidecar.yaml").is_file()


def test_with_all_sidecars_copies_bound_sidecar_plugins(tmp_path: Path) -> None:
    registry = tmp_path / "registry"
    sidecars = tmp_path / "sidecars"
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()
    _make_registry(registry, ("plugin-genius", "plugin-embed", "plugin-rerank"))
    for name in ("plugin-ocr", "plugin-search", "plugin-hermes-edu"):
        plugin_dir = sidecars / name
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "sidecar.yaml").write_text(f"n: {name}\n", encoding="utf-8")
    pack_path = packs_dir / "corporate.yaml"
    pack_path.write_bytes(CORP_PACK)
    bindings_path = tmp_path / "bindings.yaml"
    bindings_path.write_bytes(
        CORP_BINDINGS.replace(
            b"rerank: plugin-rerank",
            b"rerank: plugin-rerank\n"
            b"  ocr: plugin-ocr\n"
            b"  search: plugin-search\n"
            b"  hermes-education: plugin-hermes-edu",
        )
    )
    dest = tmp_path / "out"
    unwrap(
        export_pack(
            pack_path=pack_path,
            bindings_path=bindings_path,
            packs_dir=packs_dir,
            registry_root=registry,
            dest=dest,
            sidecar_root=sidecars,
            with_all_sidecars=True,
        )
    )
    assert (dest / "sidecars" / "plugin-ocr" / "sidecar.yaml").is_file()
    assert (dest / "sidecars" / "plugin-search" / "sidecar.yaml").is_file()
    assert (dest / "sidecars" / "plugin-hermes-edu" / "sidecar.yaml").is_file()
