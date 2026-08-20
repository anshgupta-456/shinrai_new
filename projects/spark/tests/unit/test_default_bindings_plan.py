from pathlib import Path

from spark.common.result import unwrap
from spark.models.bindings import build_role_plan, parse_bindings
from spark.models.roles import ProductRole

REPO = Path(__file__).resolve().parents[4]
BINDINGS = REPO / "deploy" / "model-plane" / "bindings.yaml"
REGISTRY = Path(__file__).resolve().parents[2] / "models"


def test_repo_corporate_bindings_plan_against_shipped_plugins() -> None:
    assert BINDINGS.is_file()
    plan = unwrap(build_role_plan(BINDINGS.read_bytes(), REGISTRY))
    assert plan.sku == "corporate"
    roles = [s.role for s in plan.steps]
    assert roles == [ProductRole.EMBED, ProductRole.RERANK, ProductRole.GENIUS]
    assert plan.steps[2].aliases == ("genius", "shinrai-genius")


def test_repo_corporate_bindings_bind_ocr_and_asr_sidecars() -> None:
    bindings = unwrap(parse_bindings(BINDINGS.read_bytes()))
    assert bindings.roles[ProductRole.OCR] == "unlimited-ocr"
    assert bindings.roles[ProductRole.ASR] == "shinrai-asr"
    assert bindings.roles[ProductRole.HERMES] == "shinrai-hermes"
    assert bindings.roles[ProductRole.INGEST] == "shinrai-ingest"
    assert bindings.roles[ProductRole.SEARCH] == "shinrai-searxng"
    assert bindings.roles[ProductRole.RENDER] == "factory-render"
    assert bindings.roles[ProductRole.COMPILE] == "factory-compile"
    assert bindings.roles[ProductRole.HERMES_EDUCATION] == "shinrai-hermes-education"
    assert bindings.roles[ProductRole.HERMES_FACTORY] == "shinrai-hermes-factory"
