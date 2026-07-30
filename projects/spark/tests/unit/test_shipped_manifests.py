"""The manifests that ship in `models/`, parsed by the real parser.

Until 2026-07-30 there was **no manifest of any kind anywhere in this repository**. Every test
of the parser ran against a fixture built to exercise it, which proves the parser works and
proves nothing about whether an operator could write a document it accepts. These tests read
the files a deployment actually mounts.

The second manifest carries the weight of an M4 completion criterion — *"a second, non-Gemma
manifest enables with zero diff outside `/models`"* — so the assertions below are about the two
documents being genuinely different in the axes the runtime branches on, not merely both valid.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spark.common.result import Outcome, is_ok, unwrap
from spark.interfaces.plugin import ManifestError
from spark.interfaces.runner import Feature, Modality
from spark.models.manifest import (
    Architecture,
    Attention,
    ManifestParser,
    ModelManifest,
    ResidencyTier,
    RunnerKind,
)
from spark.plugins.args import resolve_engine_argv

PARSER = ManifestParser()
MODELS_DIR = Path(__file__).parent.parent.parent / "models"

GENIUS = "gemma-4-26b-a4b-qat"
PROBE = "null-probe"


def _parse(name: str) -> Outcome[ModelManifest, ManifestError]:
    return PARSER.parse((MODELS_DIR / name / "model.yaml").read_bytes())


def test_the_models_directory_holds_exactly_the_expected_plugins() -> None:
    """One directory per model, each containing `model.yaml` — the layout an operator sees."""
    found = sorted(p.name for p in MODELS_DIR.iterdir() if p.is_dir())
    assert found == [GENIUS, PROBE]
    for name in found:
        assert (MODELS_DIR / name / "model.yaml").is_file()


@pytest.mark.parametrize("name", [GENIUS, PROBE])
def test_every_shipped_manifest_parses(name: str) -> None:
    """The parser is the boundary where bytes an operator typed become numbers the budget
    manager trusts. A shipped manifest that does not survive it is not a plugin."""
    outcome = _parse(name)
    assert is_ok(outcome), f"{name} failed to parse: {outcome}"


def test_no_signature_is_committed() -> None:
    """Production requires `model.yaml.minisig`; this repository must not contain one.

    A committed signature is either invalid — in which case production refuses the artefact
    and the file is worse than absent — or it means the operator's signing key leaked into
    version control. Signing happens at deploy time.
    """
    stray = sorted(str(p.relative_to(MODELS_DIR)) for p in MODELS_DIR.rglob("*.minisig"))
    assert stray == [], f"signatures must not be committed: {stray}"


# -- the genius ---------------------------------------------------------------------------


def test_the_genius_declares_the_engine_m0_selected() -> None:
    """M0 named the engine. A manifest naming a different one would silently contradict the
    decision record, and the runner would refuse the load as a kind mismatch."""
    manifest = unwrap(_parse(GENIUS))
    assert manifest.runtime.runner is RunnerKind.LLAMACPP


def test_the_genius_forbids_the_flag_that_breaks_its_own_budget() -> None:
    """`--swa-full` on an iSWA model multiplies KV by roughly six, making every figure in this
    manifest wrong in the direction that kills the box."""
    assert "--swa-full" in unwrap(_parse(GENIUS)).policy.forbidden_flags


def test_no_forbidden_flag_collides_with_the_argv_the_resolver_emits() -> None:
    """**The regression for a manifest that refused its own model.**

    The gate matches individual argv tokens, and llama.cpp spells Flash Attention as a token
    *pair* (`-fa on`). Listing `-fa` to prevent someone disabling FA instead forbade the token
    that ENABLES it, so the resolved argv tripped the gate and the genius was refused at load —
    caught on the first end-to-end run of this manifest.

    Asserting the absence of a collision is what keeps a well-intentioned entry from doing that
    again: any flag added here that the resolver also emits fails this test immediately, rather
    than at load on the box.
    """
    manifest = unwrap(_parse(GENIUS))
    argv = resolve_engine_argv(
        manifest.runtime.runner,
        "/models/genius/weights.gguf",
        max_context_per_session=int(manifest.policy.max_context_per_session),
        max_concurrent_sequences=int(manifest.policy.max_concurrent_sequences),
    )
    collisions = [flag for flag in manifest.policy.forbidden_flags if flag in argv]
    assert collisions == [], (
        f"{collisions} is both forbidden by the manifest and emitted by the resolver, so this "
        "model can never load. A token-membership gate cannot express 'this flag but not that "
        "value' — see the note in the manifest."
    )


def test_the_genius_carries_the_kv_terms_admission_prices_with() -> None:
    """These are the anchors from `kv_cost.py` — SOLVED, not measured. Asserted so that when
    M5b replaces them with real measurements the change is visible here as an intentional
    edit rather than a silent drift."""
    manifest = unwrap(_parse(GENIUS))
    assert int(manifest.kv_bytes_per_token) == 21_760
    assert int(manifest.kv_seq_const_bytes) == 115_964_416


def test_the_genius_is_pinned_and_therefore_never_idles_out() -> None:
    """A ~15 GB cold load is not a cost an interactive request can absorb, and
    `idle_timeout_s: 0` is a claim only a pinned model is permitted to make."""
    policy = unwrap(_parse(GENIUS)).policy
    assert policy.tier is ResidencyTier.PINNED
    assert int(policy.idle_timeout_s) == 0


def test_the_genius_context_arithmetic_matches_what_the_resolver_will_emit() -> None:
    """`plugins/args.py` multiplies these into llama.cpp's `-c` (total across slots). Pinning
    the product here means a manifest edit that breaks the arithmetic fails a test rather than
    silently giving each session a fraction of its declared context."""
    policy = unwrap(_parse(GENIUS)).policy
    assert int(policy.max_context_per_session) * int(policy.max_concurrent_sequences) == 131_072


# -- the probe, and the ways it must differ ------------------------------------------------


def test_the_probe_differs_in_every_axis_the_runtime_branches_on() -> None:
    """The zero-diff criterion is only meaningful if the second manifest is actually unlike the
    first. Two near-identical documents would prove the parser accepts a copy, not that model
    identity lives in configuration."""
    genius = unwrap(_parse(GENIUS))
    probe = unwrap(_parse(PROBE))

    assert probe.runtime.runner is not genius.runtime.runner
    assert probe.resources.attention is not genius.resources.attention
    assert probe.policy.tier is not genius.policy.tier
    assert probe.runtime.arch != genius.runtime.arch
    assert probe.capabilities.modalities != genius.capabilities.modalities
    assert probe.capabilities.languages != genius.capabilities.languages
    assert int(probe.capabilities.max_context) < int(genius.capabilities.max_context)


def test_the_probe_uses_full_attention_and_so_declares_no_iswa_block() -> None:
    """The two halves of one rule: `iswa` is required under iSWA and refused under anything
    else. Between them the attention field cannot be got half-right — which is the point,
    because a KV coefficient with no geometry to check it against is unverifiable."""
    probe = unwrap(_parse(PROBE))
    assert probe.resources.attention is Attention.FULL
    assert probe.resources.iswa is None


def test_the_probe_is_warm_with_a_real_idle_timeout() -> None:
    """The other side of the pinned rule: a non-pinned model must be evictable."""
    policy = unwrap(_parse(PROBE)).policy
    assert policy.tier is ResidencyTier.WARM
    assert int(policy.idle_timeout_s) > 0


def test_the_probe_forbids_nothing_and_that_must_still_pass_the_gate() -> None:
    """The null runner resolves to an empty argv, so there is no flag to forbid. The gate has
    to treat "nothing to check" as a pass rather than as a refusal."""
    assert unwrap(_parse(PROBE)).policy.forbidden_flags == ()


def test_the_probe_is_amd64_only_so_the_arch_gate_is_observable() -> None:
    """A deployment on the arm64 DGX Spark must find this refused. An arch gate that every
    shipped manifest satisfies is a gate nothing exercises."""
    assert unwrap(_parse(PROBE)).runtime.arch == (Architecture.AMD64,)


# -- capability matching, which is the reason these fields exist ---------------------------


def test_only_the_genius_can_serve_a_request_needing_vision_or_tools() -> None:
    """Two resident models and a request that only one can satisfy is the case the router
    exists for, and it is decided entirely by manifest fields."""
    genius = unwrap(_parse(GENIUS)).declares()
    probe = unwrap(_parse(PROBE)).declares()

    assert Modality.VISION in genius.modalities
    assert Modality.VISION not in probe.modalities
    assert Feature.TOOLS in genius.features
    assert Feature.TOOLS not in probe.features
