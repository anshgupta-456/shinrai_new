from pathlib import Path

from spark.common.result import is_err, is_ok, unwrap
from spark.models.roles import ProductRole
from spark.models.sidecars import parse_sidecar, sidecar_fits

REPO = Path(__file__).resolve().parents[4]
SIDECARS = REPO / "deploy" / "model-plane" / "sidecars"
OCR = "unlimited-ocr"
ASR = "shinrai-asr"


def test_shipped_sidecar_plugins_parse_and_fit() -> None:
    found = sorted(p.name for p in SIDECARS.iterdir() if p.is_dir())
    assert found == sorted([ASR, OCR])
    ocr = unwrap(parse_sidecar((SIDECARS / OCR / "sidecar.yaml").read_bytes()))
    asr = unwrap(parse_sidecar((SIDECARS / ASR / "sidecar.yaml").read_bytes()))
    assert ocr.metadata.name == OCR
    assert asr.metadata.name == ASR
    assert is_ok(sidecar_fits(ProductRole.OCR, ocr))
    assert is_err(sidecar_fits(ProductRole.ASR, ocr))
    assert is_ok(sidecar_fits(ProductRole.ASR, asr))
    assert is_err(sidecar_fits(ProductRole.OCR, asr))
    assert is_err(sidecar_fits(ProductRole.GENIUS, ocr))
