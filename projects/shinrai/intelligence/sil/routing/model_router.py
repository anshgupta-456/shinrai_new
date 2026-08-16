"""ModelRouter — alias → SparkModelRef (alias only)."""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from sil.dto.dag import SparkModelRef
from sil.errors import ConfigError, ValidationError

_DEFAULT = Path(__file__).resolve().parent / "sil_model_routing.yaml"
_SAFE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")


class ModelRouter:
    def __init__(self, aliases: dict[str, str]) -> None:
        self._aliases = aliases

    @classmethod
    def load(cls, path: Path | None = None) -> ModelRouter:
        routing_path = path or routing_path_from_env()
        if not routing_path.is_file():
            raise ConfigError(
                "sil.routing.missing",
                f"model routing file not found: {routing_path}",
            )
        raw = yaml.safe_load(routing_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("aliases"), dict):
            raise ValidationError(
                "sil.routing.invalid",
                "routing file must contain aliases mapping",
            )
        aliases: dict[str, str] = {}
        for k, v in raw["aliases"].items():
            if not isinstance(k, str) or not isinstance(v, str):
                raise ValidationError(
                    "sil.routing.invalid",
                    "alias keys/values must be strings",
                )
            if "digest" in k.lower() or "digest" in v.lower():
                raise ValidationError(
                    "sil.intent.digest_forbidden",
                    "digest material forbidden in routing table",
                )
            if not _SAFE.fullmatch(k) or not _SAFE.fullmatch(v):
                raise ValidationError(
                    "sil.routing.unsafe_alias",
                    f"unsafe alias mapping {k!r}→{v!r}",
                )
            if "/" in v or "\\" in v or v.endswith(".gguf"):
                raise ValidationError(
                    "sil.routing.gguf_forbidden",
                    "GGUF paths forbidden; alias only",
                )
            aliases[k] = v
        if "genius" not in aliases or "fast" not in aliases:
            raise ValidationError(
                "sil.routing.incomplete",
                "routing must define genius and fast aliases",
            )
        return cls(aliases)

    def resolve_alias(self, alias: str) -> SparkModelRef:
        if alias not in self._aliases:
            raise ValidationError(
                "sil.routing.unknown_alias",
                f"unknown model alias {alias!r}",
                field="alias",
            )
        return SparkModelRef(alias=self._aliases[alias])

    def snapshot(self, used: set[str]) -> dict[str, SparkModelRef]:
        out: dict[str, SparkModelRef] = {}
        for alias in sorted(used):
            out[alias] = self.resolve_alias(alias)
        return out


def routing_path_from_env() -> Path:
    raw = os.environ.get("SIL_MODEL_ALIASES", "").strip()
    if raw:
        return Path(raw)
    return _DEFAULT
