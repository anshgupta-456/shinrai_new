# Shinrai Models — bring-up and verification

The production alias is one immutable Gemma 4 26B-A4B text+vision artifact.
Corporate, Education, Factory, the primary, and admitted read-only reviewers all
use the same artifact digest. The 12B, E4B, and E2B files are evaluation-only.
Meeting audio remains CPU ASR → transcript → `shinrai-genius` minutes.

1. Copy `.env.example` to `.env`, pin a CUDA `llama.cpp` image by digest, and
   record both its image digest and source revision in `.ws-image-digests.txt`.
2. `docker network inspect llm-stack-net || docker network create llm-stack-net`
3. Run `ops/ws-model-registry-verify.sh all` once for release acceptance. It
   verifies all eight Gemma GGUF artifacts plus both retrieval artifacts.
   Production startup repeats `runtime` verification for the exact four files
   it will open and fails closed on any byte-size or SHA-256 drift.
4. Run `ops/ws-llm-switch.sh product`; it delegates to the exclusive GPU
   controller and cannot start parallel model peers.
5. Verify the boot command and logs: twenty concurrent 32768-token slots, Turbo4 K/V, the
   digest-pinned official Jinja file, `--image-max-tokens 1120`, offline/no UI,
   normal sampling at temperature 1.0 / top-p 0.95 / top-k 64, and no
   `--swa-full`. RTX 6000 Ada uses llama.cpp flash attention; do not call
   it Hopper FA4.
6. Pass text, EN/JA multi-turn, structured tool-call, detailed vision/OCR,
   1024-dimensional embedding, rerank-order, and VRAM soak checks.
7. Contracts: embed = `POST /v1/embeddings {input}` (1024-d) · rerank = `POST /v1/rerank {query,documents,top_n}`
   · genius/multimodal = OpenAI chat at `/v1/chat/completions` (tools via --jinja).

Runtime attestation uses schema v2. The signer accepts only the canonical
production llama-server token vector, binds the current container ID, immutable
image ID, start time, artifact, and serving configuration, and publishes a
15-minute signed validity window. It deletes the prior attestation/environment
pair before verification, so a failed refresh cannot fall back to stale proof.
The Ed25519 private key is isolated under the private `0700` subtree. Edition
proxies mount only the separate public directory, pin its `0444` public key at
boot, and hot-reload the atomically replaced `0444` statement on every request.
The root-owned ten-minute system timer runs the refresh as `dev` with only the
attestation root writable; it may inspect but never mutate Docker runtime state.

## 2026-07-17 qualified compatibility contract

- The refreshed 26B GGUF is quarantined because both tested llama runtimes
  abort at tokenizer loading. Production remains on the last qualified official
  revision and uses the refreshed official chat template as a separately pinned
  file.
- Weight-file SHA-256: `4c856523d61d77922dbc0b26753a6bf6208e5d69d80db0c04dcd776832d054c5`.
- Projector SHA-256: `d8e2de16e17515d9061b23c9a002715f996f9e0c87b93a9354264611bfab9239`.
- Chat-template SHA-256:
  `ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4`.
- Runtime is the exact local TurboQuant image ID
  `sha256:b7d403de5a2ca19c2d760386f1def391bb24c98f729cfdc4f9e23419efe7b5a3`,
  twenty concurrent 32768-token slots (`-c 32768 -np 20 --cont-batching`;
  655360 aggregate), and Turbo4 K/V cache on RTX 6000 Ada.
- Default visual budget remains 280 tokens; the server permits 1120 for
  high-detail OCR/drawings. Request policy chooses the lower budget when enough.
- Normal product turns use the official temperature 1.0, top-p 0.95, and
  top-k 64 defaults; deterministic release probes override temperature only.
- The attested Shinrai artifact digest is
  `sha256:317f480f04bd37917d52310e71ae216a4ee241823612b5835fc8bf8024f3a000`.

## Historical bring-up record — 2026-06-10
- Digest: `ghcr.io/ggml-org/llama.cpp@sha256:1c4ff61ab157cdaee20dcae39860394384e5e9703c8848a33d2e40d68b6df0fa`
- All 4 GGUF sizes byte-exact vs the §2.3 manifest. 4/4 healthy. Idle vRAM 27.7/48GB (worst-case ledger 43.5).
- JA spot-check PASS (clean APPI answer, finish=stop, CoT in reasoning_content, budget cap working).
- embed: 1024-d ✓ · rerank: raw-logit scores, correct ordering (NOTE: /v1/rerank returns LOGITS not
  sigmoid probabilities — BE clients rank by score, never threshold on 0..1).
- Models archived: rsync /mnt/d/models → /mnt/e/ai/models-archive/2026-06/.
- WS checkout doctrine amendment: git clones live on ext4 (/home/dev/projects/ — physically on D: via the
  vhdx); /mnt/d (drvfs) rejects git chmod. Deploy = git pull in /home/dev/projects/shinrai-ws.

## Historical single-Genius measurement — 2026-06-10
- Doctrine: dropped the 12B tier; the 26B-A4B QAT + its mmproj is the SOLE multimodal brain.
- Config: `-c 262144 -np 2 --kv-unified --reasoning-budget -1` → each conversation gets the FULL 256K
  model-max context (n_ctx_train=262144 verified), 2 concurrent heavy sessions, UNLIMITED thinking.
- **Measured full stack (genius 256K×2 + embed + rerank, ASR on CPU): 26.3 GB / 48 GB — 22 GB headroom.**
  (--kv-unified shares the iSWA KV across slots → far cheaper than the standalone 41.8 GB worst-case.)
- VERIFIED live: TEXT = clean rich JA (APPI 第28条, finish=stop, 3250-char reasoning then content — no empty-loop);
  VISION = 26B mmproj read red/green/blue bands correctly. embed 1024-d, rerank ordering correct.
- TRUST LAW holds: the VLM never draws bboxes — deterministic extractors own coordinates; the 26B reads/verifies.
