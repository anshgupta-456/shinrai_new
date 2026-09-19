#!/usr/bin/env python3
"""Print the enable/flip plan for bindings.yaml + a plugin registry directory."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

from spark.common.result import is_err
from spark.models.bindings import build_role_plan, role_plan_to_json


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    args = parser.parse_args()
    raw = args.bindings.read_bytes()
    leaked = io.StringIO()
    with contextlib.redirect_stdout(leaked):
        outcome = build_role_plan(raw, args.registry)
    leftover = leaked.getvalue()
    if leftover:
        sys.stderr.write(leftover)
    if is_err(outcome):
        sys.stderr.write(f"{outcome.error.code}: {outcome.error.detail}\n")
        return 2
    json.dump(role_plan_to_json(outcome.value), sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
