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

from spark.common.result import Outcome, is_err, is_ok, unwrap
from spark.common.units import Tokens
from spark.interfaces.plugin import ManifestError
from spark.interfaces.runner import Feature, Modality
from spark.memory.kv_cost import KVTerms, TwoTermKVCostModel
from spark.models.manifest import (
    ISWA,
    Architecture,
    Attention,
    ManifestParser,
    ModelManifest,
    ResidencyTier,
    RunnerKind,
)
from spark.models.roles import ProductRole, role_fits
from spark.plugins.args import resolve_engine_argv

PARSER = ManifestParser()
MODELS_DIR = Path(__file__).parent.parent.parent / "models"

GENIUS = "gemma-4-26b-a4b-qat"
PROBE = "null-probe"
EMBED = "bge-m3"
RERANK = "bge-reranker-v2-m3"
# Added 2026-08-03 for multi-LLM H200 residency: mid-tier chat + fast lane.
MID = "gemma-4-12b-it"
FAST = "gemma-4-e4b-it"
# Factory sketch VLM — Spark-bound auxiliary (2026-08-08).
FACTORY_VLM = "qwen35-9b-vision"
# CADIMPROVEMENTPLAN §7.1 — the drawing-lane upgrade. Present as a document, NOT enablable:
# its numbers are unmeasured and it says so. See test_the_unstaged_vlm_* below.
FACTORY_VLM_NEXT = "qwen3-vl-30b-a3b"

SHIPPED = sorted([EMBED, RERANK, MID, FAST, GENIUS, PROBE, FACTORY_VLM, FACTORY_VLM_NEXT])


def _parse(name: str) -> Outcome[ModelManifest, ManifestError]:
    return PARSER.parse((MODELS_DIR / name / "model.yaml").read_bytes())


def test_the_models_directory_holds_exactly_the_expected_plugins() -> None:
    """One directory per model, each containing `model.yaml` — the layout an operator sees."""
    found = sorted(p.name for p in MODELS_DIR.iterdir() if p.is_dir())
    assert found == SHIPPED
    for name in found:
        assert (MODELS_DIR / name / "model.yaml").is_file()


@pytest.mark.parametrize("name", SHIPPED)
def test_every_shipped_manifest_parses_with_the_real_parser(name: str) -> None:
    """A manifest that ships but does not parse is a deployment that fails on boot.

    Listing a directory proves the layout; only parsing proves an operator could
    actually mount it.
    """
    outcome = _parse(name)
    assert is_ok(outcome), f"{name}/model.yaml failed to parse: {outcome}"
    assert unwrap(outcome).metadata.name == name


@pytest.mark.parametrize("name", [GENIUS, PROBE, EMBED, RERANK])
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
    """M5b did what this test was written to make visible: these are now MEASURED.

    Weighed on the H200 2026-07-31 by `scripts/measure_kv_coefficients.sh` at `-np 1` under the
    production KV quantization, fitting `used(c) = weights + C + g·c` over c ≥ 16384.

    The anchors they replaced — 21_760 and 115_964_416 — were solved on paper and wrong in SHAPE:
    `g` 62 % high, `C` 8 % low, and no process floor at all. Keeping the old numbers in this
    docstring is the point of the test. The net error flips sign with session mix — the solved pair
    over-prices 4 x 32768 by 0.43 GB and under-prices 20 x 2048 by 0.48 GB — so a single-shape
    spot-check would have shown one and hidden the other.
    """
    manifest = unwrap(_parse(GENIUS))
    assert int(manifest.kv_bytes_per_token) == 13_440
    assert int(manifest.kv_seq_const_bytes) == 125_829_120


# `gemma4.block_count`, read from the GGUF header 2026-07-31. Not a number this repository may
# choose: it is a property of the artefact.
_ARTEFACT_BLOCK_COUNT = 30


