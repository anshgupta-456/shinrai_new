from spark.common.result import is_err, unwrap
from spark.models.packs import parse_pack
from spark.models.roles import ProductRole

CORPORATE = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank]
sidecars: []
exclude_plugins:
  - extra-vision
  - extra-mid
"""

UNKNOWN_ROLE = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: corporate
allowed_products: [corporate]
roles: [genius, embed, rerank, wizard]
sidecars: []
exclude_plugins:
  - extra-vision
  - extra-mid
"""


def test_parses_corporate_pack() -> None:
    pack = unwrap(parse_pack(CORPORATE))
    assert pack.sku == "corporate"
    assert pack.roles == (ProductRole.GENIUS, ProductRole.EMBED, ProductRole.RERANK)
    assert pack.exclude_plugins == ("extra-vision", "extra-mid")
    assert pack.plugins_from is None


def test_plugins_from_is_recorded() -> None:
    raw = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: education
allowed_products: [education]
roles: [genius, embed, rerank]
plugins_from: corporate
"""
    pack = unwrap(parse_pack(raw))
    assert pack.plugins_from == "corporate"


def test_unknown_role_in_pack_is_refused() -> None:
    outcome = parse_pack(UNKNOWN_ROLE)
    assert is_err(outcome)
    assert outcome.error.code == "unknown_role"


def test_pack_roles_must_cover_sku_required() -> None:
    raw = b"""
apiVersion: shinrai.pack/v1
kind: SkuPack
sku: factory
allowed_products: [factory]
roles: [genius, embed, rerank]
"""
    outcome = parse_pack(raw)
    assert is_err(outcome)
    assert outcome.error.code == "missing_required_role"


def test_wrong_kind_is_refused() -> None:
    outcome = parse_pack(CORPORATE.replace(b"kind: SkuPack", b"kind: RoleBindings"))
    assert is_err(outcome)
    assert outcome.error.code == "unsupported_kind"
