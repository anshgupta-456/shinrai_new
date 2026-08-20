#!/usr/bin/env python3
"""Export a SKU pack archive (pack.yaml + bindings + overlay + models/)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from spark.common.result import is_err
from spark.models.pack_io import export_pack


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--bindings", type=Path, required=True)
    parser.add_argument("--packs-dir", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sidecar-registry", type=Path, default=None)
    parser.add_argument("--with-ocr", action="store_true")
    parser.add_argument("--with-asr", action="store_true")
    parser.add_argument("--with-hermes", action="store_true")
    parser.add_argument("--with-ingest", action="store_true")
    parser.add_argument("--with-search", action="store_true")
    parser.add_argument("--with-render", action="store_true")
    parser.add_argument("--with-compile", action="store_true")
    parser.add_argument("--with-all-sidecars", action="store_true")
    args = parser.parse_args()

    outcome = export_pack(
        pack_path=args.pack,
        bindings_path=args.bindings,
        packs_dir=args.packs_dir,
        registry_root=args.registry,
        dest=args.out,
        sidecar_root=args.sidecar_registry,
        with_ocr=args.with_ocr,
        with_asr=args.with_asr,
        with_hermes=args.with_hermes,
        with_ingest=args.with_ingest,
        with_search=args.with_search,
        with_render=args.with_render,
        with_compile=args.with_compile,
        with_all_sidecars=args.with_all_sidecars,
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
