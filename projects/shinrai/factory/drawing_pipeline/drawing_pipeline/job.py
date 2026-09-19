"""One drawing in, the §11.7 tree on disk. CLI and sidecar share this.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

_DOCKER_HOST = "host.docker.internal"
_PADDLE_ENVS = ("FACTORY_DIRECT_OCR_URL", "SHINRAI_OCR_URL")
_UOCR_ENVS = ("FACTORY_UNLIMITED_OCR_URL", "SHINRAI_UNLIMITED_OCR_URL")
_VISION_ENVS = (
    "FACTORY_INTERPRET_URL",
    "SHINRAI_FACTORY_VISION_URL",
    "FACTORY_QWEN9B_VL_URL",
    "FACTORY_QA_URL",
)


def run_file(source, out_dir, **kw):
    from drawing_pipeline.pipeline import run

    src = Path(source)
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    _keep_source(src, dest)
    return run(
        str(kw.get("document_id") or src.stem),
        source=src,
        out_dir=dest,
        pages=tuple(kw.get("pages") or ()),
        readers=kw.get("readers"),
        paddle_url=_reach(_url(kw, "paddle_url", *_PADDLE_ENVS)),
        uocr_url=_reach(_url(kw, "uocr_url", *_UOCR_ENVS)),
        interpret_url=_reach(_url(kw, "interpret_url", *_VISION_ENVS)),
        plugin=kw.get("plugin") or os.environ.get("FACTORY_INTERPRET_PLUGIN") or "qwen",
        ask=kw.get("ask"),
        assignment=kw.get("assignment"),
    )


def _url(kw, key, *envs):
    if key in kw:
        return kw.get(key) or ""
    return next((os.environ.get(name) or "" for name in envs if os.environ.get(name)), "")


def _reach(url):
    raw = url or ""
    return {True: lambda: raw, False: lambda: raw.replace(_DOCKER_HOST, "127.0.0.1")}[Path("/.dockerenv").exists()]()


def _keep_source(src, dest):
    present = src.exists()
    return {True: lambda: shutil.copy2(src, dest / f"source{src.suffix.lower() or '.bin'}"), False: lambda: None}[present]()
