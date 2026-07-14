"""experiment.py — reproducible run directories (fixes W7).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every invocation creates a unique, non-clobbering ``experiments/{ts}__{name}__{model}/``
holding everything needed to reconstruct the run with no live services:

    config.snapshot.yaml   the fully-merged, env-interpolated effective config
    manifest.json          run_id · git sha (+dirty) · captured env · seed · selection · host
    samples.jsonl          the structured per-sample log (written by the runner)
    outputs/<sample_id>/    per-sample artifacts
    metrics.json / report.* the aggregates + human report

v1 defaulted its work dir to ``/tmp/factory-ai-test-eval`` — not even valid on
Windows, and clobbered on every re-run. Here the timestamp+name+model key makes each
run distinct, and a collision suffix guarantees uniqueness.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import PACKAGE_ROOT, Config

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _slug(text: str, *, default: str = "run") -> str:
    s = _SAFE.sub("-", str(text or "").strip()).strip("-")
    return s or default


def _git_state() -> dict[str, Any]:
    """Best-effort git provenance; fail-soft to 'unknown' off the WS / outside a repo."""
    def _run(args: list[str]) -> str | None:
        try:
            out = subprocess.run(args, cwd=PACKAGE_ROOT, capture_output=True,
                                 text=True, timeout=5, check=False)
            return out.stdout.strip() if out.returncode == 0 else None
        except (FileNotFoundError, subprocess.SubprocessError):
            return None

    sha = _run(["git", "rev-parse", "HEAD"]) or os.environ.get("FACTORY_RELEASE_GIT_SHA", "unknown")
    dirty = _run(["git", "status", "--porcelain"])
    return {"sha": sha, "dirty": bool(dirty) if dirty is not None else None}


@dataclass
class Experiment:
    """Handle to one run directory + its provenance manifest."""

    run_id: str
    name: str
    model: str
    run_dir: Path
    manifest: dict[str, Any] = field(default_factory=dict)
    _used_output_dirs: set[str] = field(default_factory=set, repr=False)

    @property
    def outputs_dir(self) -> Path:
        return self.run_dir / "outputs"

    @property
    def samples_jsonl(self) -> Path:
        return self.run_dir / "samples.jsonl"

    @property
    def manifest_path(self) -> Path:
        return self.run_dir / "manifest.json"

    @property
    def config_snapshot_path(self) -> Path:
        return self.run_dir / "config.snapshot.yaml"

    def sample_output_dir(self, sample_id: str) -> Path:
        # Slug for readable dirs, but GUARANTEE uniqueness: two distinct sample ids
        # that slug to the same value (all-Japanese names → "sample"; "図面A"/"部品A" →
        # "A") must NOT share a dir and clobber each other's prediction.json.
        base = _slug(sample_id, default="sample")
        slug, n = base, 2
        while slug in self._used_output_dirs:
            slug, n = f"{base}-{n}", n + 1
        self._used_output_dirs.add(slug)
        d = self.outputs_dir / slug
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write_metrics(self, metrics: dict[str, Any]) -> Path:
        p = self.run_dir / "metrics.json"
        p.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return p

    def finalize(self, extra: dict[str, Any] | None = None) -> None:
        """Stamp the manifest with the end time (+ any summary) at run's end."""
        self.manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
        if extra:
            self.manifest.update(extra)
        self.manifest_path.write_text(
            json.dumps(self.manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def create_experiment(
    cfg: Config,
    *,
    name: str = "run",
    model: str | None = None,
    datasets: list[str] | None = None,
    ocr: str | None = None,
    pipeline_mode: str | None = None,
) -> Experiment:
    """Create + initialise a fresh, unique experiment directory."""
    model = model or str(cfg.get("models.default") or "model")
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    pattern = str(cfg.get("experiment.dir_pattern", "{ts}__{name}__{model}"))
    base = cfg.path("paths.experiments_dir")
    dir_name = pattern.format(ts=ts, name=_slug(name), model=_slug(model))

    run_dir = base / dir_name
    suffix = 2
    while run_dir.exists():                     # guarantee non-clobbering uniqueness
        run_dir = base / f"{dir_name}-{suffix}"
        suffix += 1
    (run_dir / "outputs").mkdir(parents=True, exist_ok=True)

    run_id = uuid.uuid4().hex[:12]
    env_keys = cfg.get("experiment.capture_env_keys", []) or []
    manifest: dict[str, Any] = {
        "run_id": run_id,
        "suite": {"name": cfg.get("suite.name"), "version": cfg.get("suite.version")},
        "name": name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
        "host": os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or _hostname(),
        "git": _git_state() if cfg.get("experiment.capture_git_sha", True) else {"sha": "skipped"},
        "seed": cfg.get("run.seed"),
        "selection": {
            "model": model,
            "datasets": datasets if datasets is not None else cfg.get("datasets.enabled", []),
            "ocr": ocr if ocr is not None else cfg.get("ocr_engines.default"),
            "pipeline_mode": pipeline_mode or cfg.get("pipeline.mode"),
        },
        "captured_env": {k: os.environ.get(k) for k in env_keys},
        "config_sources": cfg.sources,
    }

    exp = Experiment(run_id=run_id, name=name, model=model, run_dir=run_dir, manifest=manifest)
    exp.manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if cfg.get("experiment.snapshot_config", True):
        _snapshot_config(cfg, exp.config_snapshot_path)

    return exp


def _hostname() -> str:
    try:
        import socket
        return socket.gethostname()
    except Exception:  # noqa: BLE001
        return "unknown"


def _snapshot_config(cfg: Config, path: Path) -> None:
    import yaml  # local import; core dep but keep module import cheap
    path.write_text(
        "# effective merged config for this run (env already interpolated)\n"
        + yaml.safe_dump(cfg.raw, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
