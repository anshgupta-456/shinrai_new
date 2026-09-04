"""The A/B switch header: refused unless the process allows it, stored on the job when it does.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]
FACTORY = API.parent
for _p in (FACTORY / "kernel", FACTORY / "vision", API):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import main  # noqa: E402
from factory_kernel.switches import active_overrides  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)

    async def no_pipeline(*a, **k):
        return None

    monkeypatch.setattr(main, "_run_upload_pipeline", no_pipeline)
    monkeypatch.setattr(main, "prewarm_factory_vlm", no_pipeline)
    return TestClient(main.app)


def _upload(client, headers):
    return client.post(
        "/jobs", files={"file": ("d.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, "image/png")},
        headers={"x-shinrai-tenant": "t", **headers},
    )


def test_the_header_is_refused_when_overrides_are_disabled(client, monkeypatch):
    monkeypatch.delenv("FACTORY_ALLOW_SWITCH_OVERRIDES", raising=False)
    resp = _upload(client, {"x-factory-switches": "FACTORY_VIEW_CROPS=1"})
    assert resp.status_code == 403, resp.text
    assert _upload(client, {}).status_code == 202, "no header, no refusal"


def test_the_header_is_stored_on_the_job_when_allowed(client, monkeypatch):
    monkeypatch.setenv("FACTORY_ALLOW_SWITCH_OVERRIDES", "1")
    resp = _upload(client, {"x-factory-switches": "FACTORY_VIEW_CROPS=1, FACTORY_EUD=1"})
    assert resp.status_code == 202, resp.text
    job = resp.json()
    assert job["switches"] == {"FACTORY_VIEW_CROPS": "1", "FACTORY_EUD": "1"}
    stored = client.get(f"/jobs/{job['id']}", headers={"x-shinrai-tenant": "t"}).json()
    assert stored["switches"] == job["switches"]


def test_a_malformed_header_is_a_400_not_a_partial_run(client, monkeypatch):
    monkeypatch.setenv("FACTORY_ALLOW_SWITCH_OVERRIDES", "1")
    resp = _upload(client, {"x-factory-switches": "FACTORY_VIEW_CROPS=1,PATH=/x"})
    assert resp.status_code == 400
    assert "PATH=/x" in resp.text


def test_the_pipeline_runs_under_the_jobs_switches(tmp_path, monkeypatch):
    """The override is active exactly for the job's pipeline call — seen from inside it."""
    import asyncio

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    seen: dict = {}

    async def fake_switched(job, job_dir, rec, tenant_id, product, selected_part_id):
        seen["overrides"] = active_overrides()

    monkeypatch.setattr(main, "_run_upload_pipeline_switched", fake_switched)
    job = main.JobRecord(
        id="a" * 32, status=main.JobStatus.PENDING, created_at="", updated_at="",
        source_filename="d.png", tenant_id="t", switches={"FACTORY_EUD": "1"},
    )
    (tmp_path / job.id).mkdir()
    main._save_job(job)
    asyncio.run(main._run_upload_pipeline_unlocked(job.id, "t", "factory"))
    assert seen["overrides"] == {"FACTORY_EUD": "1"}
    assert active_overrides() == {}, "and nothing leaks past the job"
