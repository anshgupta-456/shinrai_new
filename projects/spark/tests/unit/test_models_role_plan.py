from pathlib import Path

from spark.common.result import is_err, unwrap
from spark.models.bindings import build_role_plan
from spark.models.roles import ProductRole
from tests.fixtures import manifests

BINDINGS = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""


def _write_plugin(root: Path, name: str, raw: bytes) -> None:
    directory = root / name
    directory.mkdir()
    (directory / "model.yaml").write_bytes(raw)


def test_plan_orders_embed_rerank_then_genius(tmp_path: Path) -> None:
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    genius = genius.replace("name: shinrai-genius-26b", "name: plugin-genius")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    _write_plugin(tmp_path, "plugin-genius", genius.encode())
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    plan = unwrap(build_role_plan(BINDINGS, tmp_path))
    assert [s.role for s in plan.steps] == [
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
    ]
    assert plan.steps[2].aliases == ("genius", "shinrai-genius")
    assert plan.steps[0].digest.startswith("sha256:")


def test_optional_factory_vision_12b_follows_genius(tmp_path: Path) -> None:
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    genius = genius.replace("name: shinrai-genius-26b", "name: plugin-genius")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    vision12 = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    vision12 = vision12.replace("name: shinrai-genius-26b", "name: plugin-12b")
    vision12 = vision12.replace(
        "features: [chat, tools, json_mode, streaming]", "features: [chat]"
    )
    vision12 = vision12.replace("tier: pinned", "tier: warm\n  residency_class: auxiliary")
    vision12 = vision12.replace("idle_timeout_s: 0", "idle_timeout_s: 600")
    _write_plugin(tmp_path, "plugin-genius", genius.encode())
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    _write_plugin(tmp_path, "plugin-12b", vision12.encode())
    raw = BINDINGS.replace(
        b"rerank: plugin-rerank",
        b"rerank: plugin-rerank\n  factory-vision-12b: plugin-12b",
    )
    plan = unwrap(build_role_plan(raw, tmp_path))
    assert [s.role for s in plan.steps] == [
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
        ProductRole.FACTORY_VISION_12B,
    ]
    assert plan.steps[3].aliases == ("factory-vision-12b", "factory-vision")


def test_bound_ocr_does_not_enter_spark_plan(tmp_path: Path) -> None:
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    genius = genius.replace("name: shinrai-genius-26b", "name: plugin-genius")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    _write_plugin(tmp_path, "plugin-genius", genius.encode())
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    raw = BINDINGS.replace(
        b"rerank: plugin-rerank",
        b"rerank: plugin-rerank\n  ocr: plugin-ocr",
    )
    plan = unwrap(build_role_plan(raw, tmp_path))
    assert [s.role for s in plan.steps] == [
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
    ]


def test_missing_plugin_dir_fails(tmp_path: Path) -> None:
    outcome = build_role_plan(BINDINGS, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "plugin_missing"


def test_name_mismatch_fails(tmp_path: Path) -> None:
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    # metadata.name still shinrai-genius-26b
    _write_plugin(tmp_path, "plugin-genius", genius.encode())
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    outcome = build_role_plan(BINDINGS, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "name_mismatch"


def test_capability_mismatch_fails_before_digest_use(tmp_path: Path) -> None:
    # embed plugin placed in the genius slot
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-genius")
    embed2 = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    _write_plugin(tmp_path, "plugin-genius", embed.encode())
    _write_plugin(tmp_path, "plugin-embed", embed2.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    outcome = build_role_plan(BINDINGS, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "role_unfit"


def test_unmeasured_manifest_cannot_enter_the_role_plan(tmp_path: Path) -> None:
    """Admission prices loads from weight/KV fields — guessed numbers must not bind."""
    genius = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    genius = genius.replace("name: shinrai-genius-26b", "name: plugin-genius")
    embed = manifests.EMBEDDING_MANIFEST.replace("name: shinrai-embed", "name: plugin-embed")
    rerank = manifests.RERANK_MANIFEST.replace("name: shinrai-rerank", "name: plugin-rerank")
    # Start from a known-good vision plugin and flip MEASURED → UNMEASURED.
    shipped = (
        Path(__file__).resolve().parents[2] / "models" / "qwen35-9b-vision" / "model.yaml"
    ).read_text(encoding="utf-8")
    vision = shipped.replace("name: qwen35-9b-vision", "name: plugin-vision")
    vision = vision.replace("[MEASURED]", "[UNMEASURED]")
    vision = vision.replace("[SOLVED]", "[UNMEASURED]")
    _write_plugin(tmp_path, "plugin-genius", genius.encode())
    _write_plugin(tmp_path, "plugin-embed", embed.encode())
    _write_plugin(tmp_path, "plugin-rerank", rerank.encode())
    _write_plugin(tmp_path, "plugin-vision", vision.encode())
    raw = BINDINGS.replace(
        b"rerank: plugin-rerank",
        b"rerank: plugin-rerank\n  vision: plugin-vision",
    )
    outcome = build_role_plan(raw, tmp_path)
    assert is_err(outcome)
    assert outcome.error.code == "plugin_unmeasured"
