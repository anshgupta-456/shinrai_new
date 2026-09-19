"""Content-addressed cache — §7A.3. A killed run resumes from here."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def cache_key(
    content_hash: str,
    treatment_id: str,
    engine_id: str,
    model_version: str,
    table_versions: str,
) -> str:
    blob = json.dumps(
        [content_hash, treatment_id, engine_id, model_version, table_versions],
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ResultCache:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def key(
        self,
        content_hash: str,
        treatment_id: str,
        engine_id: str,
        model_version: str,
        table_versions: str,
    ) -> str:
        return cache_key(content_hash, treatment_id, engine_id, model_version, table_versions)

    def get(self, key: str) -> Any | None:
        try:
            return json.loads((self.root / f"{key}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def put(self, key: str, value: Any) -> None:
        path = self.root / f"{key}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
        tmp.replace(path)
