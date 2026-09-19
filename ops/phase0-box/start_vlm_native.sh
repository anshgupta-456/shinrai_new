#!/usr/bin/env bash
set -u
BIN=~/temp_data/llama.cpp/build/bin/llama-server
export LD_LIBRARY_PATH=$HOME/temp_data/llama.cpp/build/bin:$HOME/cuda-12.0/lib64:${LD_LIBRARY_PATH:-}
export CUDA_VISIBLE_DEVICES=GPU-3b7cea0c-23bc-131e-7377-5ad936d80bdf
pkill -f "llama-server.*--port 8009" 2>/dev/null || true; sleep 1
nohup "$BIN" -m ~/temp_data/models/qwen35-9b/Qwen3.5-9B-Q4_K_M.gguf --mmproj ~/temp_data/models/qwen35-9b/mmproj-F16.gguf \
  --alias qwen35-9b-vision --chat-template-kwargs "{\"enable_thinking\":false}" \
  -ngl 999 -fa on -c 32768 -np 1 --jinja --reasoning-format deepseek --reasoning-budget 0 \
  -t 6 --host 0.0.0.0 --port 8009 > ~/temp_data/logs/qwen9b-8009.log 2>&1 &
echo "pid $!"
for i in $(seq 1 120); do curl -fsS --max-time 2 http://127.0.0.1:8009/v1/models >/dev/null 2>&1 && { echo "HEALTHY after ${i}x3s"; break; }; sleep 3; done
grep -iE "ggml_cuda_init|no usable GPU|offloaded|CUDA0|error" ~/temp_data/logs/qwen9b-8009.log | head -6
