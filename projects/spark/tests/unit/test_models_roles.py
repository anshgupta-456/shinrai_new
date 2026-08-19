from spark.common.result import is_err, is_ok, unwrap
from spark.models.manifest import ManifestParser
from spark.models.roles import ProductRole, aliases_for, required_roles, role_fits
from tests.fixtures import manifests

PARSER = ManifestParser()


def _genius_bytes() -> bytes:
    return manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp").encode()


def test_genius_publishes_both_product_aliases() -> None:
    assert aliases_for(ProductRole.GENIUS) == ("genius", "shinrai-genius")
    assert aliases_for(ProductRole.EMBED) == ("embed",)
    assert aliases_for(ProductRole.RERANK) == ("rerank",)
    assert aliases_for(ProductRole.VISION) == ("factory-vlm",)
    assert aliases_for(ProductRole.FASTLANE) == ("shinrai-fast",)


def test_corporate_required_roles_are_embed_rerank_genius() -> None:
    assert required_roles("corporate") == (
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
    )
    assert required_roles("education") == required_roles("corporate")
    assert ProductRole.VISION in required_roles("factory")


def test_llamacpp_chat_tools_ja_en_fits_genius() -> None:
    manifest = unwrap(PARSER.parse(_genius_bytes()))
    assert is_ok(role_fits(ProductRole.GENIUS, manifest))


def test_genius_without_tools_is_refused() -> None:
    raw = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    raw = raw.replace("features: [chat, tools, json_mode, streaming]", "features: [chat]")
    manifest = unwrap(PARSER.parse(raw.encode()))
    outcome = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "missing_feature"


def test_embedding_manifest_cannot_bind_genius() -> None:
    manifest = unwrap(PARSER.parse(manifests.embedding_bytes()))
    outcome = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_runner"


def test_genius_shaped_manifest_cannot_bind_embed() -> None:
    manifest = unwrap(PARSER.parse(_genius_bytes()))
    outcome = role_fits(ProductRole.EMBED, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_runner"


def test_embedding_manifest_fits_embed() -> None:
    manifest = unwrap(PARSER.parse(manifests.embedding_bytes()))
    assert is_ok(role_fits(ProductRole.EMBED, manifest))


def test_rerank_manifest_fits_rerank() -> None:
    manifest = unwrap(PARSER.parse(manifests.rerank_bytes()))
    assert is_ok(role_fits(ProductRole.RERANK, manifest))
