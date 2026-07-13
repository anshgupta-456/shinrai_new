"""Phase-3 tests — the dataset abstraction against REAL in-repo data + fixtures.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

factory_ir is tested against the actual 14-sample handwritten-sketch corpus in the
repo; ai_test_manifest and prepared against tiny built fixtures. Hermetic + offline.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench.config import load_config  # noqa: E402
from shinrai_bench.datasets import DatasetUnavailable, get_dataset, load_enabled  # noqa: E402
from shinrai_bench.datasets.registry import available_adapters  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"


def _cfg(*override_yaml: str):
    """Load base config plus inline override yaml snippets written to temp files."""
    tmp = Path(tempfile.mkdtemp())
    paths = []
    for i, text in enumerate(override_yaml):
        p = tmp / f"ov{i}.yaml"
        p.write_text(text, encoding="utf-8")
        paths.append(str(p))
    return load_config(str(CONFIG), *paths), tmp


def test_adapters_are_registered() -> None:
    adapters = available_adapters()
    assert {"factory_ir", "ai_test_manifest", "prepared"} <= set(adapters)


def test_factory_ir_reads_real_corpus() -> None:
    cfg = load_config(str(CONFIG))
    ds = get_dataset(cfg, "handwritten_sketch")
    samples = ds.samples()
    assert len(samples) == 14                       # the real corpus size
    assert ds.golden_kind == "sketchir"
    # every sample is labeled + resolves an image
    assert all(s.is_labeled for s in samples)
    assert all(s.images and s.images[0].is_file() for s in samples)
    by_id = {s.sample_id: s for s in samples}
    assert by_id["rect_two_holes"].tier == "standard"   # 2 holes → standard
    assert by_id["circle_2d"].tier == "easy"            # 0 holes → easy
    # describe() exposes the five required things
    d = ds.describe()
    for k in ("image_location", "annotations", "splits", "eval_adapter", "count"):
        assert k in d
    assert "eud_facets" in d["eval_adapter"]["metrics"]


def test_split_and_limit_filters() -> None:
    cfg, tmp = _cfg('evaluation:\n  limits:\n    max_samples_per_dataset: 3\n')
    try:
        ds = get_dataset(cfg, "handwritten_sketch")
        assert len(ds.samples()) == 3               # cap honored
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    cfg2, tmp2 = _cfg('datasets:\n  registry:\n    handwritten_sketch:\n      split: "easy"\n')
    try:
        ds2 = get_dataset(cfg2, "handwritten_sketch")
        assert ds2.samples() and all(s.tier == "easy" for s in ds2.samples())
    finally:
        shutil.rmtree(tmp2, ignore_errors=True)


def test_load_enabled_default_config() -> None:
    cfg = load_config(str(CONFIG))
    enabled = load_enabled(cfg)
    names = {d.name for d in enabled.available}
    assert "handwritten_sketch" in names            # enabled by default + available
    # ai_test_pdf is NOT in the default enabled list, so it isn't attempted here
    d = enabled.to_dict()
    assert d["available"] and isinstance(d["unavailable"], list)


def test_ai_test_manifest_fixture() -> None:
    root = Path(tempfile.mkdtemp())
    try:
        (root / "easy").mkdir()
        (root / "easy" / "a.pdf").write_bytes(b"%PDF-1.4 dummy")
        manifest = {"corpus": "ai-test-data", "samples": [
            {"id": "a", "tier": "easy", "path": "easy/a.pdf", "filename": "a.pdf",
             "pages": 1, "bytes": 14, "expected_family": "plate",
             "expected_geometry": {"hole_count": 2}},
        ]}
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        cfg, tmp = _cfg(f'datasets:\n  enabled: ["ai_test_pdf"]\n  registry:\n'
                        f'    ai_test_pdf:\n      root: "{root.as_posix()}"\n')
        try:
            ds = get_dataset(cfg, "ai_test_pdf")
            s = ds.samples()[0]
            assert s.sample_id == "a" and s.tier == "easy"
            assert s.source and s.source.is_file() and not s.images   # PDF, rendered later
            assert s.golden and s.golden["expected_geometry"]["hole_count"] == 2
            assert ds.golden_kind == "expected_geometry"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_prepared_fixture_and_golden_kind() -> None:
    root = Path(tempfile.mkdtemp())
    try:
        (root / "images").mkdir()
        (root / "images" / "r1.png").write_bytes(b"\x89PNG\r\n")  # placeholder bytes
        (root / "dataset.json").write_text(json.dumps(
            {"name": "cordfix", "golden_kind": "kv", "language": "en"}), encoding="utf-8")
        (root / "golden.jsonl").write_text(json.dumps(
            {"sample_id": "r1", "image": "r1.png", "golden": {"total": "100"},
             "tier": "test"}) + "\n", encoding="utf-8")
        cfg, tmp = _cfg(f'datasets:\n  enabled: ["cordfix"]\n  registry:\n'
                        f'    cordfix:\n      adapter: "prepared"\n      root: "{root.as_posix()}"\n')
        try:
            ds = get_dataset(cfg, "cordfix")
            assert ds.golden_kind == "kv"                     # read from dataset.json
            s = ds.samples()[0]
            assert s.sample_id == "r1" and s.golden["total"] == "100"
            assert s.images and s.images[0].name == "r1.png"
            assert "kv_f1" in ds.eval_adapter().applicable_metrics()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_unavailable_and_unknown() -> None:
    # prepared dataset that hasn't been downloaded → DatasetUnavailable (skip, not crash)
    empty = Path(tempfile.mkdtemp())
    try:
        cfg, tmp = _cfg(f'datasets:\n  enabled: ["missing"]\n  registry:\n'
                        f'    missing:\n      adapter: "prepared"\n      root: "{empty.as_posix()}"\n')
        try:
            try:
                get_dataset(cfg, "missing")
                raise AssertionError("expected DatasetUnavailable")
            except DatasetUnavailable as exc:
                assert "not prepared" in exc.reason
            enabled = load_enabled(cfg)
            assert not enabled.available and enabled.unavailable[0][0] == "missing"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        shutil.rmtree(empty, ignore_errors=True)

    # unknown adapter → KeyError
    cfg2, tmp2 = _cfg('datasets:\n  registry:\n    weird:\n      adapter: "nope"\n      root: "."\n')
    try:
        try:
            get_dataset(cfg2, "weird")
            raise AssertionError("expected KeyError")
        except KeyError:
            pass
    finally:
        shutil.rmtree(tmp2, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} dataset tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
