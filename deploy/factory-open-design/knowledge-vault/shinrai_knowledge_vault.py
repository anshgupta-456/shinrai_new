#!/usr/bin/env python3
"""Fail-closed Vault-LD projection for SHINRAI Factory.

This intentionally implements the bounded subset used by Factory and emits a
strict N-Triples-shaped Turtle projection. It does not fetch contexts, execute
content, or write outside the requested vault root.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

VLD_PATH = "https://github.com/The-Knowledge-Graph-Guys/vault-ld#path"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
ID_RE = re.compile(r"^https://[^\s<>]+$")
IRI_RE = re.compile(r"^https?://[^\s<>]+$")
TRIPLE_RE = re.compile(r"^<([^>]+)> <([^>]+)> (.+) \.\s*$")
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.DOTALL)


class VaultError(ValueError):
    """An unsafe or non-conforming vault input."""


def _safe_root(value: str | Path, label: str) -> Path:
    root = Path(value)
    if not root.is_absolute():
        raise VaultError(f"{label} must be absolute")
    if root.is_symlink():
        raise VaultError(f"{label} must not be a symlink")
    resolved = root.resolve(strict=True)
    if not resolved.is_dir():
        raise VaultError(f"{label} must be a directory")
    return resolved


def _safe_file(path: Path, root: Path, label: str) -> Path:
    if path.is_symlink() or not path.is_file():
        raise VaultError(f"{label} must be a regular file")
    resolved = path.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise VaultError(f"{label} escapes the vault") from exc
    if resolved.is_symlink():
        raise VaultError(f"{label} escapes the vault")
    return resolved


def _load_context(root: Path) -> dict[str, str]:
    context_file = _safe_file(root / "context.jsonld", root, "root context")
    if context_file.stat().st_size > 4 * 1024 * 1024:
        raise VaultError("root context exceeds the 4 MiB safety limit")
    try:
        document = json.loads(context_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VaultError("root context is not valid JSON") from exc
    raw = document.get("@context")
    if not isinstance(raw, dict):
        raise VaultError("root context must contain an object @context")
    context: dict[str, str] = {}
    for key, value in raw.items():
        if key.startswith("@"):
            continue
        if isinstance(value, str):
            context[key] = RDF_TYPE if value == "@type" else value
        elif isinstance(value, dict) and isinstance(value.get("@id"), str):
            context[key] = value["@id"]
        else:
            raise VaultError(f"context term {key!r} is not supported")
    if "id" not in context or "type" not in context:
        raise VaultError("context must define id and type aliases")
    return context


def _frontmatter(path: Path, root: Path) -> tuple[dict[str, Any], str]:
    path = _safe_file(path, root, "note")
    body = path.read_text(encoding="utf-8")
    if len(body.encode("utf-8")) > 1024 * 1024:
        raise VaultError(f"{path.relative_to(root)} exceeds the 1 MiB safety limit")
    match = FRONTMATTER_RE.match(body)
    if not match:
        raise VaultError(f"{path.relative_to(root)} has no frontmatter")
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise VaultError(f"{path.relative_to(root)} has invalid YAML") from exc
    if not isinstance(data, dict):
        raise VaultError(f"{path.relative_to(root)} frontmatter must be a mapping")
    if not isinstance(data.get("id"), str) or not ID_RE.fullmatch(data["id"]):
        raise VaultError(f"{path.relative_to(root)} requires an absolute https id")
    if not isinstance(data.get("type"), (str, list)):
        raise VaultError(f"{path.relative_to(root)} requires type")
    return data, body[match.end():]


def _iri(value: str) -> str:
    if not ID_RE.fullmatch(value):
        raise VaultError(f"unsafe IRI: {value!r}")
    return value


def _object(value: Any, ids_by_name: dict[str, str], context: dict[str, str]) -> tuple[str, str]:
    if isinstance(value, str) and value.startswith("[[") and value.endswith("]]"):
        name = value[2:-2].split("|", 1)[0].split("#", 1)[0].strip()
        if name in context and IRI_RE.fullmatch(context[name]):
            return "iri", _iri(context[name])
        target = ids_by_name.get(Path(name).stem)
        if not target:
            raise VaultError(f"dangling Vault-LD link: {value}")
        return "iri", _iri(target)
    if isinstance(value, str):
        if value in context and ID_RE.fullmatch(context[value]):
            return "iri", _iri(context[value])
        return "literal", value
    if isinstance(value, bool):
        return "boolean", "true" if value else "false"
    if isinstance(value, (int, float)):
        return "number", json.dumps(value, ensure_ascii=False)
    raise VaultError(f"unsupported frontmatter value: {value!r}")


def _literal(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _notes(root: Path) -> list[tuple[Path, dict[str, Any], str]]:
    notes: list[tuple[Path, dict[str, Any], str]] = []
    for path in sorted(root.rglob("*.md")):
        if path.is_symlink():
            raise VaultError(f"symlinked note is not allowed: {path.relative_to(root)}")
        data, body = _frontmatter(path, root)
        notes.append((path, data, body))
    if not notes:
        raise VaultError("vault contains no typed Markdown notes")
    ids: set[str] = set()
    names: set[str] = set()
    for path, data, _ in notes:
        if data["id"] in ids:
            raise VaultError(f"duplicate subject id: {data['id']}")
        if path.stem in names:
            raise VaultError(f"duplicate note name: {path.stem}")
        ids.add(data["id"])
        names.add(path.stem)
    return notes


def export_vault(vault: str | Path, output: str | Path) -> dict[str, Any]:
    root = _safe_root(vault, "vault")
    output_path = Path(output)
    if not output_path.exists():
        output_path.mkdir(parents=True)
    out = _safe_root(output_path, "output")
    context = _load_context(root)
    notes = _notes(root)
    ids_by_name = {path.stem: data["id"] for path, data, _ in notes}
    triples: list[str] = []
    records: list[dict[str, Any]] = []
    for path, data, body in notes:
        subject = _iri(data["id"])
        triples.append(f"<{subject}> <{VLD_PATH}> {_literal(path.relative_to(root).as_posix())} .")
        for key, value in sorted(data.items()):
            if key == "id":
                continue
            predicate = context.get(key)
            if not predicate or not IRI_RE.fullmatch(predicate):
                raise VaultError(f"{path.relative_to(root)} uses unmapped term {key!r}")
            values = value if isinstance(value, list) else [value]
            for item in values:
                kind, rendered = _object(item, ids_by_name, context)
                obj = f"<{rendered}>" if kind == "iri" else rendered if kind != "literal" else _literal(rendered)
                triples.append(f"<{subject}> <{predicate}> {obj} .")
        records.append({
            "subject": subject,
            "path": path.relative_to(root).as_posix(),
            "content": "\n".join(part for part in (str(data.get("label", "")).strip(), body.strip()) if part),
            "approvalState": data.get("approvalState", "proposed"),
            "sourcePaths": [data.get("sourcePath")] if isinstance(data.get("sourcePath"), str) else [],
        })
    ttl = "\n".join(sorted(triples)) + "\n"
    (out / "data.ttl").write_text(ttl, encoding="utf-8")
    (out / "gbrain.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records), encoding="utf-8")
    manifest = {"format": "Vault-LD", "version": "0.5.0-compatible", "subjects": len(records), "triples": len(triples), "sha256": hashlib.sha256(ttl.encode()).hexdigest()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def import_turtle(data_ttl: str | Path, destination: str | Path) -> dict[str, Any]:
    ttl = Path(data_ttl)
    if ttl.is_symlink() or not ttl.is_file():
        raise VaultError("data.ttl must be a regular file")
    dest = _safe_root(destination, "destination")
    context = _load_context(dest)
    terms_by_iri = {iri: term for term, iri in context.items() if IRI_RE.fullmatch(iri)}
    subjects: dict[str, list[tuple[str, str, bool]]] = {}
    for number, line in enumerate(ttl.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        match = TRIPLE_RE.match(line)
        if not match:
            raise VaultError(f"unsupported RDF at line {number}")
        subject, predicate, raw = match.groups()
        if raw.startswith("<") and raw.endswith(">"):
            value, is_iri = raw[1:-1], True
        elif raw.startswith('"'):
            value, is_iri = json.loads(raw), False
        elif raw in {"true", "false"} or re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", raw):
            value, is_iri = json.loads(raw), False
        else:
            raise VaultError(f"unsupported RDF object at line {number}")
        subjects.setdefault(subject, []).append((predicate, value, is_iri))
    if not subjects:
        raise VaultError("data.ttl contains no triples")
    created = 0
    for subject, triples in subjects.items():
        path_value = next((value for pred, value, iri in triples if pred == VLD_PATH and not iri), None)
        if not isinstance(path_value, str) or not path_value.endswith(".md") or Path(path_value).is_absolute() or ".." in Path(path_value).parts:
            raise VaultError(f"subject {subject} has unsafe or missing vld:path")
        target = (dest / path_value).resolve()
        if os.path.commonpath((str(dest), str(target))) != str(dest):
            raise VaultError("RDF path escapes destination")
        if target.exists() and target.is_symlink():
            raise VaultError("RDF destination is a symlink")
        parent = target.parent
        while parent != dest:
            if parent.is_symlink() or parent.resolve() != parent:
                raise VaultError("RDF destination parent is a symlink")
            parent = parent.parent
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = ["---", f"id: {subject}"]
        values_by_key: dict[str, list[str]] = {}
        for predicate, value, is_iri in triples:
            if predicate == VLD_PATH:
                continue
            key = terms_by_iri.get(predicate, predicate.rsplit("#", 1)[-1].rsplit("/", 1)[-1])
            if is_iri:
                rendered = f"[[{terms_by_iri[value]}]]" if value in terms_by_iri else f"[[{Path(value).stem}]]"
            else:
                rendered = value
            values_by_key.setdefault(key, []).append(rendered)
        for key, values in values_by_key.items():
            rendered_values = [json.dumps(value, ensure_ascii=False) for value in values]
            lines.append(f"{key}: {rendered_values[0] if len(rendered_values) == 1 else '[' + ', '.join(rendered_values) + ']'}")
        lines.extend(["---", "", f"# Imported {Path(path_value).stem}", ""])
        target.write_text("\n".join(lines), encoding="utf-8")
        created += 1
    return {"subjects": created}


def gbrain_contract(vault: str | Path, namespace: str, output: str | Path) -> dict[str, Any]:
    """Emit the namespace/approval-filtered contract consumed by Node GBrain."""
    if not namespace or any(char.isspace() for char in namespace):
        raise VaultError("GBrain namespace must be a non-empty single token")
    target = Path(output)
    if target.exists() and target.is_symlink():
        raise VaultError("GBrain output must not be a symlink")
    with tempfile.TemporaryDirectory(prefix="shinrai-vault-export-") as directory:
        export_vault(vault, directory)
        records = [json.loads(line) for line in (Path(directory) / "gbrain.jsonl").read_text(encoding="utf-8").splitlines()]
    projected = []
    for record in records:
        approval = record.get("approvalState", "proposed")
        projected.append({
            "document_id": f"vault:{hashlib.sha256(record['subject'].encode()).hexdigest()[:24]}",
            "namespace": namespace,
            "content": record["content"],
            "metadata": {
                "subject": record["subject"],
                "source_paths": record["sourcePaths"],
                "approval_state": approval,
                "trust": "approved" if approval == "approved" else "candidate",
                "cad_eligible": approval == "approved",
            },
        })
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in projected), encoding="utf-8")
    return {"namespace": namespace, "records": len(projected), "approved": sum(item["metadata"]["cad_eligible"] for item in projected)}


def _main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("vault")
    export.add_argument("output")
    ingest = sub.add_parser("import")
    ingest.add_argument("data_ttl")
    ingest.add_argument("destination")
    graph = sub.add_parser("gbrain")
    graph.add_argument("vault")
    graph.add_argument("namespace")
    graph.add_argument("output")
    args = parser.parse_args()
    try:
        if args.command == "export":
            result = export_vault(args.vault, args.output)
        elif args.command == "import":
            result = import_turtle(args.data_ttl, args.destination)
        else:
            result = gbrain_contract(args.vault, args.namespace, args.output)
    except (OSError, VaultError, yaml.YAMLError) as exc:
        print(f"shinrai-knowledge-vault: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
