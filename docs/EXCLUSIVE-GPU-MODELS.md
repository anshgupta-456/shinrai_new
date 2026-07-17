# Exclusive GPU model slot

The WS demonstration appliance has one 49 GB GPU and operates one
**generative** model profile at a time. Selecting a profile is serialized and
audited; the controller stops only the declared GPU model containers before
starting the chosen profile on the canonical OpenAI-compatible endpoint:

```text
ops/ws-exclusive-model-switch.sh activate 26b-a4b
ops/ws-exclusive-model-switch.sh activate 12b
ops/ws-exclusive-model-switch.sh status
```

`/home/dev/.shinrai/active-gpu-model.json` is written atomically only after
`/health` and `/v1/models` confirm the requested alias. Product/agent selection
must read this state or invoke the controller before opening a new model turn.
The controller accepts only these registry-backed profiles:

| Profile | Alias | Status |
|---|---|---|
| `26b-a4b` | `shinrai-genius` | Production: qualified TurboQuant-compatible GGUF revision (`4c856…`) |
| `12b` | `shinrai-gemma-4-12b` | Evaluation |
| `e4b` | `shinrai-gemma-4-e4b` | Evaluation |
| `e2b` | `shinrai-gemma-4-e2b` | Evaluation |

## Isolation and limits

- A filesystem lock serializes concurrent selections. A selection drains then
  stops only the explicit model-container allow-list; it never stops a product,
  database, auth gateway, or public edge container.
- The selected **generative** model is the only chat/vision model on
  `127.0.0.1:8003`. The controller drains every prior model process first; the
  product wrapper then starts only the pinned BGE-M3 embedding and reranking
  services. Those stateless retrieval utilities are not alternative generation
  identities and are required by each product-local GBrain and Memory Fabric.
- The existing QAT artifacts are GGUF plus llama.cpp projectors, not a vLLM
  deployment format. The WS controller runs its existing, digest-pinned
  TurboQuant-compatible llama.cpp image; a stock llama.cpp image was rejected
  because it aborts while loading these QAT vocabularies. vLLM requires a
  separate, verified Hugging Face artifact/runtime lane and is not substituted
  silently.
- TurboQuant is not a vLLM backend. It is the compatible llama.cpp engine for
  the current WS artifacts; it remains subject to provenance, text/tool/vision,
  long-context, and GPU-soak gates.
- The upstream metadata-refresh GGUF (`17e6…`) stays in the explicit
  `unqualified/` directory and cannot be selected: both WS llama.cpp runtimes
  abort before inference when loading its tokenizer vocabulary.

## Selection contract

Every product and automation must select through this controller; they must not
start, stop, or restart a model container directly. The versioned product
wrapper is:

```text
/home/dev/projects/shinrai-ws/ops/ws-llm-switch.sh product
```

`ops/ws-llm-switch.sh` invokes the controller from the same exact Git checkout;
it never delegates production activation to a copied `.local/bin` script. It
reconciles the exclusive Genius first, then restores and attests only the two
pinned retrieval utilities. Do not enable the legacy multi-model override.
