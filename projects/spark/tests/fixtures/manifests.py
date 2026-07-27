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
