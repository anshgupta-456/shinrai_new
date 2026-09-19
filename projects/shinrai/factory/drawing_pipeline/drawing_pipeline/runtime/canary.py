"""Canary — §7A.2. Disagreement marks the job SUSPECT."""
from __future__ import annotations

import json
from typing import Any


def canary_stamp(before: Any, after: Any) -> dict[str, bool]:
    left = json.dumps(before, sort_keys=True, default=str)
    right = json.dumps(after, sort_keys=True, default=str)
    agrees = left == right
    return {"canary_agrees": agrees, "suspect": not agrees}


class Canary:
    def __init__(self, runner) -> None:
        self.runner = runner

    def run(self) -> Any:
        return self.runner()
