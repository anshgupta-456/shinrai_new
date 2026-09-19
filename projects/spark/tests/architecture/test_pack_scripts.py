from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
EXPORT = REPO / "ops" / "shinrai-pack-export.sh"
IMPORT = REPO / "ops" / "shinrai-pack-import.sh"
FORBIDDEN_START = (":8009", ":8005")


def test_export_import_scripts_exist_and_call_python() -> None:
    assert EXPORT.is_file()
    assert IMPORT.is_file()
    for path in (EXPORT, IMPORT):
        text = path.read_text(encoding="utf-8")
        assert "pack_export.py" in text or "pack_import.py" in text
        for token in FORBIDDEN_START:
            assert token not in text
    assert "--overlay-only" in IMPORT.read_text(encoding="utf-8")
    assert "--cutover-env" in IMPORT.read_text(encoding="utf-8")
    assert "spark-cutover.env" in IMPORT.read_text(encoding="utf-8")
    assert "product.env" not in IMPORT.read_text(encoding="utf-8")
    assert "--sidecar-registry" in IMPORT.read_text(encoding="utf-8")
    assert "SHINRAI_SIDECAR_REGISTRY" in IMPORT.read_text(encoding="utf-8")
