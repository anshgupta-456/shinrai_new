# OvisOCR2 0.9B document parser. Weights are mounted read-only; runtime is offline.
FROM vllm/vllm-openai:v0.22.1

ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
WORKDIR /app
COPY requirements.txt ./
RUN python3 -m pip install --no-cache-dir -r requirements.txt
COPY adapter.py server.py ./

EXPOSE 9010
ENTRYPOINT []
CMD ["python3", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "9010"]
