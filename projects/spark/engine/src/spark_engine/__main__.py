"""Entrypoint: ``python -m spark_engine``. The supervisor spawns exactly this."""

from __future__ import annotations

import asyncio

from spark_engine.bootstrap import main

if __name__ == "__main__":
    asyncio.run(main())
