#!/usr/bin/env python3
"""Apply one role→plugin change to bindings.yaml (with .bak), or emit YAML on --stdout."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from spark.common.result import is_err
from spark.models.bindings import bindings_to_yaml, parse_bindings, with_role
from spark.models.roles import ProductRole


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--role", type=str, required=True)
    parser.add_argument("--plugin", type=str, required=True)
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="Write updated YAML to stdout only (no .bak / no rewrite).",
    )
    args = parser.parse_args()

    raw = args.bindings.read_bytes()
    outcome = parse_bindings(raw)
    if is_err(outcome):
        sys.stderr.write(f"{outcome.error.code}: {outcome.error.detail}\n")
        return 2
    try:
        role = ProductRole(args.role)
    except ValueError:
        sys.stderr.write(f"unknown_role: {args.role}\n")
        return 2
    if not args.plugin:
        sys.stderr.write("invalid_plugin: empty\n")
        return 2

    updated = with_role(outcome.value, role, args.plugin)
    text = bindings_to_yaml(updated)
    if args.stdout:
        sys.stdout.write(text)
        return 0

    bak = Path(f"{args.bindings}.bak")
    bak.write_bytes(raw)
    args.bindings.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
