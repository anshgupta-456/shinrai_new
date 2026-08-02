"""SIL runtime config (P5-M1 / P5-M2). Fail-closed on invalid values."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from sil.errors import ConfigError

DurablePayloadMode = Literal["metadata", "redacted", "full"]
StateMode = Literal["desktop", "appliance_transitional", "memory"]

_VALID_PAYLOAD_MODES: frozenset[str] = frozenset({"metadata", "redacted", "full"})
_VALID_STATE_MODES: frozenset[str] = frozenset(
    {"desktop", "appliance_transitional", "memory"}
)
_DEFAULT_RETENTION_DAYS = 30


@dataclass(frozen=True, slots=True)
class SilConfig:
    """Process-level SIL settings read from the environment."""

    durable_payload_mode: DurablePayloadMode = "metadata"
    run_retention_days: int = _DEFAULT_RETENTION_DAYS
    runstore_path: str = ""  # transitional appliance path (SIL_RUNSTORE_PATH)
    state_mode: StateMode = "memory"
    desktop_store_path: str = ""  # SIL_DESKTOP_STORE


def load_sil_config(*, environ: dict[str, str] | None = None) -> SilConfig:
    """Load and validate SIL config. Invalid values → ConfigError."""
    env = environ if environ is not None else dict(os.environ)
    raw_mode = (env.get("SIL_DURABLE_PAYLOAD_MODE") or "metadata").strip().lower()
    if raw_mode not in _VALID_PAYLOAD_MODES:
        raise ConfigError(
            "sil.config.durable_payload_mode",
            f"SIL_DURABLE_PAYLOAD_MODE must be one of "
            f"{sorted(_VALID_PAYLOAD_MODES)}; got {raw_mode!r}",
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

    runstore_path = (env.get("SIL_RUNSTORE_PATH") or "").strip()
    desktop_store = (env.get("SIL_DESKTOP_STORE") or "").strip()
    raw_state = (env.get("SIL_STATE_MODE") or "").strip().lower()

    if raw_state:
        if raw_state not in _VALID_STATE_MODES:
            raise ConfigError(
                "sil.config.state_mode",
                f"SIL_STATE_MODE must be one of "
                f"{sorted(_VALID_STATE_MODES)}; got {raw_state!r}",
            )
        state_mode: StateMode = raw_state  # type: ignore[assignment]
    elif desktop_store:
        state_mode = "desktop"
    elif runstore_path:
        state_mode = "appliance_transitional"
    else:
        state_mode = "memory"

    if state_mode == "desktop" and not desktop_store:
        raise ConfigError(
            "sil.config.desktop_store_required",
            "SIL_STATE_MODE=desktop requires SIL_DESKTOP_STORE (fail-closed)",
        )

    return SilConfig(
        durable_payload_mode=raw_mode,  # type: ignore[arg-type]
        run_retention_days=days,
        runstore_path=runstore_path,
        state_mode=state_mode,
        desktop_store_path=desktop_store,
    )
