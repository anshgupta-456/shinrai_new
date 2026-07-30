"""A script to boot the runtime and record the baseline GPU metrics.

Designed to be run via `gpurun .venv/bin/python scripts/record_baseline.py`.
"""

import asyncio
import os
from http import HTTPStatus
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from spark.bootstrap.container import build_runtime
from spark.bootstrap.shutdown import ordered_shutdown
from spark.common.context import Deadline
from spark.common.units import Millis
from spark.config.loader import load_settings

CONFIG_DIR = Path(__file__).parent.parent / "config"


async def main() -> None:
    print("Loading settings...")
    # Set before `load_settings`, which reads the process environment once.
    os.environ["SPARK_OBSERVABILITY__METRICS_ENABLED"] = "1"
    settings = load_settings(config_dir=CONFIG_DIR, environment="testing")
    print("Building runtime...")
    rt = build_runtime(settings)

    print("Starting components...")
    for comp in rt.components:
        await comp.start()

    print("\n--- Runtime Booted Successfully ---")

    transport = ASGITransport(app=rt.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        print("Sending dummy generate request to initialize metrics...")
        await client.post(
            "/v1/generate",
            json={
                "model": "default",
                "prompt": "Initialize metrics",
                "max_tokens": 10,
                "stream": False,
                "workload_class": "interactive",
            },
        )

        print("Querying /metrics...")
        resp = await client.get("/metrics")
        if resp.status_code == HTTPStatus.OK:
            print("\n=== GPU METRICS BASELINE ===")
            metrics_text = resp.text
            for line in metrics_text.splitlines():
                if "spark_gpu_" in line or "spark_runner_" in line:
                    print(line)
            print("============================\n")
        else:
            print(f"Failed to query metrics: {resp.status_code}")

    print("Initiating shutdown...")
    deadline = Deadline.after(rt.clock, Millis(5000))
    await ordered_shutdown(rt.components, deadline, rt.clock)
    print("Shutdown complete.")


if __name__ == "__main__":
    asyncio.run(main())
