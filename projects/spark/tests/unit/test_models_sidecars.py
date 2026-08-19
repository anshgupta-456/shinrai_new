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


def test_ocr_sidecar_fits_ocr_role() -> None:
    manifest = unwrap(parse_sidecar(OCR))
    assert is_ok(sidecar_fits(ProductRole.OCR, manifest))
    assert is_err(sidecar_fits(ProductRole.ASR, manifest))
    assert is_err(sidecar_fits(ProductRole.GENIUS, manifest))


def test_asr_sidecar_fits_asr_role() -> None:
    manifest = unwrap(parse_sidecar(ASR))
    assert is_ok(sidecar_fits(ProductRole.ASR, manifest))
    assert is_err(sidecar_fits(ProductRole.OCR, manifest))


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
