#!/usr/bin/env python3
"""Validate a sidecar plugin and write the role binding (no Spark enable/flip)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from spark.common.result import is_err
from spark.models.bindings import bindings_to_yaml, parse_bindings, with_role
from spark.models.roles import ProductRole, is_sidecar_role
from spark.models.sidecars import parse_sidecar, sidecar_fits


def main() -> int:  # noqa: PLR0911 — one return per refusal, by design
    parser = argparse.ArgumentParser()
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--role", type=str, required=True)
    parser.add_argument("--plugin", type=str, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument(
        "--stdout",
        action="store_true",
        help="Write updated YAML to stdout only (no .bak / no rewrite).",
    )
    args = parser.parse_args()

    try:
        role = ProductRole(args.role)
    except ValueError:
        sys.stderr.write(f"unknown_role: {args.role}\n")
        return 2
    if not is_sidecar_role(role):
        sys.stderr.write(f"wrong_plane: {args.role}\n")
        return 2
    if not args.plugin:
        sys.stderr.write("invalid_plugin: empty\n")
        return 2

    manifest_path = args.registry / args.plugin / "sidecar.yaml"
    if not manifest_path.is_file():
        sys.stderr.write(f"plugin_missing: {manifest_path}\n")
        return 2
    parsed = parse_sidecar(manifest_path.read_bytes())
    if is_err(parsed):
        sys.stderr.write(f"{parsed.error.code}: {parsed.error.detail}\n")
        return 2
    if parsed.value.metadata.name != args.plugin:
        sys.stderr.write(f"name_mismatch: {args.plugin} != {parsed.value.metadata.name}\n")
        return 2
    fit = sidecar_fits(role, parsed.value)
    if is_err(fit):
        sys.stderr.write(f"role_unfit: {fit.error.code}\n")
        return 2

    raw = args.bindings.read_bytes()
    outcome = parse_bindings(raw)
    if is_err(outcome):
        sys.stderr.write(f"{outcome.error.code}: {outcome.error.detail}\n")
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
