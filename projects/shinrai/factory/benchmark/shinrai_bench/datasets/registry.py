"""datasets/registry.py — key → adapter wiring (config-driven, Open/Closed).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Adapters self-register with ``@register("name")``; the config's
``datasets.registry.<key>.adapter`` selects one. Adding a dataset never touches
this file — you write an adapter + a config entry. ``load_enabled`` builds every
dataset named in ``datasets.enabled`` and returns the unavailable ones as
skip-with-reason rather than aborting.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import Config
from .base import Dataset, DatasetUnavailable

_ADAPTERS: dict[str, type[Dataset]] = {}
_LOADED = False


def register(name: str) -> Callable[[type[Dataset]], type[Dataset]]:
    """Class decorator: register an adapter under ``name`` (its config ``adapter`` key)."""
    def _wrap(cls: type[Dataset]) -> type[Dataset]:
        cls.adapter_name = name
        _ADAPTERS[name] = cls
        return cls
    return _wrap


def _ensure_adapters_loaded() -> None:
    """Import the adapters package so every adapter self-registers (lazy → no cycle)."""
    global _LOADED
    if not _LOADED:
        from . import adapters  # noqa: F401  (import triggers registration)
        _LOADED = True


def available_adapters() -> list[str]:
    _ensure_adapters_loaded()
    return sorted(_ADAPTERS)


def get_dataset(cfg: Config, key: str) -> Dataset:
    """Build one dataset by its config key. Raises :class:`DatasetUnavailable`
    (data missing) or ``KeyError`` (unknown adapter / key)."""
    _ensure_adapters_loaded()
    entry = cfg.get(f"datasets.registry.{key}")
    if not isinstance(entry, dict):
        raise KeyError(f"dataset '{key}' not in datasets.registry")
    adapter = entry.get("adapter")
    if adapter not in _ADAPTERS:
        raise KeyError(f"dataset '{key}' uses unknown adapter '{adapter}' "
                       f"(known: {', '.join(sorted(_ADAPTERS)) or 'none'})")

    raw_root = str(entry.get("root") or "").strip()
    if not raw_root:
        raise DatasetUnavailable(key, "no root configured (set the env/root in config)")
    root = cfg.resolve(raw_root)

    limits = cfg.get("evaluation.limits", {}) or {}
    ds = _ADAPTERS[adapter](
        key=key,
        root=root,
        entry=entry,
        split=str(entry.get("split") or "all"),
        max_samples=limits.get("max_samples_per_dataset"),
    )
    ds.check_available()   # raises DatasetUnavailable with an actionable reason
    return ds


@dataclass
class EnabledDatasets:
    available: list[Dataset] = field(default_factory=list)
    unavailable: list[tuple[str, str]] = field(default_factory=list)   # (key, reason)

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": [d.describe() for d in self.available],
            "unavailable": [{"key": k, "reason": r} for k, r in self.unavailable],
        }


def load_enabled(cfg: Config) -> EnabledDatasets:
    """Build every dataset in ``datasets.enabled``; collect the missing ones."""
    out = EnabledDatasets()
    for key in cfg.get("datasets.enabled", []) or []:
        try:
            out.available.append(get_dataset(cfg, key))
        except DatasetUnavailable as exc:
            out.unavailable.append((key, exc.reason))
        except KeyError as exc:
            out.unavailable.append((key, str(exc)))
    return out