def test_the_genius_layer_counts_sum_to_the_artefacts_block_count() -> None:
    """**The check that would have caught a 62-layer manifest describing a 30-layer model.**

    This block claimed `global_layers: 10` + `local_layers: 52` against an artefact with
    `block_count = 30` — more than twice the layers the file is loading. Nothing consumed the
    fields, so nothing complained, and the block's own docstring says it exists to distinguish a
    transcription error from a genuinely different model. It could not do that while nothing
    compared it to anything.

    The sum is the one property of this block that is both checkable here and true regardless of
    how the schema later grows to express asymmetric local/global geometry.
    """
    iswa = unwrap(_parse(GENIUS)).resources.iswa
    assert iswa is not None, "the genius declares `attention: iswa` and must carry the block"

    total = int(iswa.global_layers) + int(iswa.local_layers)
    assert total == _ARTEFACT_BLOCK_COUNT, (
        f"the manifest describes {total} layers against the artefact's {_ARTEFACT_BLOCK_COUNT}. "
        "Either this is a different model or the geometry was transcribed from one."
    )


def test_the_genius_layer_split_matches_the_sliding_window_pattern() -> None:
    """`sliding_window_pattern` is `[T,T,T,T,T,F]` repeated five times across all 30 layers — five
    sliding for every global one — and `head_count_kv` agrees with it position for position. So the
    split is 25 local to 5 global, and the ratio is the artefact's, not a rounding choice.
    """
    iswa = unwrap(_parse(GENIUS)).resources.iswa
    assert iswa is not None

    assert int(iswa.local_layers) == 5 * int(iswa.global_layers), (
        "the GGUF's sliding_window_pattern is period-6 with one non-sliding layer per period; a "
        "split that is not 5:1 does not describe this artefact"
    )


def test_the_genius_declares_both_layer_classes_because_it_is_not_uniform() -> None:
    """The reason `local_*` was added to the schema at all.

    `head_count_kv` is `[8,8,8,8,8,2] x 5` and the head dimensions differ with it — 512 on the
    global layers, 256 on the sliding ones. A single scalar pair can hold one of those two facts,
    and before this the manifest held neither: a uniform 8 x 128 geometry belonging to no model.

    Pinned per class rather than as a total because that is how the coefficients decompose — the
    global pair produces `kv_bytes_per_token`, the sliding pair produces `kv_seq_const_bytes`.
    """
    iswa = unwrap(_parse(GENIUS)).resources.iswa
    assert iswa is not None

    assert (int(iswa.n_kv_heads), int(iswa.head_dim)) == (2, 512), "global layers"
    assert (int(iswa.sliding_n_kv_heads), int(iswa.sliding_head_dim)) == (8, 256), "sliding layers"
    assert (iswa.n_kv_heads, iswa.head_dim) != (
        iswa.sliding_n_kv_heads,
        iswa.sliding_head_dim,
    ), "if these ever match, the split fields are redundant and the schema addition was wrong"


def test_a_uniform_model_may_omit_the_local_geometry_and_inherits_the_global() -> None:
    """`local_*` is optional, and the fallback is what kept the addition from breaking every
    existing manifest — including the parser fixture and the probe. A uniform model states its
    geometry once and the sliding accessors return it, so no caller needs to know which kind of
    manifest it is holding.
    """
    uniform = ISWA(global_layers=10, local_layers=52, n_kv_heads=8, head_dim=128, window=1024)

    assert uniform.sliding_n_kv_heads == 8
    assert uniform.sliding_head_dim == 128


# The H200 phase-2 sweep, 2026-07-31: `-c 65536` with `-np` swept, per-process device bytes from
# `nvidia-smi --query-compute-apps`. Only np >= 4 is listed. np=1 and np=2 carry an extra 44 MiB
# and 12.6 MiB of low-end allocator slack — the same effect phase 1 showed at c=4096/8192 — so
# they are not exact and pinning them would pin the allocator rather than the model.
_MEASURED_WEIGHT_BYTES = 14_618_145_824
_MEASURED_PROCESS_FLOOR_BYTES = 626_052_064
_PHASE_2_POINTS = ((65_536, 4, 16_628_318_208), (65_536, 8, 17_131_634_688))


