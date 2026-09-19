from spark.common.result import is_err, unwrap
from spark.models.bindings import parse_bindings
from spark.models.packs import parse_pack, resolve_pack_plan

BINDINGS = b"""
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

EDU_PACK = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
"""


def test_corporate_plan_three_plugins() -> None:
    pack = unwrap(parse_pack(CORP_PACK))
    bindings = unwrap(parse_bindings(BINDINGS))
    plan = unwrap(resolve_pack_plan(pack, bindings))
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")
    assert plan.sku == "corporate"


def test_education_plugins_from_does_not_add_a_fourth() -> None:
    corp = unwrap(parse_pack(CORP_PACK))
    edu = unwrap(parse_pack(EDU_PACK))
    bindings = unwrap(parse_bindings(BINDINGS))
    plan = unwrap(resolve_pack_plan(edu, bindings, related=corp))
    assert plan.sku == "education"
    assert plan.plugins == ("plugin-genius", "plugin-embed", "plugin-rerank")


def test_excluded_plugin_in_bindings_fails() -> None:
    pack = unwrap(parse_pack(CORP_PACK.replace(b"plugin-vision", b"plugin-genius")))
    bindings = unwrap(parse_bindings(BINDINGS))
    outcome = resolve_pack_plan(pack, bindings)
    assert is_err(outcome)
    assert outcome.error.code == "excluded_plugin"


def test_factory_without_vision_binding_fails() -> None:
    raw = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: factory
allowed_products: [factory]
roles: [genius, embed, rerank, vision]
"""
    pack = unwrap(parse_pack(raw))
    bindings = unwrap(parse_bindings(BINDINGS))
    outcome = resolve_pack_plan(pack, bindings)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"
