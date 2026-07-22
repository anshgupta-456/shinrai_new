from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
from pathlib import Path

from mail_intake import (
    IntakeError,
    inspect_evidence_orphans_offline,
    reconcile_evidence_orphans_offline,
)

REPORT_MEMBER = "mail-orphans.json"
MAX_REPORT_BYTES = 32 * 1024 * 1024


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def _manifest(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise IntakeError("backup manifest could not be read") from error
    for line in lines:
        if not line or "=" not in line:
            raise IntakeError("backup manifest is invalid")
        key, value = line.split("=", 1)
        if not key or key in values:
            raise IntakeError("backup manifest is invalid")
        values[key] = value
    required = {"sha256", "mail_sqlite_integrity", "mail_orphan_report_sha256"}
    if not required.issubset(values) or values["mail_sqlite_integrity"] != "ok":
        raise IntakeError("backup manifest lacks verified mail evidence")
    return values


def _backup_report(archive: Path, manifest_path: Path) -> dict[str, object]:
    manifest = _manifest(manifest_path)
    if _sha256_file(archive) != manifest["sha256"]:
        raise IntakeError("backup archive hash does not match its manifest")
    try:
        with tarfile.open(archive, mode="r:gz") as bundle:
            matches: list[tarfile.TarInfo] = []
            for member in bundle:
                if member.name.removeprefix("./") == REPORT_MEMBER:
                    matches.append(member)
                    if len(matches) > 1:
                        break
            if len(matches) != 1 or not matches[0].isfile():
                raise IntakeError("backup archive lacks one orphan inventory")
            member = matches[0]
            if member.size < 2 or member.size > MAX_REPORT_BYTES:
                raise IntakeError("backup orphan inventory size is invalid")
            extracted = bundle.extractfile(member)
            if extracted is None:
                raise IntakeError("backup orphan inventory could not be read")
            content = extracted.read(MAX_REPORT_BYTES + 1)
    except (OSError, tarfile.TarError) as error:
        raise IntakeError("backup archive could not be verified") from error
    if len(content) != member.size:
        raise IntakeError("backup orphan inventory read was incomplete")
    report_sha256 = hashlib.sha256(content).hexdigest()
    if report_sha256 != manifest["mail_orphan_report_sha256"]:
        raise IntakeError("backup orphan inventory hash does not match its manifest")
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise IntakeError("backup orphan inventory is invalid JSON") from error
    if (
        not isinstance(payload, dict)
        or payload.get("format") != "factory-mail-orphan-inventory-v1"
    ):
        raise IntakeError("backup orphan inventory format is unsupported")
    return payload


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Quiesced Factory mail evidence orphan maintenance"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect")
    inspect_parser.add_argument("--data-dir", required=True)
    inspect_parser.add_argument(
        "--snapshot-copy",
        action="store_true",
        help="inspect a detached backup staging copy without the live-service lease",
    )
    reconcile_parser = subparsers.add_parser("reconcile")
    reconcile_parser.add_argument("--data-dir", required=True)
    reconcile_parser.add_argument("--backup-archive", required=True)
    reconcile_parser.add_argument("--backup-manifest", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        if arguments.command == "inspect":
            result = inspect_evidence_orphans_offline(
                arguments.data_dir,
                snapshot_copy=arguments.snapshot_copy,
            )
        else:
            backup_report = _backup_report(
                Path(arguments.backup_archive),
                Path(arguments.backup_manifest),
            )
            result = reconcile_evidence_orphans_offline(
                arguments.data_dir,
                backup_report,
            )
    except IntakeError as error:
        print(f"orphan maintenance refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