def test_the_genius_kv_terms_reconstruct_the_device_measurement_exactly() -> None:
    """**The test the two literals above cannot be quietly edited past.**

    Asserting two constants only proves someone typed two constants; the same edit that breaks
    them can fix the assertion. This reconstructs real readings instead: weights + process floor +
    what the cost model prices for that exact slot geometry must equal what the card reported, to
    the byte. It fails on a wrong coefficient, a wrong floor, and on `admit_estimate` regressing to
    charge the constant once in total rather than once per sequence — which is the specific bug the
    two-term model exists to prevent and which no single-sequence test can see.

    Exactness is the assertion, not a tolerance. Two independent slot counts landing on the same
    floor to the byte is what earns that; a tolerance here would silently re-admit the error the
    solved anchors carried.
    """
    manifest = unwrap(_parse(GENIUS))
    spec = KVTerms(
        kv_bytes_per_token=manifest.kv_bytes_per_token,
        kv_seq_const_bytes=manifest.kv_seq_const_bytes,
    )
    cost = TwoTermKVCostModel()

    for n_ctx, slots, device_bytes in _PHASE_2_POINTS:
        # `-c` is the TOTAL across slots, so each sequence gets n_ctx // slots. Reading it as
        # per-sequence is the documented way to misread this measurement by 4x.
        sequences = (Tokens(n_ctx // slots),) * slots
        priced = int(cost.admit_estimate(spec, sequences))
        total = _MEASURED_WEIGHT_BYTES + _MEASURED_PROCESS_FLOOR_BYTES + priced

        assert total == device_bytes, (
            f"at -c {n_ctx} -np {slots} the manifest reconstructs {total} bytes against a measured "
            f"{device_bytes} ({total - device_bytes:+d}). The terms, the floor, or the cost model "
            "no longer describe the artefact."
        )


def test_the_genius_is_pinned_and_therefore_never_idles_out() -> None:
    """A ~15 GB cold load is not a cost an interactive request can absorb, and
    `idle_timeout_s: 0` is a claim only a pinned model is permitted to make."""
    policy = unwrap(_parse(GENIUS)).policy
    assert policy.tier is ResidencyTier.PINNED
    assert int(policy.idle_timeout_s) == 0


def test_the_genius_context_arithmetic_matches_what_the_resolver_will_emit() -> None:
    """`plugins/args.py` multiplies these into llama.cpp's `-c` (total across slots). Pinning
    the product here means a manifest edit that breaks the arithmetic fails a test rather than
    silently giving each session a fraction of its declared context.

    2026-08-27: one GPU slot (`-np 1`). The slot owns the full trained context
    (`capabilities.max_context` = 262144). A second sequence would be a second slot.
    """
    manifest = unwrap(_parse(GENIUS))
    policy = manifest.policy
    per_session = int(policy.max_context_per_session)
    slots = int(policy.max_concurrent_sequences)
    assert slots == 1
    assert int(policy.max_batch_width) == 1
    assert per_session == int(manifest.capabilities.max_context) == 262_144
    assert per_session * slots == 262_144


# hermes refuses a `model.context_length` below this, so the runtime homes declare exactly it.
_HERMES_MIN_CONTEXT = 64_000
# mk-home.sh: SHINRAI_GENIUS_MAX_TOKENS default.
_GENIUS_MAX_TOKENS = 8_192


def test_a_slot_can_hold_the_declared_context_AND_the_generation() -> None:
    """The per-slot ceiling, not the total, is what a conversation actually runs in.

    This is the assertion whose absence let 32768/slot stand while the runtime homes declared
    64000: the two numbers lived in different repositories and nothing compared them. A slot
    must hold the prompt hermes will grow to its declared ceiling PLUS the tokens it is allowed
    to generate — hermes compresses against `context_length` and knows nothing about `-np`.

    It also fails the fix that was proposed for the old value: `-np 2` would have given 65536
    per slot, which is still short of 72192. Halving concurrency AND remaining
    under-provisioned is the outcome this test exists to make impossible to ship.
    """
    policy = unwrap(_parse(GENIUS)).policy
    per_slot = int(policy.max_context_per_session)
    required = _HERMES_MIN_CONTEXT + _GENIUS_MAX_TOKENS
    assert per_slot >= required, (
        f"a slot holds {per_slot} tokens but must hold {required} "
        f"({_HERMES_MIN_CONTEXT} declared context + {_GENIUS_MAX_TOKENS} generation). "
        "Raising SHINRAI_GENIUS_MAX_TOKENS without raising max_context_per_session lands here."
    )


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


def test_the_factory_vlm_is_warm_auxiliary_with_projector() -> None:
    """Factory sketch VLM: Spark-bound, not an LLM seat, projector declared."""
    from spark.models.manifest import ResidencyClass

    manifest = unwrap(_parse(FACTORY_VLM))
    assert manifest.runtime.runner is RunnerKind.LLAMACPP
    assert manifest.runtime.mmproj == "mmproj.gguf"
    assert manifest.runtime.served_name == "qwen35-9b-vision"
    assert manifest.runtime.disable_thinking is True
    assert Modality.VISION in manifest.capabilities.modalities
    assert manifest.policy.tier is ResidencyTier.WARM
    assert manifest.policy.residency_class is ResidencyClass.AUXILIARY
    assert int(manifest.policy.idle_timeout_s) == 600
    assert int(manifest.resources.weight_bytes) == 6_598_688_544


def test_the_factory_vlm_argv_carries_mmproj_and_alias() -> None:
    manifest = unwrap(_parse(FACTORY_VLM))
    argv = resolve_engine_argv(
        manifest.runtime.runner,
        "/models/plugin/weights.gguf",
        max_context_per_session=int(manifest.policy.max_context_per_session),
        max_concurrent_sequences=int(manifest.policy.max_concurrent_sequences),
        mmproj_path="/models/plugin/mmproj.gguf",
        served_name=manifest.runtime.served_name,
        disable_thinking=bool(manifest.runtime.disable_thinking),
    )
    pairs = {argv[i]: argv[i + 1] for i in range(len(argv) - 1)}
    assert pairs["--mmproj"] == "/models/plugin/mmproj.gguf"
    assert pairs["--alias"] == "qwen35-9b-vision"
    assert pairs["--reasoning-budget"] == "0"


def test_the_embedder_is_an_auxiliary_embeddings_runner() -> None:
    """P5-C2: dense path is a real plugin, not a Core-only sidecar assumption."""
    manifest = unwrap(_parse(EMBED))
    assert manifest.runtime.runner is RunnerKind.EMBEDDINGS
    assert Modality.EMBEDDING in manifest.capabilities.modalities
    assert manifest.policy.residency_class.value == "auxiliary"
    assert int(manifest.resources.weight_bytes) == 1_157_671_200
    assert not manifest.streams  # EmbeddingRunner: supports_streaming=False


def test_the_reranker_is_an_auxiliary_rerank_runner() -> None:
    manifest = unwrap(_parse(RERANK))
    assert manifest.runtime.runner is RunnerKind.RERANK
    assert Modality.RERANK in manifest.capabilities.modalities
    assert manifest.policy.residency_class.value == "auxiliary"
    assert not manifest.streams


def test_shipped_genius_fits_genius_role() -> None:
    manifest = unwrap(_parse(GENIUS))
    assert is_ok(role_fits(ProductRole.GENIUS, manifest))


def test_shipped_embed_fits_embed_role() -> None:
    manifest = unwrap(_parse(EMBED))
    assert is_ok(role_fits(ProductRole.EMBED, manifest))


def test_shipped_rerank_fits_rerank_role() -> None:
    manifest = unwrap(_parse(RERANK))
    assert is_ok(role_fits(ProductRole.RERANK, manifest))


def test_shipped_factory_vlm_does_not_fit_genius() -> None:
    manifest = unwrap(_parse(FACTORY_VLM))
    outcome = role_fits(ProductRole.GENIUS, manifest)
    assert is_err(outcome)


def test_shipped_12b_fits_factory_vision_12b_role() -> None:
    manifest = unwrap(_parse(MID))
    assert is_ok(role_fits(ProductRole.FACTORY_VISION_12B, manifest))
    assert is_err(role_fits(ProductRole.GENIUS, manifest))


def test_shipped_e4b_fits_fastlane_not_genius() -> None:
    manifest = unwrap(_parse(FAST))
    assert is_ok(role_fits(ProductRole.FASTLANE, manifest))
    assert is_err(role_fits(ProductRole.GENIUS, manifest))


# ── §7.1 the drawing-lane upgrade, shipped as a document and not as a live alias ──


def test_the_unstaged_vlm_parses_like_any_other_plugin() -> None:
    """It has to be a real manifest, or "we will stage it later" is untestable prose."""
    manifest = unwrap(_parse(FACTORY_VLM_NEXT))
    assert manifest.metadata.name == FACTORY_VLM_NEXT
    assert manifest.metadata.license == "apache-2.0", "the licence gate is the first gate"
    assert Modality.VISION in manifest.capabilities.modalities


def test_the_unstaged_vlm_labels_every_number_nobody_measured() -> None:
    """The plan forbids carrying numbers measured on other hardware into a manifest.

    Admission PRICES a load from these fields. A guess here does not fail loudly — it
    over- or under-reserves, and the failure surfaces as the genius being pressured, or
    as a load that fits and then OOMs mid-prefill. The blank is the honest state, and the
    label is what keeps it from being read as a measurement.
    """
    text = (MODELS_DIR / FACTORY_VLM_NEXT / "model.yaml").read_text(encoding="utf-8")
    assert "[UNMEASURED]" in text
    assert "kv_bytes_per_token" in text
    assert "staged" in text.lower(), "the staging procedure travels with the manifest"


def test_the_unstaged_vlm_does_not_raise_the_llm_resident_count() -> None:
    """Auxiliary + warm: the genius stays the sole LLM (§7.3.6)."""
    manifest = unwrap(_parse(FACTORY_VLM_NEXT))
    assert manifest.policy.tier is ResidencyTier.WARM
    assert manifest.policy.load_priority < unwrap(_parse(GENIUS)).policy.load_priority


def test_the_unstaged_vlm_forbids_the_flag_that_defeats_page_cache_reloads() -> None:
    """§7.3.3 — on unified memory an unloaded model's pages stay in the page cache, so a
    "cold" reload is seconds rather than an NVMe re-read. --no-mmap throws that away."""
    manifest = unwrap(_parse(FACTORY_VLM_NEXT))
    assert "--no-mmap" in manifest.policy.forbidden_flags


def test_the_unstaged_vlm_bounds_concurrent_extraction() -> None:
    """§7.3.4 — the actual chat-lag mechanism is a vision prefill monopolising the GPU."""
    manifest = unwrap(_parse(FACTORY_VLM_NEXT))
    assert manifest.policy.max_concurrent_sequences <= 2


def test_the_unstaged_vlm_does_not_re_cold_over_a_lunch_break() -> None:
    """§7.3.2 — the timer is the fallback, not the policy."""
    manifest = unwrap(_parse(FACTORY_VLM_NEXT))
    current = unwrap(_parse(FACTORY_VLM))
    assert manifest.policy.idle_timeout_s > current.policy.idle_timeout_s


def test_the_unstaged_vlm_cannot_be_bound_into_a_role_plan() -> None:
    """Topology says declared_not_enablable; the role plan must refuse, not only the docs."""
    from spark.models.bindings import build_role_plan

    raw = f"""
apiVersion: shinrai.bindings/v1
kind: RoleBindings
sku: factory
roles:
  genius: {GENIUS}
  embed: {EMBED}
  rerank: {RERANK}
  vision: {FACTORY_VLM_NEXT}
""".encode()
    outcome = build_role_plan(raw, MODELS_DIR)
    assert is_err(outcome)
    assert outcome.error.code == "plugin_unmeasured"
