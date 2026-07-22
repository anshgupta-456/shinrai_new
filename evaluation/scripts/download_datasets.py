"""download_datasets.py — fetch the evaluation corpora from HuggingFace.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Downloads (idempotently, verified) the datasets named in config.yaml:
  * FinanceBench      (PatronusAI/financebench)        — EN financial QA
  * BEIR SciFact      (BeIR/scifact  + -qrels)         — EN scientific retrieval
  * BEIR FiQA         (BeIR/fiqa     + -qrels)         — EN financial retrieval
  * JaQuAD            (SkelterLabsInc/JaQuAD)          — JA extractive QA

Each dataset is cached under ``datasets/<name>/hf`` and a small
``datasets/<name>/download.json`` records the configs/splits/row-counts so a
re-run skips work and prepare_dataset.py can re-open the exact same cache with no
network. "custom" is user-provided and never downloaded.

Run:  python evaluation/scripts/download_datasets.py [--only scifact,jaquad] [--force]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from utils import Config, load_config, setup_logging

# Which config keys to actually download (custom is local-only).
_DOWNLOADABLE = ("financebench", "beir_scifact", "beir_fiqa", "jaquad")


def _cache_dir(cfg: Config, name: str) -> Path:
    d = cfg.path("paths.datasets_dir") / name / "hf"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _record(cfg: Config, name: str, info: dict[str, Any]) -> None:
    out = cfg.path("paths.datasets_dir") / name / "download.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")


def _already(cfg: Config, name: str) -> bool:
    return (cfg.path("paths.datasets_dir") / name / "download.json").exists()


def _download_hf(hf_id: str, cache_dir: Path, config_name: str | None, split: str | None, log) -> dict[str, Any]:
    """Load one HF dataset (triggers the download into cache_dir) and return
    {split: n_rows}. Loading with a cache_dir makes it reproducible + offline
    afterwards."""
    from datasets import load_dataset  # local import: only needed here

    log.info("  load_dataset(%s%s%s)", hf_id, f", {config_name}" if config_name else "",
             f", split={split}" if split else "")
    ds = load_dataset(hf_id, config_name, split=split, cache_dir=str(cache_dir))
    counts: dict[str, Any] = {}
    if hasattr(ds, "items"):  # DatasetDict
        for k, v in ds.items():
            counts[k] = v.num_rows
    else:  # single Dataset (split given)
        counts[split or "all"] = ds.num_rows
    return counts


def download_financebench(cfg: Config, name: str, log) -> dict[str, Any]:
    hf_id = cfg.require(f"datasets.{name}.hf_id")
    counts = _download_hf(hf_id, _cache_dir(cfg, name), None, None, log)
    return {"hf_id": hf_id, "splits": counts, "language": cfg.get(f"datasets.{name}.language", "en")}


def download_jaquad(cfg: Config, name: str, log) -> dict[str, Any]:
    hf_id = cfg.require(f"datasets.{name}.hf_id")
    split = cfg.get(f"datasets.{name}.split", "validation")
    counts = _download_hf(hf_id, _cache_dir(cfg, name), None, split, log)
    return {"hf_id": hf_id, "split": split, "splits": counts, "language": "ja"}


def download_beir(cfg: Config, name: str, log) -> dict[str, Any]:
    """BEIR = corpus + queries + qrels (three loads)."""
    hf_id = cfg.require(f"datasets.{name}.hf_id")
    qrels_id = cfg.require(f"datasets.{name}.qrels_id")
    split = cfg.get(f"datasets.{name}.split", "test")
    cache = _cache_dir(cfg, name)
    corpus = _download_hf(hf_id, cache, "corpus", None, log)
    queries = _download_hf(hf_id, cache, "queries", None, log)
    qrels = _download_hf(qrels_id, cache, None, split, log)
    return {
        "hf_id": hf_id,
        "qrels_id": qrels_id,
        "split": split,
        "corpus": corpus,
        "queries": queries,
        "qrels": qrels,
        "language": "en",
    }


_HANDLERS = {
    "financebench": download_financebench,
    "beir_scifact": download_beir,
    "beir_fiqa": download_beir,
    "jaquad": download_jaquad,
}


def main() -> int:
    ap = argparse.ArgumentParser(description="Download evaluation datasets from HuggingFace.")
    ap.add_argument("--config", default=None, help="path to config.yaml")
    ap.add_argument("--only", default="", help="comma list of dataset keys to fetch (default: all in config)")
    ap.add_argument("--force", action="store_true", help="re-download even if already present")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "download_datasets")

    configured = list(cfg.get("evaluation.datasets", []))
    wanted = [d for d in configured if d in _DOWNLOADABLE]
    if args.only:
        keys = {k.strip() for k in args.only.split(",") if k.strip()}
        wanted = [d for d in _DOWNLOADABLE if d in keys or d.split("_")[-1] in keys]
    if "scanned_docs" in configured:
        log.info(
            "scanned_docs is built locally (image-only PDFs), NOT downloaded — "
            "run:  python evaluation/scripts/make_scanned_pdfs.py   "
            "(prepare_dataset.py also builds it on first run). Synthetic pages "
            "fetch a few public-domain Gutenberg texts on first build.")
    if not wanted:
        log.warning("no HuggingFace datasets selected (scanned_docs/custom are local-only)")
        return 0

    ok, failed = [], []
    for name in wanted:
        if _already(cfg, name) and not args.force:
            log.info("✓ %s already downloaded (use --force to refresh)", name)
            ok.append(name)
            continue
        log.info("↓ downloading %s …", name)
        try:
            info = _HANDLERS[name](cfg, name, log)
            _record(cfg, name, info)
            log.info("✓ %s ready: %s", name, json.dumps(info.get("splits") or info.get("corpus") or {}))
            ok.append(name)
        except Exception as exc:  # noqa: BLE001 — one dataset failing must not abort the rest
            log.error("✗ %s failed: %s", name, exc)
            failed.append(name)

    log.info("done: %d ok, %d failed %s", len(ok), len(failed), failed or "")
    if "financebench" in ok:
        log.info(
            "note: FinanceBench source PDFs are NOT on HuggingFace. Drop real PDFs into "
            "%s to ingest them; otherwise prepare_dataset uses the dataset's evidence text.",
            cfg.path("paths.datasets_dir") / "financebench" / "pdfs",
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
