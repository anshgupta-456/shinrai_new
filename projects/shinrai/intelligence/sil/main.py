"""SIL service entrypoint (CPU product plane)."""

from __future__ import annotations

import os

from sil.api.app import serve


def main() -> None:
    host = os.environ.get("SIL_BIND_HOST", "0.0.0.0")
    port = int(os.environ.get("SIL_BIND_PORT", "8700"))
    serve(host=host, port=port)


if __name__ == "__main__":
    main()
