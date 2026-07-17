"""ai_test_manifest adapter — customer PDF tiers via manifest.json.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Reads the ``manifest.json`` produced by ``eval/build_ai_test_manifest.py``:

    { "samples": [ {"id","tier","path","filename","pages","bytes",
                    "expected_geometry"?, "expected_family"?}, ... ] }

These are full-document customer drawings (簡単/普通/複雑). ``source`` is the PDF —
the vision stage renders pages at runtime, so ``images`` is empty here. When the
manifest carries ``expected_*`` fields they become the golden for the honesty /
outcome metrics; otherwise the sample is unlabeled (still run for ready-rate).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from ..base import Dataset, DatasetUnavailable, Sample
from ..registry import register


@register("ai_test_manifest")
class AiTestManifestDataset(Dataset):
    golden_kind = "expected_geometry"

    @property
    def _manifest_path(self) -> Path:
        return self.root / str(self.entry.get("manifest", "manifest.json"))

    def check_available(self) -> None:
        if not self.root.exists():
            raise DatasetUnavailable(self.key, f"dataset root not found: {self.root} "
                                     "(set $FACTORY_AI_TEST_DATASET)")
        if not self._manifest_path.is_file():
            raise DatasetUnavailable(self.key, f"manifest missing: {self._manifest_path} "
                                     "(run eval/build_ai_test_manifest.py)")

    def image_location(self) -> str:
        return f"per-sample PDF under {self.root} (rendered at runtime)"

    def _load(self) -> Iterator[Sample]:
        manifest = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        for s in manifest.get("samples") or []:
            rel = s.get("path") or ""
            pdf = self.root / rel if rel else None
            if pdf is None or not pdf.is_file():
                # fall back to <tier>/<filename> the way run_ai_test_eval does
                alt = self.root / str(s.get("tier", "")) / str(s.get("filename", ""))
                pdf = alt if alt.is_file() else pdf
            golden = None
            expected = {k: s[k] for k in ("expected_geometry", "expected_family") if k in s}
            if expected:
                golden = expected
            yield Sample(
                sample_id=str(s.get("id")),
                dataset=self.name,
                images=[],
                source=pdf,
                golden=golden,
                tier=s.get("tier"),
                language=self.language or "ja",
                metadata={
                    "filename": s.get("filename"),
                    "pages": s.get("pages"),
                    "bytes": s.get("bytes"),
                    "pdf_path": str(pdf) if pdf else None,
                    "pdf_present": bool(pdf and pdf.is_file()),
                },
            )
