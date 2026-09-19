from pathlib import Path

from spark.common.result import is_err, is_ok, unwrap
from spark.models.roles import ProductRole, is_sidecar_role
from spark.models.sidecars import SIDECAR_NEED, parse_sidecar, sidecar_fits

REPO = Path(__file__).resolve().parents[4]
SIDECARS = REPO / "deploy" / "model-plane" / "sidecars"
OCR = "unlimited-ocr"
ASR = "shinrai-asr"
HERMES = "shinrai-hermes"
INGEST = "shinrai-ingest"
SEARCH = "shinrai-searxng"
RENDER = "factory-render"
COMPILE = "factory-compile"
HERMES_EDU = "shinrai-hermes-education"
HERMES_FACTORY = "shinrai-hermes-factory"
SHIPPED = (
    ASR,
    COMPILE,
    HERMES,
    HERMES_EDU,
    HERMES_FACTORY,
    INGEST,
    OCR,
    RENDER,
    SEARCH,
)


def test_shipped_sidecar_plugins_parse_and_fit() -> None:
    found = sorted(p.name for p in SIDECARS.iterdir() if p.is_dir())
    assert found == sorted(SHIPPED)
    ocr = unwrap(parse_sidecar((SIDECARS / OCR / "sidecar.yaml").read_bytes()))
    asr = unwrap(parse_sidecar((SIDECARS / ASR / "sidecar.yaml").read_bytes()))
    hermes = unwrap(parse_sidecar((SIDECARS / HERMES / "sidecar.yaml").read_bytes()))
    ingest = unwrap(parse_sidecar((SIDECARS / INGEST / "sidecar.yaml").read_bytes()))
    search = unwrap(parse_sidecar((SIDECARS / SEARCH / "sidecar.yaml").read_bytes()))
    render = unwrap(parse_sidecar((SIDECARS / RENDER / "sidecar.yaml").read_bytes()))
    compile_ = unwrap(parse_sidecar((SIDECARS / COMPILE / "sidecar.yaml").read_bytes()))
    hermes_edu = unwrap(parse_sidecar((SIDECARS / HERMES_EDU / "sidecar.yaml").read_bytes()))
    factory_yaml = (SIDECARS / HERMES_FACTORY / "sidecar.yaml").read_bytes()
    hermes_factory = unwrap(parse_sidecar(factory_yaml))
    assert ocr.metadata.name == OCR
    assert asr.metadata.name == ASR
    assert hermes.metadata.name == HERMES
    assert ingest.metadata.name == INGEST
    assert search.metadata.name == SEARCH
    assert render.metadata.name == RENDER
    assert compile_.metadata.name == COMPILE
    assert hermes_edu.metadata.name == HERMES_EDU
    assert hermes_factory.metadata.name == HERMES_FACTORY
    assert is_ok(sidecar_fits(ProductRole.OCR, ocr))
    assert is_err(sidecar_fits(ProductRole.ASR, ocr))
    assert is_ok(sidecar_fits(ProductRole.ASR, asr))
    assert is_err(sidecar_fits(ProductRole.OCR, asr))
    assert is_ok(sidecar_fits(ProductRole.HERMES, hermes))
    assert is_ok(sidecar_fits(ProductRole.HERMES_EDUCATION, hermes))
    assert is_ok(sidecar_fits(ProductRole.HERMES_FACTORY, hermes))
    assert is_err(sidecar_fits(ProductRole.OCR, hermes))
    assert is_err(sidecar_fits(ProductRole.ASR, hermes))
    assert is_ok(sidecar_fits(ProductRole.INGEST, ingest))
    assert is_err(sidecar_fits(ProductRole.OCR, ingest))
    assert is_err(sidecar_fits(ProductRole.HERMES, ingest))
    assert is_ok(sidecar_fits(ProductRole.SEARCH, search))
    assert is_err(sidecar_fits(ProductRole.RENDER, search))
    assert is_ok(sidecar_fits(ProductRole.RENDER, render))
    assert is_err(sidecar_fits(ProductRole.COMPILE, render))
    assert is_ok(sidecar_fits(ProductRole.COMPILE, compile_))
    assert is_err(sidecar_fits(ProductRole.SEARCH, compile_))
    assert is_ok(sidecar_fits(ProductRole.HERMES_EDUCATION, hermes_edu))
    assert is_ok(sidecar_fits(ProductRole.HERMES, hermes_edu))
    assert is_ok(sidecar_fits(ProductRole.HERMES_FACTORY, hermes_factory))
    assert is_ok(sidecar_fits(ProductRole.HERMES, hermes_factory))
    assert is_err(sidecar_fits(ProductRole.OCR, hermes_edu))
    assert is_err(sidecar_fits(ProductRole.SEARCH, hermes_factory))
    assert is_err(sidecar_fits(ProductRole.GENIUS, ocr))
    assert is_err(sidecar_fits(ProductRole.GENIUS, hermes))
    assert is_err(sidecar_fits(ProductRole.GENIUS, ingest))
    assert is_err(sidecar_fits(ProductRole.GENIUS, search))
    assert set(SIDECAR_NEED) == {role for role in ProductRole if is_sidecar_role(role)}
