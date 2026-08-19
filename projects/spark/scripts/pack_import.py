#!/usr/bin/env python3
"""Import a SKU pack archive into a model registry (fail-closed, no server start)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from spark.common.result import is_err
from spark.models.pack_io import import_pack


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--bindings", type=Path, required=True)
    args = parser.parse_args()

    outcome = import_pack(
        archive=args.archive,
        registry_root=args.registry,
        bindings_path=args.bindings,
    )
    if is_err(outcome):
        sys.stderr.write(f"{outcome.error.code}: {outcome.error.detail}\n")
        return 2

    plan = outcome.value
    payload = {
        "sku": plan.sku,
        "allowed_products": list(plan.allowed_products),
        "plugins": list(plan.plugins),
        "roles": {role.value: plugin for role, plugin in plan.roles.items()},
    }
    sys.stdout.write(json.dumps(payload) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
