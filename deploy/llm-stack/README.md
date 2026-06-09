# Campus LLM stack — bring-up + verification
1. `cp .env.example .env` → pull fresh `ghcr.io/ggml-org/llama.cpp:server-cuda`, pin the digest in `.env`,
   record it in `.ws-image-digests.txt`.
2. `docker network inspect llm-stack-net || docker network create llm-stack-net`
3. `docker compose --env-file .env up -d llm-genius llm-multimodal embed rerank`
4. VERIFY (synthesis §2.4): (a) boot log → confirm GGUF KV geometry vs the ledger; (b) `curl 127.0.0.1:8003/health`
   ×4 services; (c) JA quality spot-check under q8_0 KV (rollback = f16 KV, +~3GB, still fits);
   (d) multi-turn soak (if illegal-memory-access on SWA checkpoints: first `-ctxcp 0`, then newer build);
   (e) `nvidia-smi` ledger ≤43.5GB. NEVER add `--swa-full`.
5. Contracts: embed = `POST /v1/embeddings {input}` (1024-d) · rerank = `POST /v1/rerank {query,documents,top_n}`
   · genius/multimodal = OpenAI chat at `/v1/chat/completions` (tools via --jinja).

## Bring-up record — 2026-06-10
- Digest: `ghcr.io/ggml-org/llama.cpp@sha256:1c4ff61ab157cdaee20dcae39860394384e5e9703c8848a33d2e40d68b6df0fa`
- All 4 GGUF sizes byte-exact vs the §2.3 manifest. 4/4 healthy. Idle vRAM 27.7/48GB (worst-case ledger 43.5).
- JA spot-check PASS (clean APPI answer, finish=stop, CoT in reasoning_content, budget cap working).
- embed: 1024-d ✓ · rerank: raw-logit scores, correct ordering (NOTE: /v1/rerank returns LOGITS not
  sigmoid probabilities — BE clients rank by score, never threshold on 0..1).
- Models archived: rsync /mnt/d/models → /mnt/e/ai/models-archive/2026-06/.
- WS checkout doctrine amendment: git clones live on ext4 (/home/dev/projects/ — physically on D: via the
  vhdx); /mnt/d (drvfs) rejects git chmod. Deploy = git pull in /home/dev/projects/shinrai-ws.
