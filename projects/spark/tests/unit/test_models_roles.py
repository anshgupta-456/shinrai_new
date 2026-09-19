from spark.common.result import is_err, is_ok, unwrap
from spark.models.manifest import ManifestParser
from spark.models.roles import (
    ProductRole,
    aliases_for,
    is_sidecar_role,
    required_roles,
    role_fits,
)
from tests.fixtures import manifests

PARSER = ManifestParser()


def _genius_bytes() -> bytes:
    return manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp").encode()


def test_genius_publishes_both_product_aliases() -> None:
    assert aliases_for(ProductRole.GENIUS) == ("genius", "shinrai-genius")
    assert aliases_for(ProductRole.EMBED) == ("embed",)
    assert aliases_for(ProductRole.RERANK) == ("rerank",)
    assert aliases_for(ProductRole.VISION) == ("factory-vlm",)
    assert aliases_for(ProductRole.FACTORY_VISION_12B) == (
        "factory-vision-12b",
        "factory-vision",
    )
    assert aliases_for(ProductRole.FASTLANE) == ("shinrai-fast",)
    assert aliases_for(ProductRole.OCR) == ()
    assert aliases_for(ProductRole.ASR) == ()
    assert aliases_for(ProductRole.HERMES) == ()
    assert aliases_for(ProductRole.INGEST) == ()
    assert aliases_for(ProductRole.SEARCH) == ()
    assert aliases_for(ProductRole.RENDER) == ()
    assert aliases_for(ProductRole.COMPILE) == ()
    assert aliases_for(ProductRole.HERMES_EDUCATION) == ()
    assert aliases_for(ProductRole.HERMES_FACTORY) == ()


def test_corporate_required_roles_are_embed_rerank_genius() -> None:
    assert required_roles("corporate") == (
        ProductRole.EMBED,
        ProductRole.RERANK,
        ProductRole.GENIUS,
    )
    assert required_roles("education") == required_roles("corporate")
    assert ProductRole.VISION in required_roles("factory")
    assert ProductRole.FACTORY_VISION_12B not in required_roles("corporate")
    assert ProductRole.FACTORY_VISION_12B not in required_roles("factory")
    assert ProductRole.OCR not in required_roles("corporate")
    assert ProductRole.ASR not in required_roles("corporate")
    assert ProductRole.HERMES not in required_roles("corporate")
    assert ProductRole.INGEST not in required_roles("corporate")
    assert ProductRole.SEARCH not in required_roles("corporate")
    assert ProductRole.RENDER not in required_roles("corporate")
    assert ProductRole.COMPILE not in required_roles("corporate")
    assert ProductRole.HERMES_EDUCATION not in required_roles("corporate")
    assert ProductRole.HERMES_FACTORY not in required_roles("corporate")
    assert ProductRole.FASTLANE not in required_roles("corporate")
    assert is_sidecar_role(ProductRole.OCR)
    assert is_sidecar_role(ProductRole.ASR)
    assert is_sidecar_role(ProductRole.HERMES)
    assert is_sidecar_role(ProductRole.INGEST)
    assert is_sidecar_role(ProductRole.SEARCH)
    assert is_sidecar_role(ProductRole.RENDER)
    assert is_sidecar_role(ProductRole.COMPILE)
    assert is_sidecar_role(ProductRole.HERMES_EDUCATION)
    assert is_sidecar_role(ProductRole.HERMES_FACTORY)
    assert not is_sidecar_role(ProductRole.GENIUS)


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


def test_auxiliary_vision_chat_fits_factory_vision_12b() -> None:
    raw = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    raw = raw.replace("features: [chat, tools, json_mode, streaming]", "features: [chat]")
    raw = raw.replace("tier: pinned", "tier: warm\n  residency_class: auxiliary")
    raw = raw.replace("idle_timeout_s: 0", "idle_timeout_s: 600")
    manifest = unwrap(PARSER.parse(raw.encode()))
    assert is_ok(role_fits(ProductRole.FACTORY_VISION_12B, manifest))


def test_genius_shaped_manifest_cannot_bind_factory_vision_12b() -> None:
    manifest = unwrap(PARSER.parse(_genius_bytes()))
    outcome = role_fits(ProductRole.FACTORY_VISION_12B, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_residency"


def test_auxiliary_chat_fits_fastlane() -> None:
    raw = manifests.VALID_MANIFEST.replace('runner: "null"', "runner: llamacpp")
    raw = raw.replace("tier: pinned", "tier: warm\n  residency_class: auxiliary")
    raw = raw.replace("idle_timeout_s: 0", "idle_timeout_s: 600")
    manifest = unwrap(PARSER.parse(raw.encode()))
    assert is_ok(role_fits(ProductRole.FASTLANE, manifest))
    genius = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(genius)
    assert genius.error.code == "wrong_residency"


def test_genius_shaped_manifest_cannot_bind_fastlane() -> None:
    manifest = unwrap(PARSER.parse(_genius_bytes()))
    outcome = role_fits(ProductRole.FASTLANE, manifest)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_residency"


def test_spark_manifest_cannot_fill_ocr_or_asr() -> None:
    manifest = unwrap(PARSER.parse(manifests.ocr_bytes()))
    ocr = role_fits(ProductRole.OCR, manifest)
    asr = role_fits(ProductRole.ASR, manifest)
    hermes = role_fits(ProductRole.HERMES, manifest)
    ingest = role_fits(ProductRole.INGEST, manifest)
    search = role_fits(ProductRole.SEARCH, manifest)
    render = role_fits(ProductRole.RENDER, manifest)
    compile_ = role_fits(ProductRole.COMPILE, manifest)
    hermes_edu = role_fits(ProductRole.HERMES_EDUCATION, manifest)
    hermes_factory = role_fits(ProductRole.HERMES_FACTORY, manifest)
    assert is_err(ocr) and ocr.error.code == "wrong_plane"
    assert is_err(asr) and asr.error.code == "wrong_plane"
    assert is_err(hermes) and hermes.error.code == "wrong_plane"
    assert is_err(ingest) and ingest.error.code == "wrong_plane"
    assert is_err(search) and search.error.code == "wrong_plane"
    assert is_err(render) and render.error.code == "wrong_plane"
    assert is_err(compile_) and compile_.error.code == "wrong_plane"
    assert is_err(hermes_edu) and hermes_edu.error.code == "wrong_plane"
    assert is_err(hermes_factory) and hermes_factory.error.code == "wrong_plane"
