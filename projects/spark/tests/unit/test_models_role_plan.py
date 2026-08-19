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
