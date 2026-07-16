# vLLM TurboQuant exclusive GPU lane

This is the production demonstration lane for native Hugging Face Gemma 4 QAT
checkpoints. It keeps exactly one generative model resident and exposes it at
`http://127.0.0.1:8003/v1`.

| Profile | Official native model | Engine |
|---|---|---|
| `e2b` | `google/gemma-4-E2B-it-qat-w4a16-ct` | vLLM 0.25.1 + `turboquant_k8v4` |
| `e4b` | `google/gemma-4-E4B-it-qat-w4a16-ct` | vLLM 0.25.1 + `turboquant_k8v4` |
| `12b` | `google/gemma-4-12B-it-qat-w4a16-ct` | vLLM 0.25.1 + `turboquant_k8v4` |

The controller is `ops/ws-exclusive-vllm-switch.sh`. It requires a completed
native model directory plus `.shinrai-artifact.json` that pins the Hugging Face
revision. It drains every declared GPU-model peer, starts one digest-pinned
vLLM container, probes `/health` and `/v1/models`, and records the ready state
atomically.

On this WSL2 workstation, the untouched digest-pinned upstream vLLM image is
used with `VLLM_WSL2_ENABLE_PIN_MEMORY=1`, vLLM's documented opt-in for pinned
memory on compatible WSL2 kernels. A direct PyTorch pinned-memory H2D preflight
must pass before this lane is enabled.

Qualification result on this WS: the three Gemma native-QAT profiles are stored
and hash-verified but deliberately disabled. vLLM 0.25.1 selects Gemma 4's
TRITON attention backend on Ada; that backend rejects `turboquant_k8v4`.
The controller therefore fails closed instead of starting a non-TurboQuant or
partially working model. Re-enable only after a real `/health`, `/v1/models`,
and response probe passes with TurboQuant.

`26b-a4b` is intentionally unavailable in this lane: Google does not publish a
26B-A4B `w4a16` compressed-tensors release, while its 51.6 GB native checkpoint
exceeds the WS GPU. Its GGUF path needs a separately qualified llama.cpp build;
it must not be presented as a vLLM/TurboQuant model.
