"""CLI: python -m drawing_pipeline DRAWING --out JOBDIR

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import argparse
import json
import sys

from drawing_pipeline.job import run_file


def main(argv=None):
    parser = argparse.ArgumentParser(prog="drawing_pipeline")
    parser.add_argument("source")
    parser.add_argument("--out", required=True)
    parser.add_argument("--id")
    parser.add_argument("--plugin")
    args = parser.parse_args(argv)
    out = run_file(args.source, args.out, document_id=args.id, plugin=args.plugin)
    sys.stdout.write(json.dumps({"id": out.get("document_id"), "status": "proposed"}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
