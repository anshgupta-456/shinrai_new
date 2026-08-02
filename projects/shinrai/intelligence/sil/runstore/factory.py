"""RunStore factory — selects desktop / appliance transitional / memory (P5-M2)."""

from __future__ import annotations

from sil.config import SilConfig, load_sil_config
from sil.runstore.desktop_sqlite import DesktopSqliteRunStore
from sil.runstore.state import InMemoryRunStore, SqliteRunStore


def build_run_store(
    *,
    environ: dict[str, str] | None = None,
    config: SilConfig | None = None,
) -> InMemoryRunStore:
    """Construct the process RunStore.

    - ``desktop`` → ``DesktopSqliteRunStore`` at ``SIL_DESKTOP_STORE``
      (expires legacy appliance rows if ``SIL_RUNSTORE_PATH`` still set; no dual-write)
    - ``appliance_transitional`` → legacy ``SqliteRunStore`` at ``SIL_RUNSTORE_PATH``
    - ``memory`` → ``InMemoryRunStore`` (tests / ephemeral)
    """
    cfg = config or load_sil_config(environ=environ)
    if cfg.state_mode == "desktop":
        store = DesktopSqliteRunStore(cfg.desktop_store_path, config=cfg)
        if cfg.runstore_path:
            # OAD-P5-2 Ruled B: expire old appliance; do not read/write new runs there.
            store.expire_legacy_appliance(cfg.runstore_path)
        return store
    if cfg.state_mode == "appliance_transitional":
        if not cfg.runstore_path:
            # Fail soft to memory only when path missing — operators should set path.
            return InMemoryRunStore(config=cfg)
        return SqliteRunStore(cfg.runstore_path, config=cfg)
    return InMemoryRunStore(config=cfg)


def default_run_store(*, environ: dict[str, str] | None = None) -> InMemoryRunStore:
    return build_run_store(environ=environ)
