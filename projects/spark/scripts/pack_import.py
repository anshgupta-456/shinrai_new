#!/usr/bin/env python3
"""Import a SKU pack archive into a model registry (fail-closed, no server start).

Full import copies plugins + bindings and writes overlay.env next to bindings
(the H200/Spark pin). Sidecar plugins in the archive land under --sidecar-registry
(default: deploy/model-plane/sidecars via the ops wrapper). --cutover-env upserts
SHINRAI_ALLOWED_PRODUCTS into the Spark cutover env (laptop Core:
~/.shinrai/spark-cutover.env). --overlay-only is the laptop path: pin Core from
the same archive without copying weights. There is no Product WS on this path.
"""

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
    parser.add_argument("--cutover-env", dest="cutover_env", type=Path, default=None)
    parser.add_argument("--sidecar-registry", type=Path, default=None)
    parser.add_argument("--overlay-only", action="store_true")
    args = parser.parse_args()

    outcome = import_pack(
        archive=args.archive,
        registry_root=args.registry,
        bindings_path=args.bindings,
        product_env_path=args.cutover_env,
        overlay_only=args.overlay_only,
        sidecar_root=args.sidecar_registry,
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
