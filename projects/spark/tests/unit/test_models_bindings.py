from spark.common.result import is_err, unwrap
from spark.models.bindings import bindings_to_yaml, parse_bindings, with_role
from spark.models.roles import ProductRole

VALID = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""


def test_parses_corporate_bindings() -> None:
    bindings = unwrap(parse_bindings(VALID))
    assert bindings.sku == "corporate"
    assert bindings.roles[ProductRole.GENIUS] == "plugin-genius"
    assert bindings.roles[ProductRole.EMBED] == "plugin-embed"


def test_plugin_path_escape_is_refused() -> None:
    raw = VALID.replace(b"genius: plugin-genius", b"genius: ../evil")
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "invalid_role_entry"


def test_unknown_role_key_is_refused() -> None:
    raw = VALID.replace(b"rerank: plugin-rerank", b"rerank: plugin-rerank\n  wizard: nope")
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "unknown_role"


def test_unknown_sku_is_refused() -> None:
    outcome = parse_bindings(VALID.replace(b"sku: corporate", b"sku: hobby"))
    assert is_err(outcome)
    assert outcome.error.code == "unknown_sku"


def test_corporate_missing_genius_is_refused() -> None:
    raw = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: corporate
roles:
  embed: plugin-embed
  rerank: plugin-rerank
"""
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_factory_missing_vision_is_refused() -> None:
    raw = b"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: factory
roles:
  genius: plugin-genius
  embed: plugin-embed
  rerank: plugin-rerank
"""
    outcome = parse_bindings(raw)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_wrong_kind_is_refused() -> None:
    outcome = parse_bindings(VALID.replace(b"kind: RoleBindings", b"kind: ModelPlugin"))
    assert is_err(outcome)
    assert outcome.error.code == "unsupported_kind"


def test_not_yaml_is_refused() -> None:
    outcome = parse_bindings(b"::::")
    assert is_err(outcome)
    assert outcome.error.code in {"not_yaml", "not_a_mapping"}


def test_round_trip_yaml() -> None:
    bindings = unwrap(parse_bindings(VALID))
    restored = unwrap(parse_bindings(bindings_to_yaml(bindings).encode()))
    assert restored.sku == bindings.sku
    assert restored.roles == bindings.roles


def test_with_role_replaces_one_plugin() -> None:
    bindings = unwrap(parse_bindings(VALID))
    updated = with_role(bindings, ProductRole.GENIUS, "other-genius")
    assert updated.roles[ProductRole.GENIUS] == "other-genius"
    assert updated.roles[ProductRole.EMBED] == "plugin-embed"
    again = unwrap(parse_bindings(bindings_to_yaml(updated).encode()))
    assert again.roles[ProductRole.GENIUS] == "other-genius"


def test_optional_factory_vision_12b_is_accepted_on_corporate() -> None:
    raw = VALID.replace(
        b"rerank: plugin-rerank",
        b"rerank: plugin-rerank\n  factory-vision-12b: plugin-12b",
    )
    bindings = unwrap(parse_bindings(raw))
    assert ProductRole.FACTORY_VISION_12B not in unwrap(parse_bindings(VALID)).roles
    assert bindings.roles[ProductRole.FACTORY_VISION_12B] == "plugin-12b"


def test_optional_ocr_and_asr_are_accepted_on_corporate() -> None:
    extra = (
        b"rerank: plugin-rerank\n"
        b"  ocr: plugin-ocr\n"
        b"  asr: plugin-asr\n"
        b"  hermes: plugin-hermes\n"
        b"  ingest: plugin-ingest\n"
        b"  search: plugin-search\n"
        b"  render: plugin-render\n"
        b"  compile: plugin-compile\n"
        b"  hermes-education: plugin-hermes-edu\n"
        b"  hermes-factory: plugin-hermes-factory"
    )
    raw = VALID.replace(b"rerank: plugin-rerank", extra)
    bindings = unwrap(parse_bindings(raw))
    assert bindings.roles[ProductRole.OCR] == "plugin-ocr"
    assert bindings.roles[ProductRole.ASR] == "plugin-asr"
    assert bindings.roles[ProductRole.HERMES] == "plugin-hermes"
    assert bindings.roles[ProductRole.INGEST] == "plugin-ingest"
    assert bindings.roles[ProductRole.SEARCH] == "plugin-search"
    assert bindings.roles[ProductRole.RENDER] == "plugin-render"
    assert bindings.roles[ProductRole.COMPILE] == "plugin-compile"
    assert bindings.roles[ProductRole.HERMES_EDUCATION] == "plugin-hermes-edu"
    assert bindings.roles[ProductRole.HERMES_FACTORY] == "plugin-hermes-factory"
