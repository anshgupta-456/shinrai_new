"""factory_ir adapter — internal golden SketchIR corpus (image ⇄ IR per stem).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Reads the in-repo ``eval/corpus/handwritten-sketch`` layout (and any corpus of the
same shape via ``FACTORY_EVAL_CORPUS``):

    <root>/ir/<stem>.json        golden SketchIR (units/entities/features/ops/dimensions)
    <root>/images/<stem>.png     the drawing image

This is the labeled ``sketchir`` corpus that feeds the Vision → EUD facet + P/R/F1
metrics — the exact data ``eud_accuracy.py`` / ``factory_bench.py`` scored, now
behind the common interface.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from ..base import Dataset, DatasetUnavailable, Sample, guess_language, infer_tier_from_ir
from ..registry import register

_IMAGE_EXTS = (".png", ".jpg", ".jpeg")


@register("factory_ir")
class FactoryIRDataset(Dataset):
    golden_kind = "sketchir"

    @property
    def _ir_dir(self) -> Path:
        return self.root / str(self.entry.get("golden_subdir", "ir"))

    @property
    def _img_dir(self) -> Path:
        return self.root / str(self.entry.get("images_subdir", "images"))

    def check_available(self) -> None:
        if not self._ir_dir.is_dir():
            raise DatasetUnavailable(self.key, f"golden dir missing: {self._ir_dir}")
        if not any(self._ir_dir.glob("*.json")):
            raise DatasetUnavailable(self.key, f"no golden *.json under {self._ir_dir}")

    def image_location(self) -> str:
        return str(self._img_dir)

    def _find_image(self, stem: str) -> Path | None:
        for ext in _IMAGE_EXTS:
            p = self._img_dir / f"{stem}{ext}"
            if p.is_file():
                return p
        return None

    def _load(self) -> Iterator[Sample]:
        for gpath in sorted(self._ir_dir.glob("*.json")):
            stem = gpath.stem
            try:
                golden = json.loads(gpath.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            img = self._find_image(stem)
            lang = self.language or ("ja" if stem.startswith("ja") else guess_language(json.dumps(golden, ensure_ascii=False)))
            yield Sample(
                sample_id=stem,
                dataset=self.name,
                images=[img] if img else [],
                source=img,
                golden=golden,
                tier=infer_tier_from_ir(golden),
                language=lang,
                metadata={
                    "golden_path": str(gpath),
                    "image_path": str(img) if img else None,
                    "has_image": img is not None,
                },
            )
