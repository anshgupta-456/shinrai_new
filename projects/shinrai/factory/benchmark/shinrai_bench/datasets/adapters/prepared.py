"""prepared adapter — the normalized on-disk layout every PUBLIC dataset downloads into.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

``scripts/download_datasets.py`` converts each HuggingFace/public corpus into ONE
shape, so a single adapter serves DocLayNet, CORD, and future sets — and the only
code that must know a source dataset's raw schema is its downloader (which runs on
the WS with the ``datasets`` extra), not the adapter:

    <root>/dataset.json     { "name","golden_kind","language","source","license","count" }
    <root>/golden.jsonl     one row/sample: { "sample_id","image","golden","tier"?,"language"?,"metadata"? }
    <root>/images/<image>   the referenced page/drawing images

Because the adapter reads THIS format (not HF internals), it is unit-testable with a
tiny fixture, and ``golden_kind`` (layout_boxes / kv / …) drives which metric scores it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from ..base import Dataset, DatasetUnavailable, Sample
from ..registry import register


@register("prepared")
class PreparedDataset(Dataset):
    golden_kind = "none"   # overridden per-instance from dataset.json / config entry

    def _meta_path(self) -> Path:
        return self.root / "dataset.json"

    def _golden_path(self) -> Path:
        return self.root / "golden.jsonl"

    def check_available(self) -> None:
        if not self._golden_path().is_file():
            raise DatasetUnavailable(
                self.key,
                f"not prepared: {self._golden_path()} missing — run "
                f"`python scripts/download_datasets.py --only {self.key}` (needs the 'datasets' extra)",
            )
        # golden_kind: prefer dataset.json, else the config entry, else 'none'
        kind = self.entry.get("golden_kind")
        if self._meta_path().is_file():
            try:
                meta = json.loads(self._meta_path().read_text(encoding="utf-8"))
                kind = meta.get("golden_kind", kind)
                self.language = self.language or meta.get("language")
            except (json.JSONDecodeError, OSError):
                pass
        if kind:
            self.golden_kind = str(kind)

    def image_location(self) -> str:
        return str(self.root / "images")

    def _load(self) -> Iterator[Sample]:
        img_dir = self.root / "images"
        for line in self._golden_path().read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            image = rec.get("image")
            img_path = (img_dir / image) if image else None
            yield Sample(
                sample_id=str(rec.get("sample_id")),
                dataset=self.name,
                images=[img_path] if (img_path and img_path.is_file()) else [],
                source=img_path,
                golden=rec.get("golden"),
                tier=rec.get("tier"),
                language=rec.get("language") or self.language,
                metadata=rec.get("metadata") or {},
            )
