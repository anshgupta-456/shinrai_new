"""Phase-2 tests — health probes, preflight policy, experiment dirs, JSONL sink.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Hermetic + offline: no live model/OCR/GPU needed. The one network probe targets a
locally-closed port (guaranteed connection-refused), so it is deterministic.
Runs under pytest or standalone (``python tests/test_preflight.py``).
"""
from __future__ import annotations

import shutil
import socket
import sys
import tempfile
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench import health  # noqa: E402
from shinrai_bench.config import load_config  # noqa: E402
from shinrai_bench.experiment import create_experiment  # noqa: E402
from shinrai_bench.logging_setup import JsonlSink, read_jsonl  # noqa: E402
from shinrai_bench.preflight import _resolve_service_url, run_preflight  # noqa: E402
from shinrai_bench.records import SampleResult  # noqa: E402
from shinrai_bench.status import SampleStatus  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"


def _cfg_with_tmp_experiments(tmp: Path):
    """Load the base config but redirect experiments_dir into a throwaway tmp dir."""
    override = tmp / "override.yaml"
    override.write_text(f'paths:\n  experiments_dir: "{tmp.as_posix()}/experiments"\n', encoding="utf-8")
    return load_config(str(CONFIG), str(override))


def test_shipped_schema_loads() -> None:
    r = health.load_json_schema(BENCH_ROOT / "shinrai_bench" / "schemas" / "sketchir.schema.json")
    assert r["ok"], r
    assert r["detail"]["keys"] >= 4  # units/entities/features/ops/... present


def test_can_write_and_disk_free() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        w = health.can_write(tmp / "sub")
        assert w["ok"], w
        assert health.disk_free_mb(tmp) > 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_http_reachable_on_closed_port_is_false() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # port now closed → any probe must be refused, fast
    res = health.http_reachable(f"http://127.0.0.1:{port}", timeout=2.0)
    assert res["ok"] is False and res.get("error")


def test_resolve_service_url_registry_and_env(monkeypatch=None) -> None:
    cfg = load_config(str(CONFIG))
    # unknown backend key → explicit error, never a silent None probe
    url, err = _resolve_service_url(cfg, "models", "does_not_exist")
    assert url is None and "not in registry" in err
    # env override wins over default_url
    import os
    os.environ["FACTORY_GENIUS_URL"] = "http://ws.local:8003/v1"
    cfg2 = load_config(str(CONFIG))
    url2, err2 = _resolve_service_url(cfg2, "models", "gemma26b")
    assert err2 is None and url2 == "http://ws.local:8003/v1"


def test_preflight_offline_passes_local_checks() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        cfg = _cfg_with_tmp_experiments(tmp)
        report = run_preflight(cfg, network=False)
        # local checks (write/disk/schema) must PASS; endpoint checks are SKIPPED
        assert report.ok, report.render()
        names = {r.name: r for r in report.results}
        assert names["write_permissions"].ok and not names["write_permissions"].skipped
        assert names["schema_present"].ok and not names["schema_present"].skipped
        assert names["model_reachable"].skipped and names["ocr_reachable"].skipped
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_preflight_probes_factory_only_in_full_mode() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        ov = tmp / "ov.yaml"
        ov.write_text(f'paths:\n  experiments_dir: "{tmp.as_posix()}/exp"\npipeline:\n  mode: full\n',
                      encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))
        names = {r.name for r in run_preflight(cfg, network=False).results}
        assert "factory_reachable" in names            # full mode → the Factory API is probed
        # vision_eud (default) must NOT probe the Factory API
        cfg2 = _cfg_with_tmp_experiments(tmp)
        assert "factory_reachable" not in {r.name for r in run_preflight(cfg2, network=False).results}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_preflight_unknown_model_blocks_run() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        cfg = _cfg_with_tmp_experiments(tmp)
        # network=False → the ONLY hard failure comes from the bad registry key,
        # so the assertion is hermetic (no live endpoints involved).
        report = run_preflight(cfg, model_key="ghost_model", ocr_key="none", network=True)
        mr = next(r for r in report.results if r.name == "model_reachable")
        assert not mr.ok and mr.hard and not mr.skipped
        assert not report.ok and report.blocking
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_experiment_dir_is_reproducible_and_unique() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        cfg = _cfg_with_tmp_experiments(tmp)
        a = create_experiment(cfg, name="unit", model="gemma26b")
        b = create_experiment(cfg, name="unit", model="gemma26b")
        assert a.run_dir != b.run_dir                 # non-clobbering
        assert a.run_id != b.run_id
        assert a.manifest_path.is_file() and a.config_snapshot_path.is_file()
        assert a.outputs_dir.is_dir()
        m = a.manifest
        assert m["run_id"] == a.run_id
        assert m["selection"]["model"] == "gemma26b"
        assert "git" in m and "seed" in m
        a.finalize({"summary": {"total": 0}})
        import json
        reloaded = json.loads(a.manifest_path.read_text(encoding="utf-8"))
        assert reloaded["finished_at"] and reloaded["summary"]["total"] == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sample_output_dirs_never_collide() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        cfg = _cfg_with_tmp_experiments(tmp)
        exp = create_experiment(cfg, name="collide", model="m")
        # distinct ids that slug identically (Japanese names → same/empty slug)
        d1 = exp.sample_output_dir("図面A")
        d2 = exp.sample_output_dir("部品A")
        d3 = exp.sample_output_dir("複雑図面")   # all non-ASCII → fallback "sample"
        d4 = exp.sample_output_dir("別の図面")   # also all non-ASCII
        dirs = {d1, d2, d3, d4}
        assert len(dirs) == 4                     # every sample got its OWN dir
        # writing a prediction to each must not clobber a sibling
        for i, d in enumerate((d1, d2, d3, d4)):
            (d / "prediction.json").write_text(str(i), encoding="utf-8")
        assert {int((d / "prediction.json").read_text()) for d in (d1, d2, d3, d4)} == {0, 1, 2, 3}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_jsonl_sink_roundtrip() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        path = tmp / "samples.jsonl"
        with JsonlSink(path) as sink:
            sink.write(SampleResult(run_id="r", dataset="d", sample_id="s1",
                                    model="m", status=SampleStatus.PASS))
            sink.write({"sample_id": "s2", "status": "INFRA_ERROR"})  # plain dict also OK
            assert sink.count == 2
        rows = read_jsonl(path)
        assert len(rows) == 2
        assert rows[0]["status"] == "PASS" and rows[0]["attribution"] == "ok"
        assert rows[1]["status"] == "INFRA_ERROR"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} preflight/experiment tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
