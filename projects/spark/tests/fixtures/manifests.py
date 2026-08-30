"""A valid manifest, and the machinery for breaking it one field at a time.

Held as YAML text rather than as a constructed :class:`ModelManifest`, because the thing under
test is the parser. Building the object directly would skip the layer that has to hold: the
boundary where bytes an operator typed become numbers the budget manager trusts.

The fixture describes a plausible real artifact — an iSWA model with the measured anchor
terms — for the reason a fake fixture cannot: a manifest whose numbers are all ``1`` cannot
catch a rule that only fires on a coherent document, and it makes every cross-field test read
like arithmetic instead of like a model.
"""

from __future__ import annotations

from typing import Any

import yaml

from spark.memory.kv_cost import ANCHOR_KV_BYTES_PER_TOKEN, ANCHOR_KV_SEQ_CONST_BYTES

VALID_MANIFEST = f"""
apiVersion: shinrai.model/v1
kind: ModelPlugin

metadata:
  name: shinrai-genius-26b
  version: "2026.06.07-q4-0"
  license: apache-2.0
  producer: SHRISTYVERSE G.K (JAPAN)

runtime:
  runner: "null"
  runner_image: registry.shristyverse.internal/spark/null-runner:1.0.0
  min_abi: 1
  arch: [arm64]
  compute: [sm_121]

capabilities:
  modalities: [text, vision]
  features: [chat, tools, json_mode, streaming]
  languages: [ja, en]
  max_context: 262144
  supports_chunked_prefill: true
  # Declaring chat obliges a framing: /v1/generate applies none, so a manifest
  # that claims chat without one leaves a consumer guessing from the model name.
  chat_template:
    system_role: folded
    user:
      prefix: "<start_of_turn>user
"
      suffix: "<end_of_turn>
"
    assistant:
      prefix: "<start_of_turn>model
"
      suffix: "<end_of_turn>
"
    generation_prefix: "<start_of_turn>model
"
    stop: ["<end_of_turn>"]

resources:
  quantization: q4_0
  weight_bytes: 15032385536
  kv_bytes_per_token: {int(ANCHOR_KV_BYTES_PER_TOKEN)}
  kv_seq_const_bytes: {int(ANCHOR_KV_SEQ_CONST_BYTES)}
  attention: iswa
  activation_high_water_bytes: 2147483648
  iswa:
    global_layers: 10
    local_layers: 52
    n_kv_heads: 8
    head_dim: 128
    window: 1024

policy:
  tier: pinned
  idle_timeout_s: 0
  max_concurrent_sequences: 4
  max_context_per_session: 32768
  forbidden_flags: ["--swa-full"]

health:
  readiness_probe: generate_one_token
  warmup_prompts: 3
  slo_p95_first_token_ms: 900

privacy:
  stateless: true
  writable_paths: ["/dev/shm/spark"]
"""
"""The reference document.

``runner`` is quoted deliberately. Bare ``null`` is YAML's null *value*, not the string
``"null"``, so the Phase 1 runner is the one name in this schema that a manifest author can
write correctly and still have parsed as nothing at all. The parser refuses the unquoted form
rather than helpfully reading it as the ``NullRunner``, and a test holds that line — silently
resolving it would mean a typo'd ``runner`` field selects a runner."""

DIGEST = "sha256:" + "a1" * 32
"""A well-formed digest. Never a real one: a plausible-looking hash in a fixture eventually
gets copied into a document that claims to describe a real artifact."""


def document() -> dict[str, Any]:
    """The valid manifest as a mutable mapping, for tests that break one field."""
    loaded = yaml.safe_load(VALID_MANIFEST)
    assert isinstance(loaded, dict)
    return loaded


def with_change(**sections: Any) -> bytes:
    """The valid manifest with named sections shallow-merged, re-serialised to bytes.

    Shallow per section is the useful granularity: a test almost always wants "the valid
    document, but ``resources.weight_bytes`` is a string", and spelling that as a deep-merge
    path would make the test read like a patch format rather than like a manifest. A scalar
    replaces the key outright, which is what the two envelope fields need.
    """
    doc = document()
    for name, overrides in sections.items():
        section = doc.get(name)
        doc[name] = {**section, **overrides} if isinstance(section, dict) else overrides
    return serialise(doc)


def without(section: str, field: str) -> bytes:
    """The valid manifest with one field deleted, for the missing-term cases."""
    doc = document()
    del doc[section][field]
    return serialise(doc)


def serialise(doc: dict[str, Any]) -> bytes:
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode("utf-8")


def valid_bytes() -> bytes:
    return VALID_MANIFEST.encode("utf-8")


