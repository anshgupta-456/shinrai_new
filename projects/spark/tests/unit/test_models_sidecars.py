from spark.common.result import is_err, is_ok, unwrap
from spark.models.roles import ProductRole
from spark.models.sidecars import parse_sidecar, sidecar_fits

OCR = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-ocr
  version: "2026.08.20"
  license: mit
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /v1/parse
  default_url: http://127.0.0.1:9010
  env: SIL_PRODUCT_OCR_URL
capabilities:
  modalities: [vision, text]
  features: [parse]
  languages: [ja, en]
privacy:
  stateless: true
"""

ASR = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-asr
  version: "2026.08.20"
  license: mit
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /transcribe
  default_url: http://127.0.0.1:8211
  env: SHINRAI_ASR_URL
capabilities:
  modalities: [audio]
  features: [transcribe]
  languages: [ja, en]
privacy:
  stateless: true
"""

HERMES = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-hermes
  version: "2026.08.20"
  license: mit
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /v1/runs
  default_url: http://127.0.0.1:8801
  env: SHINRAI_AGENT_RUNTIME_URL_CORPORATE
capabilities:
  modalities: [text]
  features: [runs]
  languages: [ja, en]
privacy:
  stateless: true
"""

INGEST = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-ingest
  version: "2026.08.20"
  license: proprietary
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /ingest
  default_url: http://127.0.0.1:8209
  env: SHINRAI_INGEST_URL
capabilities:
  modalities: [vision, text]
  features: [ingest]
  languages: [ja, en]
privacy:
  stateless: true
"""

SEARCH = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-search
  version: "2026.08.20"
  license: agpl-3.0
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /search
  default_url: http://127.0.0.1:8230
  env: SEARXNG_URL
capabilities:
  modalities: [text]
  features: [search]
  languages: [ja, en]
privacy:
  stateless: true
"""

RENDER = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-render
  version: "0.1.0"
  license: proprietary
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /render
  default_url: http://127.0.0.1:8421
  env: FACTORY_RENDER_URL
capabilities:
  modalities: [text]
  features: [render]
  languages: [ja, en]
privacy:
  stateless: true
"""

COMPILE = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-compile
  version: "0.1.0"
  license: proprietary
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /compile
  default_url: http://127.0.0.1:8422
  env: FACTORY_COMPILE_URL
capabilities:
  modalities: [text]
  features: [compile]
  languages: [ja, en]
privacy:
  stateless: true
"""

HERMES_EDU = b"""
apiVersion: shinrai.sidecar/v1
kind: SidecarPlugin
metadata:
  name: plugin-hermes-edu
  version: "0.16.0"
  license: mit
  producer: SHRISTYVERSE G.K (JAPAN)
runtime:
  plane: sidecar
  endpoint: /v1/runs
  default_url: http://127.0.0.1:8802
  env: SHINRAI_AGENT_RUNTIME_URL_EDUCATION
capabilities:
  modalities: [text]
  features: [runs]
  languages: [ja, en]
privacy:
  stateless: true
"""


def test_ocr_sidecar_fits_ocr_role() -> None:
    manifest = unwrap(parse_sidecar(OCR))
    assert is_ok(sidecar_fits(ProductRole.OCR, manifest))
    assert is_err(sidecar_fits(ProductRole.ASR, manifest))
    assert is_err(sidecar_fits(ProductRole.GENIUS, manifest))


def test_asr_sidecar_fits_asr_role() -> None:
    manifest = unwrap(parse_sidecar(ASR))
    assert is_ok(sidecar_fits(ProductRole.ASR, manifest))
    assert is_err(sidecar_fits(ProductRole.OCR, manifest))
    assert is_err(sidecar_fits(ProductRole.HERMES, manifest))


def test_hermes_sidecar_fits_hermes_role() -> None:
    manifest = unwrap(parse_sidecar(HERMES))
    assert is_ok(sidecar_fits(ProductRole.HERMES, manifest))
    assert is_err(sidecar_fits(ProductRole.OCR, manifest))
    assert is_err(sidecar_fits(ProductRole.ASR, manifest))
    assert is_err(sidecar_fits(ProductRole.INGEST, manifest))
    assert is_err(sidecar_fits(ProductRole.GENIUS, manifest))


def test_ingest_sidecar_fits_ingest_role() -> None:
    manifest = unwrap(parse_sidecar(INGEST))
    assert is_ok(sidecar_fits(ProductRole.INGEST, manifest))
    assert is_err(sidecar_fits(ProductRole.OCR, manifest))
    assert is_err(sidecar_fits(ProductRole.ASR, manifest))
    assert is_err(sidecar_fits(ProductRole.HERMES, manifest))
    assert is_err(sidecar_fits(ProductRole.GENIUS, manifest))


def test_search_sidecar_fits_search_role() -> None:
    manifest = unwrap(parse_sidecar(SEARCH))
    assert is_ok(sidecar_fits(ProductRole.SEARCH, manifest))
    assert is_err(sidecar_fits(ProductRole.RENDER, manifest))
    assert is_err(sidecar_fits(ProductRole.HERMES, manifest))


def test_render_and_compile_sidecars_fit_own_roles() -> None:
    render = unwrap(parse_sidecar(RENDER))
    compile_ = unwrap(parse_sidecar(COMPILE))
    assert is_ok(sidecar_fits(ProductRole.RENDER, render))
    assert is_err(sidecar_fits(ProductRole.COMPILE, render))
    assert is_ok(sidecar_fits(ProductRole.COMPILE, compile_))
    assert is_err(sidecar_fits(ProductRole.RENDER, compile_))


def test_hermes_education_shares_runs_contract() -> None:
    manifest = unwrap(parse_sidecar(HERMES_EDU))
    assert is_ok(sidecar_fits(ProductRole.HERMES_EDUCATION, manifest))
    assert is_ok(sidecar_fits(ProductRole.HERMES, manifest))
    assert is_ok(sidecar_fits(ProductRole.HERMES_FACTORY, manifest))
    assert is_err(sidecar_fits(ProductRole.SEARCH, manifest))


def test_spark_plane_is_refused() -> None:
    raw = OCR.replace(b"plane: sidecar", b"plane: spark")
    outcome = parse_sidecar(raw)
    assert is_err(outcome)
    assert outcome.error.code == "wrong_plane"


def test_unknown_field_is_refused() -> None:
    raw = OCR.replace(b"stateless: true", b"stateless: true\n  extra: 1")
    outcome = parse_sidecar(raw)
    assert is_err(outcome)
    assert outcome.error.code == "unknown_field"


def test_model_plugin_kind_is_refused() -> None:
    raw = OCR.replace(b"kind: SidecarPlugin", b"kind: ModelPlugin")
    outcome = parse_sidecar(raw)
    assert is_err(outcome)
    assert outcome.error.code == "unsupported_kind"
