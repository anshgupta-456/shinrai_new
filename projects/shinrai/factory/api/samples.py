"""FACTORY demo samples — verified entries from the handwritten-sketch eval corpus.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir

SAMPLE_ID_RE = re.compile(r"^[a-z0-9_]+$")
DEFAULT_SAMPLE_ID = "ja_plate_t10"


@dataclass(frozen=True)
class FactorySample:
    id: str
    title_en: str
    title_ja: str
    ocr_labels: tuple[str, ...]
    ir_path: Path
    image_path: Path


def _samples_root() -> Path:
    return Path(
        __import__("os").environ.get(
            "FACTORY_SAMPLES_DIR",
            str(Path(__file__).resolve().parent.parent / "eval" / "corpus" / "handwritten-sketch"),
        )
    )


def _title_for(sample_id: str, labels: list[str]) -> tuple[str, str]:
    if labels:
        joined = ", ".join(labels[:4])
        return joined, joined
    readable = sample_id.replace("_", " ")
    return readable, readable


def _load_verified_samples() -> list[FactorySample]:
    root = _samples_root()
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return []

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    out: list[FactorySample] = []
    for entry in manifest.get("samples") or []:
        sample_id = str(entry.get("id") or "").strip()
        if not SAMPLE_ID_RE.match(sample_id):
            continue
        ir_path = root / str(entry.get("ir") or "")
        image_path = root / str(entry.get("image") or "")
        if not ir_path.is_file() or not image_path.is_file():
            continue
        try:
            ir_dict = json.loads(ir_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        parsed = parse_sketch_ir(ir_dict)
        if not parsed.ok or parsed.ir is None:
            continue
        if len(emit_openscad(parsed.ir)) < 20:
            continue
        labels = [str(x) for x in (entry.get("ocr_labels") or []) if str(x).strip()]
        title_en, title_ja = _title_for(sample_id, labels)
        out.append(
            FactorySample(
                id=sample_id,
                title_en=title_en,
                title_ja=title_ja,
                ocr_labels=tuple(labels),
                ir_path=ir_path,
                image_path=image_path,
            )
        )
    out.sort(key=lambda s: s.id)
    return out


_VERIFIED: list[FactorySample] | None = None


def verified_samples() -> list[FactorySample]:
    global _VERIFIED
    if _VERIFIED is None:
        _VERIFIED = _load_verified_samples()
    return _VERIFIED


def get_sample(sample_id: str) -> FactorySample:
    if not SAMPLE_ID_RE.match(sample_id):
        raise KeyError(sample_id)
    for sample in verified_samples():
        if sample.id == sample_id:
            return sample
    raise KeyError(sample_id)


def default_sample_id() -> str:
    ids = {s.id for s in verified_samples()}
    preferred = __import__("os").environ.get("FACTORY_DEFAULT_SAMPLE_ID", DEFAULT_SAMPLE_ID)
    if preferred in ids:
        return preferred
    return next(iter(sorted(ids)), DEFAULT_SAMPLE_ID)


def list_samples_payload() -> dict[str, Any]:
    samples = verified_samples()
    default_id = default_sample_id() if samples else ""
    return {
        "corpus": "factory-handwritten-sketch",
        "default_id": default_id,
        "sample_count": len(samples),
        "samples": [
            {
                "id": s.id,
                "title_en": s.title_en,
                "title_ja": s.title_ja,
                "ocr_labels": list(s.ocr_labels),
            }
            for s in samples
        ],
    }


def load_sample_ir(sample_id: str) -> dict[str, Any]:
    sample = get_sample(sample_id)
    ir_dict = json.loads(sample.ir_path.read_text(encoding="utf-8"))
    meta = ir_dict.setdefault("metadata", {})
    if isinstance(meta, dict):
        meta["sample_id"] = sample.id
        meta["sample_corpus"] = "factory-handwritten-sketch"
        meta["sample_source_fixture"] = str(sample.ir_path.name)
    return ir_dict


def stage_sample_source(job_dir: Path, sample_id: str) -> str:
    sample = get_sample(sample_id)
    dest = job_dir / sample.image_path.name
    shutil.copy2(sample.image_path, dest)
    return dest.name
