#!/usr/bin/env python3
"""CI / ops gate: SIL desktop disk auditor (P5-M9).

Fail-closed when durable run/idem payloads contain prompt/completion bodies
under SIL_DURABLE_PAYLOAD_MODE=metadata|redacted.

Usage:
  SIL_DESKTOP_STORE=/path/to/runs.db python scripts/ci_sil_disk_auditor.py
  python scripts/ci_sil_disk_auditor.py --path /path/to/runs.db
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Allow `python scripts/ci_sil_disk_auditor.py` from intelligence root.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sil.config import load_sil_config  # noqa: E402
from sil.errors import ConfigError  # noqa: E402
from sil.observability.disk_auditor import audit_desktop_store  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SIL desktop disk auditor (P5-M9)")
    parser.add_argument(
        "--path",
        default="",
        help="Desktop SQLite path (default: SIL_DESKTOP_STORE)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full AuditReport JSON",
    )
    args = parser.parse_args(argv)
    try:
        cfg = load_sil_config()
    except ConfigError as exc:
        print(f"ci_sil_disk_auditor FAIL: {exc.code}: {exc.message}", file=sys.stderr)
        return 2

    path = (
        args.path
        or cfg.desktop_store_path
        or os.environ.get("SIL_DESKTOP_STORE")
        or ""
    ).strip()
    if not path:
        print(
            "ci_sil_disk_auditor FAIL: set --path or SIL_DESKTOP_STORE",
            file=sys.stderr,
        )
        return 2

    report = audit_desktop_store(path, config=cfg)
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report.ok else "FAIL"
        print(
            f"ci_sil_disk_auditor [{status}] "
            f"path={report.path} mode={report.durable_payload_mode} "
            f"runs={report.run_count} expired={report.expired_run_count} "
            f"findings={len(report.findings)}"
        )
        for f in report.findings:
            print(f"  - {f.code}: {f.message} (table={f.table} run_id={f.run_id})")

    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
