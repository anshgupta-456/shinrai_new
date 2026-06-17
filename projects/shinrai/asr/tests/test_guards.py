"""Guard tests — no models needed. Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
import pytest
from fastapi.testclient import TestClient

from shinrai_asr.guards import GuardRejection, check_duration, check_extension, require_ns
from shinrai_asr.server import build_app


def test_require_ns_rejects():
    for bad in [None, "", ["a", "b"], "x" * 200, "evil\ntenant"]:
        with pytest.raises(GuardRejection):
            require_ns(bad, "corporate")
    with pytest.raises(GuardRejection):
        require_ns("tenant-1", "consumer")
    assert require_ns("tenant-1", "education") == ("tenant-1", "education")


def test_extension_allowlist():
    assert check_extension("meeting.webm") == ".webm"
    assert check_extension("voice.qta") == ".qta"
    assert check_extension("memo.QTA") == ".qta"
    for bad in ["x.exe", "x.pdf", "noext", "x.WAV.txt"]:
        with pytest.raises(GuardRejection):
            check_extension(bad)
    assert check_extension("UPPER.WAV") == ".wav"


def test_duration_caps():
    check_duration(60.0)
    with pytest.raises(GuardRejection):
        check_duration(0)
    with pytest.raises(GuardRejection):
        check_duration(4 * 3600)


def test_transcribe_fail_closed_without_ns():
    client = TestClient(build_app())
    r = client.post("/transcribe", files={"file": ("a.wav", b"RIFF0000WAVE")})
    assert r.status_code == 422
    assert "tenant_id" in r.json()["error"]["en"]


def test_transcribe_rejects_bad_extension():
    client = TestClient(build_app())
    r = client.post(
        "/transcribe",
        data={"tenant_id": "t1", "product": "corporate"},
        files={"file": ("malware.exe", b"MZ")},
    )
    assert r.status_code == 415


def test_health():
    client = TestClient(build_app())
    r = client.get("/health")
    assert r.status_code == 200
    assert "diarization" in r.json()