EMBEDDING_MANIFEST = """
apiVersion: shinrai.model/v1
kind: ModelPlugin

metadata:
  name: shinrai-embed
  version: "2026.08.01"
  license: mit
  producer: SHRISTYVERSE G.K (JAPAN)

runtime:
  runner: embeddings
  runner_image: registry.shristyverse.internal/spark/embed-runner:1.0.0
  min_abi: 1
  arch: [arm64, amd64]
  compute: [sm_90, sm_121]

capabilities:
  modalities: [text, embedding]
  features: []
  languages: [ja, en]
  max_context: 8192
  supports_chunked_prefill: false

resources:
  quantization: f16
  weight_bytes: 1157671200
  kv_bytes_per_token: 512
  kv_seq_const_bytes: 33554432
  attention: full
  cost_model: batch_working_set
  activation_high_water_bytes: 536870912

policy:
  tier: warm
  residency_class: auxiliary
  idle_timeout_s: 300
  max_concurrent_sequences: 8
  max_context_per_session: 8192

health:
  readiness_probe: embed_one_input
  warmup_prompts: 1
  slo_p95_first_token_ms: 200

privacy:
  stateless: true
"""
"""An embedding model, declared entirely in the manifest.

Every fact the runtime needs to host it is a field, and this fixture is the demonstration:

* ``modalities: [text, embedding]`` — it consumes text and produces vectors. **It declares
  `text`**, which is exactly why residency could not be inferred from modality.
* ``cost_model: batch_working_set`` — the constant is per request, not per sequence.
* ``residency_class: auxiliary`` — bounded separately from the LLM, so it can be resident
  beside the genius rather than competing for its slot.
* ``attention: full`` — not a fudge. A BERT-style encoder genuinely uses full attention; the
  enum has no "none" member because there is no model that has none.
* ``weight_bytes`` — **measured**, from `bge-m3-f16.gguf` converted on the H200 2026-08-01
  (`ls -l` → 1157671200). The first draft carried a guessed 2200000000, which is a 45 % under-run
  against a 5 % reconciliation tolerance: a real `ModelManager` load would have quarantined the
  model as under-declaring, and the GPU gate would not have caught it because it drives the runner
  directly and never reconciles.
* ``features: []`` — EmbeddingRunner reports ``supports_streaming=False``; declaring streaming
  quarantines at reconcile (``streaming_support_mismatch``).
"""

def embedding_bytes() -> bytes:
    return EMBEDDING_MANIFEST.encode("utf-8")


RERANK_MANIFEST = """
apiVersion: shinrai.model/v1
kind: ModelPlugin

metadata:
  name: shinrai-rerank
  version: "2026.08.02"
  license: apache-2.0
  producer: SHRISTYVERSE G.K (JAPAN)

runtime:
  runner: rerank
  runner_image: registry.shristyverse.internal/spark/rerank-runner:1.0.0
  min_abi: 1
  arch: [arm64, amd64]
  compute: [sm_90, sm_121]

capabilities:
  modalities: [text, rerank]
  features: []
  languages: [ja, en]
  max_context: 8192
  supports_chunked_prefill: false

resources:
  quantization: f16
  weight_bytes: 1157671200
  kv_bytes_per_token: 512
  kv_seq_const_bytes: 33554432
  attention: full
  cost_model: batch_working_set
  activation_high_water_bytes: 536870912

policy:
  tier: warm
  residency_class: auxiliary
  idle_timeout_s: 300
  max_concurrent_sequences: 8
  max_context_per_session: 8192

health:
  readiness_probe: embed_one_input
  warmup_prompts: 1
  slo_p95_first_token_ms: 300

privacy:
  stateless: true
"""
"""A cross-encoder reranker, declared entirely in the manifest.

``weight_bytes`` starts as the bge-m3 figure (same GGUF size class per DESIGN-V2). Measure the
staged ``bge-reranker-v2-m3-FP16.gguf`` on the H200 with ``ls -l`` and correct this field before
a real ``ModelManager`` load — a 5 % miss quarantines. The KV coefficients are placeholders
until ``scripts/measure_kv_coefficients.sh`` is run against the artefact, same debt as
embedding.
"""


def rerank_bytes() -> bytes:
    return RERANK_MANIFEST.encode("utf-8")


OCR_MANIFEST = """
apiVersion: shinrai.model/v1
kind: ModelPlugin

metadata:
  name: shinrai-ocr-probe
  version: "2026.08.02"
  license: apache-2.0
  producer: SHRISTYVERSE G.K (JAPAN)

runtime:
  runner: ocr
  runner_image: registry.shristyverse.internal/spark/ocr-runner:1.0.0
  min_abi: 1
  arch: [arm64, amd64]
  compute: [sm_90, sm_121]

capabilities:
  modalities: [text, vision]
  features: [streaming]
  languages: [ja, en]
  max_context: 8192
  supports_chunked_prefill: false

resources:
  quantization: q4_0
  weight_bytes: 1157671200
  kv_bytes_per_token: 512
  kv_seq_const_bytes: 33554432
  attention: full
  cost_model: batch_working_set
  activation_high_water_bytes: 536870912

policy:
  tier: warm
  residency_class: auxiliary
  idle_timeout_s: 2
  max_concurrent_sequences: 2
  max_context_per_session: 4096

health:
  readiness_probe: embed_one_input
  warmup_prompts: 1
  slo_p95_first_token_ms: 500

privacy:
  stateless: true
"""
"""S3-M12's third kind — OCR as an architectural proof, not a product OCR model.

``idle_timeout_s: 2`` is short so the exit gate can observe idle eviction without waiting
minutes. ``weight_bytes`` is a placeholder of the same size class as the embedding fixture;
patch against the staged GGUF on the H200 before a real reconcile (5 % bar).
"""


def ocr_bytes() -> bytes:
    return OCR_MANIFEST.encode("utf-8")
