#!/usr/bin/env python3
"""vet.py — fail-closed license + integrity gate for the SHINRAI dataset manifest.

Validates every entry row in MANIFEST.md:
  - all required fields present and non-empty
  - license is in the explicit ALLOWED_LICENSES allowlist (anything else = FAIL,
    including unknown/ambiguous/missing — fail-closed)
  - language / format / product values are from the closed vocab
  - fixture file exists in fixtures/ (matched by sha256-named lookup) and its
    sha256 matches the manifest exactly

Exit 0 = every entry passes. Exit 1 = any violation. No network, stdlib only.
Usage: python3 vet.py [--manifest MANIFEST.md]
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ALLOWED_LICENSES = {
    "PDM-1.0",     # Public Domain Mark (保護期間満了)
    "US-Gov-PD",   # US Government work, 17 U.S.C. §105
    "PDL-1.0",     # 公共データ利用規約（第1.0版）
    "GJSTU-2.0",   # 政府標準利用規約（第2.0版）
    "CC-BY-4.0",   # Creative Commons Attribution 4.0
}
REQUIRED_FIELDS = (
    "id", "title", "source_url", "license", "language",
    "format", "product", "sha256", "notes",
)
ALLOWED_LANGUAGES = {"ja", "en"}
ALLOWED_FORMATS = {"pdf-born-digital", "pdf-scan", "pdf-mixed", "office", "image", "audio", "text"}
ALLOWED_PRODUCTS = {"corp", "edu", "both"}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def parse_entries(manifest_path: Path) -> list[dict[str, str]]:
    """Parse the '## Entries' markdown table into row dicts."""
    lines = manifest_path.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == "## Entries")
    except StopIteration:
        sys.exit("FAIL: no '## Entries' section in manifest")

    rows: list[dict[str, str]] = []
    header: list[str] | None = None
    for ln in lines[start + 1:]:
        s = ln.strip()
        if s.startswith("## "):  # next section
            break
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            header = cells
            if header != list(REQUIRED_FIELDS):
                sys.exit(f"FAIL: manifest header {header} != required {list(REQUIRED_FIELDS)}")
            continue
        if set(c.replace("-", "").replace(":", "") for c in cells) == {""}:
            continue  # separator row
        if len(cells) != len(header):
            sys.exit(f"FAIL: malformed row (expected {len(header)} cells): {s[:80]}")
        rows.append(dict(zip(header, cells)))
    if not rows:
        sys.exit("FAIL: manifest has zero entries")
    return rows


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(Path(__file__).parent / "MANIFEST.md"))
    args = ap.parse_args()
    manifest_path = Path(args.manifest)
    fixtures_dir = manifest_path.parent / "fixtures"

    entries = parse_entries(manifest_path)
    fixture_hashes = {sha256_of(p): p for p in sorted(fixtures_dir.glob("*")) if p.is_file()}

    errors: list[str] = []
    seen_ids: set[str] = set()
    for e in entries:
        eid = e.get("id", "<missing-id>")
        if eid in seen_ids:
            errors.append(f"{eid}: duplicate id")
        seen_ids.add(eid)
        for field in REQUIRED_FIELDS:
            if not e.get(field, "").strip():
                errors.append(f"{eid}: missing/empty field '{field}'")
        lic = e.get("license", "").strip()
        if lic not in ALLOWED_LICENSES:
            errors.append(f"{eid}: license '{lic}' NOT in allowlist {sorted(ALLOWED_LICENSES)} (fail-closed)")
        if e.get("language", "") not in ALLOWED_LANGUAGES:
            errors.append(f"{eid}: language '{e.get('language')}' not in {sorted(ALLOWED_LANGUAGES)}")
        if e.get("format", "") not in ALLOWED_FORMATS:
            errors.append(f"{eid}: format '{e.get('format')}' not in {sorted(ALLOWED_FORMATS)}")
        if e.get("product", "") not in ALLOWED_PRODUCTS:
            errors.append(f"{eid}: product '{e.get('product')}' not in {sorted(ALLOWED_PRODUCTS)}")
        digest = e.get("sha256", "").strip()
        if not SHA256_RE.match(digest):
            errors.append(f"{eid}: sha256 '{digest[:16]}…' is not a lowercase 64-hex digest")
        elif digest not in fixture_hashes:
            errors.append(f"{eid}: no file in fixtures/ with sha256 {digest[:16]}… (missing or corrupted)")
        else:
            print(f"OK   {eid}: {fixture_hashes[digest].name} · {lic} · {e['language']} · {e['format']}")

    # orphans: files on disk not covered by the manifest are a provenance hole
    manifest_digests = {e.get("sha256", "") for e in entries}
    for digest, p in fixture_hashes.items():
        if digest not in manifest_digests:
            errors.append(f"orphan fixture not in manifest: {p.name} ({digest[:16]}…)")

    if errors:
        print(f"\nFAIL ({len(errors)} violation(s)):", file=sys.stderr)
        for err in errors:
            print(f"  ✗ {err}", file=sys.stderr)
        return 1
    print(f"\nPASS: {len(entries)} entries vetted, licenses clean, hashes match, no orphans.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
