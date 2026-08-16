"""SIL service entrypoint (CPU product plane / desktop sidecar — OAD-P5-1 Ruled B)."""

from __future__ import annotations

import os
import sys

from sil.api.app import serve
from sil.config import load_sil_config
from sil.errors import ConfigError


def main() -> None:
    try:
        cfg = load_sil_config()
    except ConfigError as exc:
        print(f"SIL boot fail-closed: {exc.code}: {exc.message}", file=sys.stderr)
        raise SystemExit(2) from exc
    if cfg.state_mode == "desktop" and not cfg.desktop_store_path:
        print(
            "SIL boot fail-closed: desktop mode requires SIL_DESKTOP_STORE",
            file=sys.stderr,
        )
        raise SystemExit(2)
    host = os.environ.get("SIL_BIND_HOST", "0.0.0.0")
    port = int(os.environ.get("SIL_BIND_PORT", "8700"))
    serve(host=host, port=port)


if __name__ == "__main__":
    main()
