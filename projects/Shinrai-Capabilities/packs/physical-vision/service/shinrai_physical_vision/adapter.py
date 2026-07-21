from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from .contracts import ContractError, bounded_result
from .sources import VerifiedSource

SYSTEM_PROMPT = """You are a read-only Shinrai Physical Vision reviewer. Inspect only the attached evidence.
Return one JSON object with exactly observations, uncertainties, and abstentions. Never propose or execute CAD writes,
approvals, exports, releases, machine/robot controls, manufacturing parameters, or external actions. Evidence regions
use normalized x,y,width,height. State uncertainty and abstain when geometry, text, handwriting, or scale is ambiguous."""


def parse_model_payload(text: str) -> dict[str, Any]:
    """Canonicalize one harmless wrapper while keeping the tool schema strict."""
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ContractError("model did not return the required JSON object") from exc
    observation_keys = {"category", "statement", "source_path", "confidence", "evidence_regions"}
    if isinstance(payload, list):
        if payload and all(isinstance(item, dict) and set(item) == observation_keys for item in payload):
            payload = {"observations": payload, "uncertainties": [], "abstentions": []}
        elif len(payload) == 1 and isinstance(payload[0], dict):
            payload = payload[0]
    if isinstance(payload, dict) and set(payload) == observation_keys:
        payload = {"observations": [payload], "uncertainties": [], "abstentions": []}
    return bounded_result(payload)


class Cosmos3EdgeAdapter:
    def __init__(self, model_path: Path, max_new_tokens: int = 2048) -> None:
        self.model_path = model_path
        self.max_new_tokens = max_new_tokens
        self._processor: Any = None
        self._model: Any = None

    def load(self) -> None:
        if self._model is not None:
            return
        try:
            import torch
            from PIL import Image
            from transformers import AutoProcessor, Cosmos3EdgeForConditionalGeneration
        except ImportError as exc:
            raise RuntimeError("pinned Cosmos3 Edge runtime dependencies are unavailable") from exc
        if not torch.cuda.is_available():
            raise RuntimeError("Cosmos3 Edge evaluation requires a CUDA GPU")
        self._image_class = Image
        self._processor = AutoProcessor.from_pretrained(self.model_path, local_files_only=True, trust_remote_code=False)
        self._model = Cosmos3EdgeForConditionalGeneration.from_pretrained(
            self.model_path,
            local_files_only=True,
            trust_remote_code=False,
            torch_dtype=torch.bfloat16,
            device_map="auto",
        ).eval()

    def inspect(self, question: str, sources: tuple[VerifiedSource, ...]) -> dict[str, Any]:
        self.load()
        content: list[dict[str, Any]] = []
        images = []
        for source in sources:
            image = self._image_class.open(io.BytesIO(source.content)).convert("RGB")
            images.append(image)
            content.append({"type": "image", "image": image})
            content.append({"type": "text", "text": f"Source path: {source.ref.path}; sha256: {source.ref.sha256}"})
        content.append({"type": "text", "text": question})
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]
        inputs = self._processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt",
            enable_thinking=False,
        )
        inputs = {key: value.to(self._model.device) if hasattr(value, "to") else value for key, value in inputs.items()}
        output = self._model.generate(**inputs, do_sample=False, max_new_tokens=self.max_new_tokens)
        prompt_length = inputs["input_ids"].shape[-1]
        text = self._processor.decode(
            output[0][prompt_length:],
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        ).strip()
        return parse_model_payload(text)
