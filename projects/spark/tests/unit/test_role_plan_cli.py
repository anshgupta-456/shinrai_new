"""role_plan.py stdout must be JSON so ops can json.loads SHINRAI_ROLE_PLAN."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SPARK = Path(__file__).resolve().parents[2]
REPO = SPARK.parents[1]


def test_role_plan_cli_stdout_is_pure_json() -> None:
    bindings = REPO / "deploy" / "model-plane" / "bindings.yaml"
    registry = SPARK / "models"
    script = SPARK / "scripts" / "role_plan.py"
    result = subprocess.run(
        [sys.executable, str(script), "--bindings", str(bindings), "--registry", str(registry)],
        cwd=SPARK,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan["sku"] == "corporate"
    roles = {step["role"] for step in plan["steps"]}
    assert {"embed", "rerank", "genius"} <= roles
