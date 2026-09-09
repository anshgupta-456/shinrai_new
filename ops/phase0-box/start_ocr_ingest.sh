#!/usr/bin/env bash
set -u
SRC=~/temp_data/src/projects/shinrai/ingest
cd $SRC/ocr-server
export SHINRAI_OCR_LANGS=japan,en SHINRAI_OCR_WARMUP=japan SHINRAI_OCR_DET_LIMIT=2880 SHINRAI_OCR_USE_ANGLE_CLS=0 FLAGS_use_mkldnn=0 CUDA_VISIBLE_DEVICES=
nohup .venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8829 > ~/temp_data/logs/paddle-ocr-8829.log 2>&1 &
echo "ocr pid $!"
for i in $(seq 1 150); do curl -sf http://127.0.0.1:8829/health >/dev/null && { echo "OCR READY after ${i}x2s"; curl -s http://127.0.0.1:8829/health; echo; break; }; sleep 2; done
cd $SRC
export SHINRAI_OCR_URL=http://127.0.0.1:8829/ocr SHINRAI_OCR_LANGUAGE=auto HF_HUB_OFFLINE=1
nohup .venv/bin/python -m uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209 > ~/temp_data/logs/ingest-8209.log 2>&1 &
echo "ingest pid $!"
for i in $(seq 1 60); do curl -sf http://127.0.0.1:8209/health >/dev/null && { echo "INGEST READY after ${i}x2s"; curl -s http://127.0.0.1:8209/health; echo; exit 0; }; sleep 2; done
echo "INGEST NOT UP"; tail -20 ~/temp_data/logs/ingest-8209.log
