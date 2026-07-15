"""On-prem OvisOCR2 document parser for SHINRAI.

The service intentionally exposes the existing /v1/parse contract so Core
ingest can retain deterministic layout evidence while replacing only the
structured-Markdown enrichment lane. OCR output is advisory and always marked
as requiring human review before manufacturing geometry is approved.
"""
from __future__ import annotations

import logging
import os
import threading

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image

from adapter import MAX_PIXELS, MIN_PIXELS, decoded_pages, page_markdown

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("shinrai-ovis-ocr")

MODEL_DIR = os.environ.get("OVIS_OCR_MODEL_DIR", "/models/ovis-ocr2")
MODEL_ID = os.environ.get("OVIS_OCR_MODEL_ID", "ATH-MaaS/OvisOCR2")
GPU_MEMORY_UTILIZATION = float(os.environ.get("OVIS_OCR_GPU_MEMORY_UTILIZATION", "0.12"))
MAX_UPLOAD_BYTES = int(os.environ.get("OVIS_OCR_MAX_UPLOAD_BYTES", str(64 * 1024 * 1024)))
MAX_TOKENS = int(os.environ.get("OVIS_OCR_MAX_TOKENS", "16384"))

_engine = None
_sampling_params = None
_prompt = None
_load_lock = threading.Lock()
_infer_lock = threading.Lock()


def _load() -> None:
    global _engine, _sampling_params, _prompt
    if _engine is not None:
        return
    with _load_lock:
        if _engine is not None:
            return
        from vllm import LLM, SamplingParams

        logger.info("loading OvisOCR2 from %s", MODEL_DIR)
        _engine = LLM(
            model=MODEL_DIR,
            tensor_parallel_size=1,
            gpu_memory_utilization=GPU_MEMORY_UTILIZATION,
            trust_remote_code=True,
            gdn_prefill_backend="triton",
            max_model_len=MAX_TOKENS,
            limit_mm_per_prompt={"image": 1},
        )
        instruction = (
            "\nExtract all readable content from the image in natural human reading order and "
            "output the result as a single Markdown document. For charts or images, represent "
            'them using an HTML image tag: <img src="images/bbox_{left}_{top}_{right}_{bottom}.jpg" />, '
            "where coordinates are scaled to [0, 1000). Format formulas as LaTeX and tables as "
            "HTML. Preserve the original text without translation or paraphrasing."
        )
        _prompt = _engine.get_tokenizer().apply_chat_template(
            [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": instruction}]}],
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        _sampling_params = SamplingParams(max_tokens=MAX_TOKENS, temperature=0)
        logger.info("OvisOCR2 ready (gpu_memory_utilization=%.2f)", GPU_MEMORY_UTILIZATION)


def _parse_pages(images: list[Image.Image]) -> list[str]:
    _load()
    requests = [
        {
            "prompt": _prompt,
            "multi_modal_data": {"image": image},
            "mm_processor_kwargs": {
                "images_kwargs": {"min_pixels": MIN_PIXELS, "max_pixels": MAX_PIXELS}
            },
        }
        for image in images
    ]
    with _infer_lock:
        outputs = _engine.generate(requests, _sampling_params, use_tqdm=False)
    return [output.outputs[0].text for output in outputs]


def parse_document(data: bytes, filename: str) -> tuple[str, int]:
    with decoded_pages(data, filename) as pages:
        parsed = _parse_pages(pages)
        return page_markdown(parsed), len(pages)


app = FastAPI(title="shinrai-ovis-ocr", version="1.0.0")


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "healthy",
        "model": MODEL_ID,
        "model_loaded": _engine is not None,
        "human_review_required": True,
    }


@app.post("/v1/parse")
async def parse(file: UploadFile = File(...)) -> dict[str, object]:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="file too large")
    try:
        markdown, pages = await run_in_threadpool(parse_document, data, file.filename or "upload.bin")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        logger.exception("parse failed")
        raise HTTPException(status_code=500, detail="parse failed") from error
    return {
        "markdown": markdown,
        "pages": pages,
        "model": MODEL_ID,
        "human_review_required": True,
    }
