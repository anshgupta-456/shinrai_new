"""Configuration loader — the single source of truth for a benchmark run.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Nothing in the suite hardcodes a path, URL, model id, port, timeout, tolerance,
or dataset location: it all lives in a YAML config, ``${ENV}`` values are
interpolated from the process environment at load time (so secrets and
machine-specific URLs stay out of the file), and later layers may override.

``load_config(base, *overrides)`` deep-merges override files onto the base — the
mechanism behind per-machine / per-experiment config without copy-pasting the
whole file. Repo-relative paths resolve against the benchmark package root so the
suite runs identically from any working directory (a v1 pain: ``/tmp`` defaults
and ``127.0.0.1`` literals scattered across argparse + env).

Dependency-light on purpose: only PyYAML. Preflight and ``--help`` must work
before the heavy model/OCR/vision deps are importable.
"""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Any

#: benchmark package root = .../factory/benchmark  (this file is benchmark/shinrai_bench/config.py)
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PACKAGE_ROOT / "config" / "default.yaml"

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ConfigError(RuntimeError):
    """A configuration value is missing or malformed."""


def _interpolate_env(value: Any) -> Any:
    """Recursively replace ``${VAR}`` with ``os.environ['VAR']`` (empty when unset —
    the caller decides whether an empty value is fatal via :meth:`Config.require`)."""
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _interpolate_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate_env(v) for v in value]
    return value


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``override`` onto a copy of ``base`` (dicts merge, scalars
    and lists replace)."""
    out = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


class Config:
    """Dotted-path accessor over the merged, env-interpolated YAML."""

    def __init__(self, data: dict[str, Any], *, sources: list[str] | None = None):
        self._data = data
        self.sources = sources or []

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def require(self, dotted: str) -> Any:
        val = self.get(dotted, None)
        if val is None or val == "":
            raise ConfigError(f"missing required config value: {dotted}")
        return val

    def path(self, dotted: str, *, base: Path | None = None) -> Path:
        """Resolve a configured path. Absolute paths (e.g. WS ``/mnt/e/...``) pass
        through; relative paths resolve against ``base`` (default: package root)."""
        raw = str(self.require(dotted))
        p = Path(raw).expanduser()
        return p if p.is_absolute() else ((base or PACKAGE_ROOT) / p).resolve()

    def resolve(self, raw: str, *, base: Path | None = None) -> Path:
        """Resolve an arbitrary (possibly relative) path string the same way."""
        p = Path(str(raw)).expanduser()
        return p if p.is_absolute() else ((base or PACKAGE_ROOT) / p).resolve()

    @property
    def raw(self) -> dict[str, Any]:
        return self._data


def load_config(path: str | Path | None = None, *overrides: str | Path) -> Config:
    """Load the base config, deep-merge any override files, then env-interpolate.

    ``path`` defaults to ``config/default.yaml``. Each override is layered in order
    so the last one wins (base < machine < experiment < CLI-supplied)."""
    import yaml  # local import so `--help` works without PyYAML installed

    def _read(p: Path) -> dict[str, Any]:
        if not p.exists():
            raise ConfigError(f"config not found: {p}")
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}

    base_path = Path(path) if path else DEFAULT_CONFIG_PATH
    merged = _read(base_path)
    sources = [str(base_path)]
    for ov in overrides:
        if not ov:
            continue
        ov_path = Path(ov)
        merged = _deep_merge(merged, _read(ov_path))
        sources.append(str(ov_path))

    return Config(_interpolate_env(merged), sources=sources)


def resolve_registry_url(cfg: Config, group: str, key: str | None) -> tuple[str | None, str | None]:
    """Resolve a registry backend key → its service URL.

    Looks up ``<group>.registry.<key>`` (``group`` = ``models`` | ``ocr_engines``);
    the URL is the ``url_env`` environment override when set, else ``default_url``.
    Returns ``(url, error)`` with exactly one non-None. Centralised so preflight and
    every live stage resolve endpoints identically — no scattered 127.0.0.1 literals."""
    if not key:
        return None, f"no {group} selected"
    reg = cfg.get(f"{group}.registry.{key}")
    if not isinstance(reg, dict):
        return None, f"{group} '{key}' not in registry"
    env = reg.get("url_env")
    url = (os.environ.get(env) if env else None) or reg.get("default_url")
    if not url:
        return None, f"{group} '{key}' has no url (set ${env} or a default_url)"
    return url, None
