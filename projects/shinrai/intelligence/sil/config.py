"""SIL runtime config (P5-M1). Fail-closed on invalid values."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from sil.errors import ConfigError

DurablePayloadMode = Literal["metadata", "redacted", "full"]

_VALID_MODES: frozenset[str] = frozenset({"metadata", "redacted", "full"})
_DEFAULT_RETENTION_DAYS = 30


@dataclass(frozen=True, slots=True)
class SilConfig:
    """Process-level SIL settings read from the environment."""

    durable_payload_mode: DurablePayloadMode = "metadata"
    run_retention_days: int = _DEFAULT_RETENTION_DAYS
    runstore_path: str = ""


def load_sil_config(*, environ: dict[str, str] | None = None) -> SilConfig:
    """Load and validate SIL config. Invalid mode/retention → ConfigError."""
    env = environ if environ is not None else dict(os.environ)
    raw_mode = (env.get("SIL_DURABLE_PAYLOAD_MODE") or "metadata").strip().lower()
    if raw_mode not in _VALID_MODES:
        raise ConfigError(
            "sil.config.durable_payload_mode",
            f"SIL_DURABLE_PAYLOAD_MODE must be one of "
            f"{sorted(_VALID_MODES)}; got {raw_mode!r}",
        )
    raw_days = (env.get("SIL_RUN_RETENTION_DAYS") or str(_DEFAULT_RETENTION_DAYS)).strip()
    try:
        days = int(raw_days)
    except ValueError as exc:
        raise ConfigError(
            "sil.config.run_retention_days",
            f"SIL_RUN_RETENTION_DAYS must be a non-negative integer; got {raw_days!r}",
        ) from exc
    if days < 0:
        raise ConfigError(
            "sil.config.run_retention_days",
            f"SIL_RUN_RETENTION_DAYS must be >= 0; got {days}",
        )
    path = (env.get("SIL_RUNSTORE_PATH") or "").strip()
    return SilConfig(
        durable_payload_mode=raw_mode,  # type: ignore[arg-type]
        run_retention_days=days,
        runstore_path=path,
    )
