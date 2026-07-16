# Shinrai Models — Gemma 4 refresh (2026-07-15)

## Qualification correction — 2026-07-16

The current upstream 26B GGUF metadata revision (`17e6bd…`) is stored under
`/mnt/d/models/gemma-4/unqualified/26b-a4b-current-2026-07-15-llama-tokenizer-incompatible`.
It aborts in both the pinned upstream llama.cpp server and the WS TurboQuant
runtime at the tokenizer-vocabulary loader, before GPU inference. It is not
selectable.

The active `shinrai-genius` is the last qualified upstream predecessor
(`4c856…`, revision `21bfe2a…`) at
`/mnt/d/models/gemma-4/qualified/26b-a4b-compatible-2026-07-14`. It restores
the proven TurboQuant 26B experience while the current artifact waits for an
upstream-compatible runtime. The exclusive controller fails closed for any
unqualified model.

## Production decision

`shinrai-genius` is the official Gemma 4 26B-A4B Q4 GGUF plus its projector.
It is the only production chat/tool/vision identity for Corporate, Education,
Factory, the primary agent, and admitted read-only reviewers. The 12B, E4B,
and E2B artifacts remain cold evaluation assets and must not silently answer a
request attested as `shinrai-genius`.

Meeting remains CPU ASR → diarized transcript → 26B minutes. The official 26B
capability is text and image, not audio; audio experiments may use the 12B/E4B
only after a separate evaluation and contract change.

## Verified release facts

- The official [26B GGUF metadata commit](https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/commit/61d3e51ce1fb5bce39ad3e2143b213c501d49c43)
  refreshed the embedded chat template/tool-loop metadata. It changed the GGUF
  file hash, so the previous Shinrai artifact contract is invalid even though
  this was not a new trained tensor checkpoint.
- Google's [template change](https://huggingface.co/google/gemma-4-26B-A4B-it/commit/35b4173cf6211bf5ee1f4c3c8d97cf2a0d89c122)
  addresses reasoning preservation, balanced turns, tool responses, arguments,
  null handling, and input validation.
- The official default visual budget is 280. Supported budgets reach 1120;
  detailed OCR/drawing requests may use that maximum. See Google's
  [vision guide](https://ai.google.dev/gemma/docs/capabilities/vision).
- The official model card recommends `temperature=1.0`, `top_p=0.95`, and
  `top_k=64` for normal generation. Those values are bound into the signed
  product runtime; deterministic acceptance probes may explicitly override
  temperature to zero without changing production turns.
- Multimodal prompts place images before their text instructions. Conversation
  history excludes prior hidden reasoning except on tool-call turns, where the
  returned `reasoning_content` must accompany the assistant tool call on the
  continuation request.
- RTX 6000 Ada is compute capability 8.9, not Hopper 9.0. The announced Hopper
  FA4 uplift is therefore not a Shinrai acceptance claim. The WS uses the
  supported llama.cpp flash-attention path.

The exact file inventory, hashes, runtime image, configuration, and retrieval
pair live in `deploy/llm-stack/model-registry.json`. Release acceptance runs
`ops/ws-model-registry-verify.sh all` over all eight Gemma GGUF artifacts and
both retrieval artifacts. Normal production startup runs the `runtime` mode and
fails closed on any production Genius, projector, embedding, or reranker drift.

## Retrieval decision

Restore the proven multilingual BGE pair from content-addressed GGUF revisions:

- [`gpustack/bge-m3-GGUF`](https://huggingface.co/gpustack/bge-m3-GGUF/blob/5acb8bca3a08db0f893e9c9f9a99861a095f2597/bge-m3-FP16.gguf),
  FP16, 1024 dimensions
- [`gpustack/bge-reranker-v2-m3-GGUF`](https://huggingface.co/gpustack/bge-reranker-v2-m3-GGUF/blob/2e8b42c69b69b77059d34b72b0d0a835af7e5328/bge-reranker-v2-m3-FP16.gguf),
  FP16

This retains the existing EN/JA index contract and avoids an unmeasured Factory
reindex. Qwen3 embedding/reranking remains a shadow-evaluation candidate, not a
production substitution.

## One-GPU edition topology

The umbrella WS loads exactly one Genius, one embedding model, and one reranker.
Corporate, Education, and Factory retain separate product-local model proxies,
tokens, sessions, skills, GBrain indexes, data, and approval authority. Factory's
umbrella services use lightweight bridges to the stateless shared model plane;
the base Factory Compose file still loads package-local models for an independent
customer deployment. The deploy gates reject concurrent standalone and umbrella
GPU copies.

After the live container passes byte, image, command, mount, network, and health
verification, `ops/ws-model-runtime-attestation.sh` signs the exact effective
serving contract with a WS-local Ed25519 key. Edition proxies receive only the
read-only statement and public key. They refuse to bind if the signed alias,
artifact digest, upstream identity, endpoint, or serving-configuration digest
differs from their expected contract. The private attestation key is never
mounted into an edition, model proxy, Grok runtime, or application container.
The public key is pinned when a proxy boots; the signed 15-minute statement is
then reloaded from its read-only public-directory mount before every request.
Atomic renewal is visible without a proxy restart, while missing, malformed,
forged, mismatched, or expired renewal fails closed with no last-good fallback.
A root-owned ten-minute timer runs the bounded signer as `dev`; its service can
write only the attestation root and has no Docker mutation command.

The internal Compose project name remains `shristyverse-llm` solely to adopt the
existing stopped WS containers safely. This hidden operational label is not
product branding; all visible surfaces and service identities use Shinrai.

The `/mnt/d` DrvFS mount exposes broad Unix mode bits even for the Windows-owned
model files. Therefore the enforceable v1 integrity boundary is: exact size and
SHA-256 before startup, read-only container mounts, exact effective image and
command, then the same SHA-256 verification after startup. A future Windows ACL
hardening task may strengthen host-side immutability without relocating the only
approved model tree.

## Acceptance

Before declaring the refresh live, verify exact hashes, effective container
command, text, EN/JA multi-turn continuity, structured tool arguments (nested
objects, arrays, booleans and null), tool-error continuation, detailed vision,
embedding dimensions, rerank ordering, VRAM, and product-bound model-proxy
health. The product gate also verifies the signed runtime-attestation digest
reported by every proxy. No exact throughput or “less laziness” claim is
accepted without a measured Shinrai evaluation.
