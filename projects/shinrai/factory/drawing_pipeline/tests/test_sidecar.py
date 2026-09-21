"""Factory sidecar :8420 — health and job POST without touching the model plane."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import time
import urllib.request

from drawing_pipeline import sidecar as sidecar_mod

# Core BE `validJobId` in routes/factory.ts — anything else is 400 "invalid job id".
CORE_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
SKETCH_TERMINAL = frozenset({"ready", "failed", "needs_clarify"})


def _wait_job(host, port, job_id, timeout=2.0):
    deadline = time.time() + timeout
    fetched = None
    while time.time() < deadline:
        try:
            fetched = json.loads(
                urllib.request.urlopen(f"http://{host}:{port}/jobs/{job_id}", timeout=5).read()
            )
        except Exception:
            time.sleep(0.05)
            continue
        if fetched.get("status") in SKETCH_TERMINAL:
            return fetched
        time.sleep(0.05)
    return fetched


def test_health_and_job_post_write_the_tree(tmp_path, monkeypatch):
    def fake_run(source, out_dir, **kw):
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "ir.json").write_text("{}", encoding="utf-8")
        (dest / "model.step").write_text("ISO-10303-21;", encoding="utf-8")
        return {"document_id": kw.get("document_id"), "ir": {}, "verify_report": {"status": "proposed"}, "cam_records": (), "interpret_errors": ()}

    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        import urllib.request

        health = json.loads(urllib.request.urlopen(f"http://{host}:{port}/health", timeout=5).read())
        assert health["pipeline"] == "drawing_pipeline"
        boundary = "----TestBoundary"
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"plate.png\"\r\n"
            f"Content-Type: image/png\r\n\r\n"
        ).encode() + png + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            f"http://{host}:{port}/jobs",
            data=body,
            method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert created["status"] == "extracting"
        assert CORE_JOB_ID.fullmatch(created["id"]), created["id"]
        assert (tmp_path / created["id"] / "upload.png").exists()
        fetched = _wait_job(host, port, created["id"])
        assert fetched["id"] == created["id"]
        # Sketch waitForFactoryJob only stops on ready / failed / needs_clarify.
        # "proposed" leaves the overlay spinning for 30 minutes.
        assert fetched["status"] == "needs_clarify", fetched["status"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_run_exception_is_failed(tmp_path, monkeypatch):
    def fake_run(source, out_dir, **kw):
        raise RuntimeError("raster exploded")

    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        req = urllib.request.Request(
            f"http://{host}:{port}/jobs",
            data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
            method="POST",
            headers={"Content-Type": "application/octet-stream"},
        )
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        fetched = _wait_job(host, port, created["id"])
        assert fetched["status"] == "failed", fetched
        assert fetched["errors"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_pdf_bytes_named_png_keep_the_pdf_suffix(tmp_path, monkeypatch):
    def fake_run(source, out_dir, **kw):
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        return {"document_id": kw.get("document_id"), "ir": {}, "verify_report": {}, "cam_records": (), "interpret_errors": ()}

    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        boundary = "----PdfBoundary"
        pdf = b"%PDF-1.6\n1 0 obj<<>>endobj\n"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"sketch.png\"\r\n"
            f"Content-Type: image/png\r\n\r\n"
        ).encode() + pdf + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            f"http://{host}:{port}/jobs",
            data=body,
            method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        fetched = _wait_job(host, port, created["id"])
        assert fetched["status"] == "needs_clarify", fetched["status"]
        assert (tmp_path / created["id"] / "upload.pdf").exists()
        assert not (tmp_path / created["id"] / "upload.png").exists()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_job_record_does_not_embed_pairwise_spatial_junk(tmp_path, monkeypatch):
    bloated = {
        "features": (
            [{"feature_type": "near", "id": f"n{i}"} for i in range(80)]
            + [{"feature_type": "slot", "id": "sl1", "realizable": True}]
        ),
        "dimensions": (),
        "relationships": [{"type": "near", "id": f"r{i}"} for i in range(80)],
        "constraints": [{"type": "near", "id": f"c{i}"} for i in range(80)],
    }

    def fake_run(source, out_dir, **kw):
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        return {
            "document_id": kw.get("document_id"),
            "ir": bloated,
            "verify_report": {},
            "cam_records": (),
            "interpret_errors": (),
        }

    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        req = urllib.request.Request(
            f"http://{host}:{port}/jobs",
            data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
            method="POST",
            headers={"Content-Type": "application/octet-stream"},
        )
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        fetched = _wait_job(host, port, created["id"])
        types = tuple(item.get("feature_type") for item in (fetched.get("ir") or {}).get("features") or ())
        assert "near" not in types
        assert "slot" in types
        assert len((fetched.get("ir") or {}).get("relationships") or ()) == 0
        raw = (tmp_path / created["id"] / "job.json").read_bytes()
        assert len(raw) < 20_000
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_write_job_retries_when_windows_denies_replace(tmp_path, monkeypatch):
    dest = tmp_path / "job"
    dest.mkdir()
    sidecar_mod._write_job(dest, {"id": "a", "status": "extracting"})
    hits = {"n": 0}
    real = Path.replace

    def flaky(self, target):
        hits["n"] += 1
        if hits["n"] < 4:
            raise PermissionError("Access is denied")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    sidecar_mod._write_job(dest, {"id": "a", "status": "needs_clarify"})
    body = json.loads((dest / "job.json").read_text(encoding="utf-8"))
    assert body["status"] == "needs_clarify"
    assert hits["n"] >= 4


def test_quote_ready_is_ready(tmp_path, monkeypatch):
    def fake_run(source, out_dir, **kw):
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        return {
            "document_id": kw.get("document_id"),
            "ir": {},
            "verify_report": {"status": "verified"},
            "cam_records": (),
            "interpret_errors": (),
            "quote_ready": True,
            "readiness": "quote_ready",
        }

    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        req = urllib.request.Request(
            f"http://{host}:{port}/jobs",
            data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
            method="POST",
            headers={"Content-Type": "application/octet-stream"},
        )
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        fetched = _wait_job(host, port, created["id"])
        assert fetched["status"] == "ready", fetched
        assert fetched["quote_ready"] is True
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_sample_job_id_is_the_32_hex_core_accepts(tmp_path, monkeypatch):
    def fake_run(source, out_dir, **kw):
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        return {"document_id": kw.get("document_id"), "ir": {}, "verify_report": {}, "cam_records": (), "interpret_errors": ()}

    samples = tmp_path / "samples"
    samples.mkdir()
    (samples / "circle_2d.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    monkeypatch.setattr(sidecar_mod, "SAMPLES", samples)
    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path / "jobs")
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        import urllib.request

        req = urllib.request.Request(f"http://{host}:{port}/samples/circle_2d/job", method="POST", data=b"")
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        assert CORE_JOB_ID.fullmatch(created["id"]), created["id"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_corpus_lists_tiers_and_runs_a_drawing(tmp_path, monkeypatch):
    corpus_dir = tmp_path / "AIテストデータ"
    pdf = b"%PDF-1.6\n1 0 obj<<>>endobj\n"
    for rel in ("簡単/a.pdf", "普通/b.pdf", "複雑/c.pdf", "guide.pdf", "普通/.hidden.pdf"):
        (corpus_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (corpus_dir / rel).write_bytes(pdf)
    monkeypatch.setenv("FACTORY_CORPUS_DIR", str(corpus_dir))
    seen = {}

    def fake_run(source, out_dir, **kw):
        seen["source"] = Path(source)
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"document_id": kw.get("document_id"), "ir": {}, "verify_report": {}, "cam_records": (), "interpret_errors": ()}

    monkeypatch.setattr(sidecar_mod, "run_file", fake_run)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path / "jobs")
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    base = f"http://{host}:{port}"
    try:
        listed = json.loads(urllib.request.urlopen(f"{base}/corpus", timeout=5).read())
        # The Sketch picker groups by these exact tier names; slugs match BE CORPUS_SLUG_RE.
        assert [(d["slug"], d["tier"], d["filename"]) for d in listed["drawings"]] == [
            ("c001", "easy", "a.pdf"),
            ("c002", "standard", "b.pdf"),
            ("c003", "complex", "c.pdf"),
            ("c004", "guide", "guide.pdf"),
        ]
        assert listed["count"] == 4
        assert urllib.request.urlopen(f"{base}/corpus/c002/source", timeout=5).read() == pdf
        req = urllib.request.Request(f"{base}/corpus/c003/job", data=b"{}", method="POST")
        created = json.loads(urllib.request.urlopen(req, timeout=5).read())
        fetched = _wait_job(host, port, created["id"])
        assert fetched["status"] == "needs_clarify", fetched
        assert seen["source"].name == "c.pdf"
        missing = urllib.request.Request(f"{base}/corpus/c999/job", data=b"{}", method="POST")
        try:
            urllib.request.urlopen(missing, timeout=5)
            raise AssertionError("unknown slug must 404")
        except urllib.error.HTTPError as err:
            assert err.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_corpus_unset_is_an_empty_list(tmp_path, monkeypatch):
    monkeypatch.delenv("FACTORY_CORPUS_DIR", raising=False)
    assert sidecar_mod.corpus.payload() == {"corpus": "ai-test-data", "count": 0, "drawings": []}


def test_a_job_orphaned_by_a_restart_is_failed_at_startup(tmp_path):
    orphan, done = tmp_path / ("a" * 32), tmp_path / ("b" * 32)
    for dest, status in ((orphan, "extracting"), (done, "needs_clarify")):
        dest.mkdir()
        (dest / "job.json").write_text(json.dumps({"id": dest.name, "status": status, "source_filename": "x.pdf"}), encoding="utf-8")
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path)
    httpd.server_close()
    reaped = json.loads((orphan / "job.json").read_text(encoding="utf-8"))
    # "extracting" with no worker behind it never ends; the FE only stops on a terminal status.
    assert reaped["status"] == "failed" and reaped["errors"], reaped
    assert reaped["source_filename"] == "x.pdf"
    assert json.loads((done / "job.json").read_text(encoding="utf-8"))["status"] == "needs_clarify"


def test_a_sample_serves_its_own_picture(tmp_path, monkeypatch):
    samples = tmp_path / "samples"
    samples.mkdir()
    png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 32
    (samples / "plate.png").write_bytes(png)
    monkeypatch.setattr(sidecar_mod, "SAMPLES", samples)
    httpd = sidecar_mod.make_server("127.0.0.1", 0, tmp_path / "jobs")
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        # coreClient.fetchFactorySampleImage throws "factory sample image 404" on anything but 2xx,
        # and the Sketch page calls it before it starts the sample's job.
        got = urllib.request.urlopen(f"http://{host}:{port}/samples/plate/image", timeout=5)
        assert got.headers["Content-Type"] == "image/png"
        assert got.read() == png
        try:
            urllib.request.urlopen(f"http://{host}:{port}/samples/nope/image", timeout=5)
            raise AssertionError("unknown sample must 404")
        except urllib.error.HTTPError as err:
            assert err.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
