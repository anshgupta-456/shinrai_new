# SHINRAI Unlimited-OCR MCP (:9010) — GPU doc-processing for ALL 3 products.
# Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
#
# baidu/Unlimited-OCR = 3B MoE R-SWA long-doc parser (MIT). Weights are MOUNTED
# read-only at /models/unlimited-ocr (downloaded once to the WS D: drive) — the
# image ships only the runtime, so no 6GB layer + zero runtime egress.
#
# CUDA 12.9 runtime base to match the model card's tested stack; the RTX 6000 Ada
# (sm_89) runs the model on eager/SDPA attention (no flash-attn / fa3 needed).
FROM nvidia/cuda:12.9.0-cudnn-runtime-ubuntu24.04

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.12 python3-pip python3.12-venv libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# torch/torchvision from the CUDA 12.9 wheel index (README-pinned versions).
RUN python3 -m pip install --no-cache-dir --break-system-packages \
        --index-url https://download.pytorch.org/whl/cu129 \
        torch==2.10.0 torchvision==0.25.0
COPY requirements.txt ./
RUN python3 -m pip install --no-cache-dir --break-system-packages -r requirements.txt

COPY server.py grounding.py overlay.py ./

EXPOSE 9010
CMD ["python3", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "9010"]
