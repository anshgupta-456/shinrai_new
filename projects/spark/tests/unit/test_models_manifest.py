"""The manifest schema, tested as the memory-safety boundary it is.

Every refusal below is a specific out-of-memory kill that does not happen. That framing is
worth keeping in mind while reading them, because a schema test suite otherwise looks like
paperwork: the manifest is how a document an operator typed becomes a number the budget
manager grants to a process, and each rule here is a way that number could have been wrong.
"""

from __future__ import annotations

import pytest

from spark.common.result import Err, is_err, unwrap
from spark.interfaces.plugin import ManifestError
from spark.interfaces.runner import ABI_VERSION, Feature, Modality
from spark.memory.kv_cost import (
    ANCHOR_KV_BYTES_PER_TOKEN,
    ANCHOR_KV_SEQ_CONST_BYTES,
    KVTerms,
    TwoTermKVCostModel,
)
from spark.models.manifest import (
    API_VERSION,
    Architecture,
    Attention,
    ManifestCode,
    ManifestParser,
    ModelManifest,
    ResidencyTier,
    RunnerKind,
    check_arch,
    geometry_cross_check,
    validate_digest,
)
from tests.fixtures import manifests

PARSER = ManifestParser()

FROZEN_ERRORS = (ValueError, AttributeError, TypeError)
"""Pydantic raises ``ValidationError`` on assignment to a frozen model, which is a
``ValueError``. Spelled as a tuple so the test asserts immutability rather than pinning the
library's error class."""


def _parse(raw: bytes) -> ModelManifest:
    return unwrap(PARSER.parse(raw))


def _refusal(raw: bytes) -> ManifestError:
    outcome = PARSER.parse(raw)
    assert is_err(outcome), "expected this manifest to be refused"
    return outcome.error


# --------------------------------------------------------------------------------------
# The valid fixture
# --------------------------------------------------------------------------------------


def test_the_reference_manifest_parses() -> None:
    manifest = _parse(manifests.valid_bytes())
    assert manifest.apiVersion == API_VERSION
    assert manifest.metadata.name == "shinrai-genius-26b"
    assert manifest.runtime.runner is RunnerKind.NULL
    assert manifest.resources.attention is Attention.ISWA
    assert manifest.policy.tier is ResidencyTier.PINNED


def test_a_parsed_manifest_is_immutable() -> None:
    """The registry hands the same object to admission, routing and the budget.

    If any of them could mutate it, a model's declared cost would depend on who read it
    last — and the reader that matters is the one deciding how many bytes to grant.
    """
    manifest = _parse(manifests.valid_bytes())
    with pytest.raises(FROZEN_ERRORS):
        manifest.resources.kv_bytes_per_token = 1  # type: ignore[misc]


def test_a_manifest_is_a_kv_spec_the_cost_model_can_price() -> None:
    """Structural typing doing the job it was chosen for.

    ``TwoTermKVCostModel`` takes a ``KVSpec``, and this class was never declared to
    implement it. That is what keeps ``interfaces`` a leaf: the memory layer prices a
    manifest without importing one.
    """
    manifest = _parse(manifests.valid_bytes())
    cost = TwoTermKVCostModel()
    tokens = manifest.max_context_tokens
    assert cost.sequence_bytes(manifest, tokens) == cost.sequence_bytes(KVTerms.anchor(), tokens)


def test_the_declared_kv_terms_survive_the_round_trip_exactly() -> None:
    """No coercion, no rounding. These two integers are the memory grant."""
    manifest = _parse(manifests.valid_bytes())
    assert int(manifest.kv_bytes_per_token) == int(ANCHOR_KV_BYTES_PER_TOKEN)
    assert int(manifest.kv_seq_const_bytes) == int(ANCHOR_KV_SEQ_CONST_BYTES)


def test_capabilities_are_queryable_without_reading_the_tuples() -> None:
    manifest = _parse(manifests.valid_bytes())
    assert manifest.supports(Modality.VISION)
    assert not manifest.supports(Modality.RERANK)
    assert Feature.STREAMING in manifest.capabilities.features


# --------------------------------------------------------------------------------------
# The three exit-criteria refusals: unknown field, missing KV term, arch mismatch
# --------------------------------------------------------------------------------------


def test_an_unknown_field_is_refused_not_ignored() -> None:
    """The rule that makes every other rule enforceable.

    A tolerated unknown field means an author can constrain a model in a way the runtime
    silently does not honour — and the operator has no way to tell, because the manifest
    says what they meant.
    """
    error = _refusal(manifests.with_change(resources={"gpu_layers": 40}))
    assert error.code == ManifestCode.UNKNOWN_FIELD
    assert error.field_path == "resources.gpu_layers"


def test_a_misspelled_field_is_reported_as_the_unknown_one_it_is() -> None:
    """`weights_bytes` is the plausible typo, and the dangerous one.

    Without ``extra="forbid"`` it would leave ``weight_bytes`` missing — or worse, present
    with an older value — while the operator believes they set it.
    """
    doc = manifests.document()
    resources = doc["resources"]
    del resources["weight_bytes"]
    resources["weights_bytes"] = 15_032_385_536
    error = _refusal(manifests.serialise(doc))
    assert error.code == ManifestCode.UNKNOWN_FIELD


@pytest.mark.parametrize("term", ["kv_bytes_per_token", "kv_seq_const_bytes"])
def test_a_missing_kv_term_refuses_the_model(term: str) -> None:
    """Both terms, with no default for either.

    A default is a guess about how much memory to hand a process the runtime did not
    build. Guessing the linear term low overcommits a long context; guessing the constant
    away under-counts a 4k session by roughly 70 %, and 4k is the session size the product
    creates most of.
    """
    error = _refusal(manifests.without("resources", term))
    assert error.code == ManifestCode.MISSING_FIELD
    assert error.field_path == f"resources.{term}"


def test_a_zero_constant_term_is_legal_for_full_attention() -> None:
    """The distinction the previous test must not be confused with.

    Absent and zero are different claims. A full-attention model genuinely has no local
    windows, so zero is the truth; making the field optional to express that would let an
    iSWA model omit it and be under-counted.
    """
    manifest = _parse(
        manifests.with_change(
            resources={"attention": "full", "kv_seq_const_bytes": 0, "iswa": None}
        )
    )
    assert int(manifest.kv_seq_const_bytes) == 0


def test_a_model_for_another_architecture_is_refused_before_any_memory_is_reserved() -> None:
    """Loading it does not fail cleanly.

    It fails inside a vendor library, after the runtime has committed bytes to the process
    and told the scheduler they are gone.
    """
    manifest = _parse(manifests.valid_bytes())
    assert manifest.runs_on(Architecture.ARM64)
    assert not manifest.runs_on(Architecture.AMD64)

    outcome = check_arch(manifest, Architecture.AMD64)
    assert outcome == Err(ManifestError(field_path="runtime.arch", code=ManifestCode.ARCH_MISMATCH))


def test_an_architecture_mismatch_is_not_a_malformed_manifest() -> None:
    """The same document is valid on one node and unloadable on another.

    Conflating the two would make a fleet-wide artifact look broken on the machine that
    simply cannot run it, and send an operator to fix a file that is correct.
    """
    manifest = _parse(manifests.valid_bytes())
    assert check_arch(manifest, Architecture.ARM64) != check_arch(manifest, Architecture.AMD64)


def test_an_unknown_architecture_name_is_refused() -> None:
    error = _refusal(manifests.with_change(runtime={"arch": ["riscv"]}))
    assert error.code == ManifestCode.UNKNOWN_VALUE


# --------------------------------------------------------------------------------------
# Coercion: the failure mode YAML makes easy
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("resources", "weight_bytes", "15032385536"),
        ("resources", "kv_bytes_per_token", "21760"),
        ("capabilities", "max_context", "262144"),
        ("policy", "max_concurrent_sequences", "4"),
    ],
)
def test_a_quoted_number_is_a_string_and_is_refused(section: str, field: str, value: str) -> None:
    """A quoted integer in YAML is a string, and this schema will not read it as bytes.

    Coercion here reads as a kindness and is not one: it means the parser is guessing at
    the author's intent about a memory grant, and the same leniency accepts ``"1e9"``.
    """
    error = _refusal(manifests.with_change(**{section: {field: value}}))
    assert error.code == ManifestCode.WRONG_TYPE
    assert error.field_path == f"{section}.{field}"


def test_a_quoted_boolean_is_refused() -> None:
    """``"false"`` is a non-empty string, which is *true* under normal truthiness.

    Coercing it would turn the strongest statement a manifest makes — that this model
    keeps nothing — into its opposite, silently.
    """
    error = _refusal(manifests.with_change(privacy={"stateless": "false"}))
    assert error.code == ManifestCode.WRONG_TYPE


def test_a_float_is_not_a_byte_count() -> None:
    error = _refusal(manifests.with_change(resources={"weight_bytes": 1.5e10}))
    assert error.code == ManifestCode.WRONG_TYPE


def test_a_boolean_is_not_a_byte_count() -> None:
    """Python says ``True == 1``. A memory grant does not get to inherit that."""
    error = _refusal(manifests.with_change(resources={"weight_bytes": True}))
    assert error.code == ManifestCode.WRONG_TYPE


def test_an_unquoted_null_runner_is_refused_rather_than_resolved() -> None:
    """The one name in this schema YAML will silently eat.

    Bare ``null`` is the null value, so a correctly-spelled ``runner: null`` arrives as
    nothing. Reading that as the ``NullRunner`` would mean a *missing* runner field also
    selects one, which is exactly the mistake that must not be convenient.
    """
    error = _refusal(manifests.with_change(runtime={"runner": None}))
    assert error.code == ManifestCode.UNKNOWN_VALUE
    assert error.field_path == "runtime.runner"


# --------------------------------------------------------------------------------------
# Ranges and vocabulary
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("section", "field"),
    [
        ("resources", "weight_bytes"),
        ("resources", "kv_bytes_per_token"),
        ("resources", "activation_high_water_bytes"),
        ("capabilities", "max_context"),
        ("policy", "max_concurrent_sequences"),
        ("health", "slo_p95_first_token_ms"),
    ],
)
def test_a_quantity_that_must_be_positive_may_not_be_zero(section: str, field: str) -> None:
    error = _refusal(manifests.with_change(**{section: {field: 0}}))
    assert error.code == ManifestCode.OUT_OF_RANGE


def test_a_negative_byte_count_is_refused() -> None:
    error = _refusal(manifests.with_change(resources={"kv_seq_const_bytes": -1}))
    assert error.code == ManifestCode.OUT_OF_RANGE


def test_a_name_that_needs_quoting_somewhere_is_refused_here() -> None:
    """The name reaches a path, a metric label and a log field.

    A name that has to be escaped in any one of them will be mangled by one of them, and
    the metric that goes missing is discovered during an incident.
    """
    error = _refusal(manifests.with_change(metadata={"name": "Shinrai Genius 26B"}))
    assert error.code == ManifestCode.OUT_OF_RANGE
    assert error.field_path == "metadata.name"


def test_a_model_must_declare_at_least_one_modality() -> None:
    error = _refusal(manifests.with_change(capabilities={"modalities": []}))
    assert error.code == ManifestCode.OUT_OF_RANGE


def test_a_model_must_declare_at_least_one_language() -> None:
    """Defaulting would route Japanese work to a model that never claimed it."""
    error = _refusal(manifests.with_change(capabilities={"languages": []}))
    assert error.code == ManifestCode.OUT_OF_RANGE


@pytest.mark.parametrize("field", ["modalities", "features", "languages"])
def test_a_repeated_entry_is_refused(field: str) -> None:
    """A duplicate is a copy-paste error in a document that decides routing."""
    doubled = {field: [manifests.document()["capabilities"][field][0]] * 2}
    error = _refusal(manifests.with_change(capabilities=doubled))
    assert error.code == ManifestCode.INCONSISTENT


def test_a_license_is_mandatory() -> None:
    """Every model this project ships carries an obligation.

    The artifact describing the model is the one place it must not be lost, because it is
    the only place a compliance question can be answered from.
    """
    error = _refusal(manifests.without("metadata", "license"))
    assert error.code == ManifestCode.MISSING_FIELD


# --------------------------------------------------------------------------------------
# Cross-section rules
# --------------------------------------------------------------------------------------


def test_a_session_may_not_be_allowed_more_context_than_the_model_has() -> None:
    """Otherwise the KV estimate is computed for a sequence the model cannot hold.

    The budget grants the bytes, the runner refuses the request, and the memory stays
    reserved against a lease that will never be used.
    """
    error = _refusal(manifests.with_change(policy={"max_context_per_session": 1_048_576}))
    assert error.code == ManifestCode.INCONSISTENT
    assert error.field_path == "policy.max_context_per_session"


def test_an_iswa_model_must_declare_its_layer_geometry() -> None:
    """The two KV coefficients are opaque numbers on their own.

    With the geometry, a transcription error is arithmetic that does not check out. Without
    it, a mistyped coefficient and a genuinely different model look identical.
    """
    error = _refusal(manifests.with_change(resources={"iswa": None}))
    assert error.code == ManifestCode.MISSING_FIELD
    assert error.field_path == "resources.iswa"


def test_geometry_declared_for_a_full_attention_model_is_refused() -> None:
    """Not pedantry: it means the author believes something untrue about the model.

    Whichever of the two fields is wrong, one of them is, and the other is the one the
    budget is computed from.
    """
    error = _refusal(manifests.with_change(resources={"attention": "full"}))
    assert error.code == ManifestCode.INCONSISTENT
    assert error.field_path == "resources.iswa"


def test_never_idling_out_is_a_claim_only_a_pinned_model_may_make() -> None:
    """``idle_timeout_s: 0`` on a warm model is an eviction policy contradiction.

    Residency would hold the weights forever while the tier says they are reclaimable, so
    the memory the scheduler believes is available never actually is.
    """
    error = _refusal(manifests.with_change(policy={"tier": "warm"}))
    assert error.code == ManifestCode.INCONSISTENT
    assert error.field_path == "policy.idle_timeout_s"


def test_a_warm_model_with_a_real_idle_timeout_parses() -> None:
    manifest = _parse(manifests.with_change(policy={"tier": "warm", "idle_timeout_s": 300}))
    assert manifest.policy.tier is ResidencyTier.WARM


# --------------------------------------------------------------------------------------
# The statelessness and privacy declarations
# --------------------------------------------------------------------------------------


def test_a_model_declaring_itself_stateful_cannot_run_here() -> None:
    """Refused at parse, not at load.

    Spark has no durable storage to offer it. A stateful model that reaches the load path
    either fails obscurely or quietly writes somewhere the zero-persistence auditor will
    later find — and by then a tenant's content is on a disk.
    """
    error = _refusal(manifests.with_change(privacy={"stateless": False}))
    assert error.code == ManifestCode.STATEFUL_MODEL
    assert error.field_path == "privacy.stateless"


def test_statelessness_must_be_stated_and_cannot_be_assumed() -> None:
    """No default in either direction.

    Defaulting true assumes the property the whole compute plane rests on; defaulting
    false refuses every manifest. It has to be a sentence someone wrote.
    """
    error = _refusal(manifests.without("privacy", "stateless"))
    assert error.code == ManifestCode.MISSING_FIELD


def test_a_relative_writable_path_is_refused() -> None:
    """A relative path resolves against a working directory the manifest does not control.

    ``hostguard`` audits declared paths against the real mount table; a path it cannot
    resolve is a path it cannot prove is on tmpfs.
    """
    error = _refusal(manifests.with_change(privacy={"writable_paths": ["scratch/kv"]}))
    assert error.code == ManifestCode.INCONSISTENT
    assert error.field_path == "privacy.writable_paths"


def test_declaring_no_writable_paths_is_the_normal_case() -> None:
    manifest = _parse(manifests.with_change(privacy={"writable_paths": []}))
    assert manifest.privacy.writable_paths == ()


def test_forbidden_flags_are_carried_so_load_can_enforce_them() -> None:
    """``--swa-full`` promotes every local layer to a global one.

    KV grows roughly sixfold and every budget computed from this manifest becomes wrong in
    the direction that kills the box. The manifest names it; the loader refuses it.
    """
    manifest = _parse(manifests.valid_bytes())
    assert "--swa-full" in manifest.policy.forbidden_flags


# --------------------------------------------------------------------------------------
# The envelope, and inputs that are not manifests at all
# --------------------------------------------------------------------------------------


def test_a_manifest_written_against_another_schema_version_says_so() -> None:
    """Reported before the schema, deliberately.

    Under a v2 document, pydantic would produce a dozen complaints about fields that moved
    between versions and bury the operator's actual problem.
    """
    error = _refusal(manifests.with_change(apiVersion="shinrai.model/v2"))
    assert error.code == ManifestCode.UNSUPPORTED_API_VERSION
    assert error.field_path == "apiVersion"


def test_a_different_kind_of_document_is_refused_early() -> None:
    error = _refusal(manifests.with_change(kind="ConfigMap"))
    assert error.code == ManifestCode.UNSUPPORTED_KIND


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"", ManifestCode.NOT_A_MAPPING),
        (b"- one\n- two\n", ManifestCode.NOT_A_MAPPING),
        (b"just a string", ManifestCode.NOT_A_MAPPING),
        (b"apiVersion: [unclosed", ManifestCode.NOT_YAML),
        (b"apiVersion: \xc3\x28", ManifestCode.NOT_YAML),
        (b"\x00\x01\x02", ManifestCode.NOT_YAML),
    ],
)
def test_input_that_is_not_a_manifest_is_refused_without_raising(
    raw: bytes, code: ManifestCode
) -> None:
    """Every one of these is a plausible read of the wrong file on a real registry mount.

    The parser returns a refusal for all of them. An exception escaping here would take
    down discovery for every other model in the directory.
    """
    assert _refusal(raw).code == code


def test_an_oversized_document_is_refused_unread() -> None:
    """The check precedes the parser because YAML expands.

    A small document can become an enormous object graph, so a size limit applied after
    parsing protects nothing.
    """
    parser = ManifestParser(max_bytes=128)
    assert _refusal_from(parser, manifests.valid_bytes()).code == ManifestCode.TOO_LARGE


def test_a_yaml_alias_bomb_cannot_be_parsed_into_memory() -> None:
    """The classic denial of service against a YAML endpoint.

    Refused on size, which is the only check that can run before expansion — and the
    reason the size limit is where it is rather than a nicety.
    """
    bomb = b"a: &a [" + b"1," * 40_000 + b"1]\nb: *a\n"
    assert _refusal(bomb).code == ManifestCode.TOO_LARGE


def test_a_document_with_a_python_object_tag_is_refused() -> None:
    """``safe_load`` only. This is where bytes the runtime did not author enter it.

    ``yaml.load`` would construct arbitrary Python from a file on a registry mount, which
    turns a manifest into code execution.
    """
    tagged = b"apiVersion: !!python/object:os.system {}\nkind: ModelPlugin\n"
    assert _refusal(tagged).code == ManifestCode.NOT_YAML


# --------------------------------------------------------------------------------------
# The ABI gate and the digest
# --------------------------------------------------------------------------------------


def test_a_manifest_requiring_a_newer_abi_is_refused_rather_than_probed() -> None:
    """A partially compatible runner fails on some inputs.

    That is much harder to diagnose than one that fails on all of them, and it fails in
    production on the request shape nobody tested.
    """
    error = _refusal(manifests.with_change(runtime={"min_abi": ABI_VERSION + 1}))
    assert error.code == ManifestCode.ABI_UNSUPPORTED
    assert error.field_path == "runtime.min_abi"


def test_an_older_abi_is_accepted() -> None:
    """Backwards compatibility within a major ABI is the point of the version number."""
    manifest = _parse(manifests.with_change(runtime={"min_abi": ABI_VERSION}))
    assert manifest.runtime.min_abi == ABI_VERSION


def test_a_well_formed_digest_is_accepted() -> None:
    assert unwrap(validate_digest(manifests.DIGEST)) == manifests.DIGEST


@pytest.mark.parametrize(
    "digest",
    [
        "a1" * 32,
        "sha256:" + "a1" * 31,
        "sha256:" + "A1" * 32,
        "sha512:" + "a1" * 32,
        "sha256:" + "zz" * 32,
        "sha256:",
        "",
    ],
)
def test_anything_that_is_not_a_sha256_digest_is_refused(digest: str) -> None:
    """Uppercase hex included, deliberately.

    A digest is a lookup key as well as an identity claim; two spellings of the same hash
    are two entries in the registry, and the alias points at one of them.
    """
    outcome = validate_digest(digest)
    assert is_err(outcome)
    assert outcome.error.code == ManifestCode.DIGEST_MALFORMED


# --------------------------------------------------------------------------------------
# OAD-3 — geometry cross-check (warning only)
# --------------------------------------------------------------------------------------


def test_single_type_geometry_matches_the_arch_rev_anchor() -> None:
    """Arch Rev §8.3 verified exact: 10 * 8 * 128 * 2 * (17/16) = 21_760."""
    manifest = _parse(
        manifests.with_change(
            resources={
                "kv_element_bytes": 17 / 16,
                "kv_bytes_per_token": 21_760,
                "iswa": {
                    "global_layers": 10,
                    "local_layers": 52,
                    "n_kv_heads": 8,
                    "head_dim": 128,
                    "window": 1024,
                },
            }
        )
    )
    check = geometry_cross_check(manifest.resources)
    assert check is not None
    assert check.formula == "single_type"
    assert check.predicted_bytes_per_token == pytest.approx(21_760.0)
    assert check.residual_ratio == pytest.approx(0.0)


def test_two_type_geometry_records_the_production_residual_without_refusing() -> None:
    """5 * 2 * 512 * (17/16 + 9/16) = 8_320 vs 13_440 measured — warn, do not refuse."""
    raw = manifests.with_change(
        resources={
            "kv_bytes_per_token": 13_440,
            "kv_k_element_bytes": 17 / 16,
            "kv_v_element_bytes": 9 / 16,
            "iswa": {
                "global_layers": 5,
                "local_layers": 25,
                "n_kv_heads": 2,
                "head_dim": 512,
                "window": 1024,
            },
        }
    )
    manifest = _parse(raw)  # must not refuse
    check = geometry_cross_check(manifest.resources)
    assert check is not None
    assert check.formula == "two_type"
    assert check.predicted_bytes_per_token == pytest.approx(8_320.0)
    assert check.residual_ratio == pytest.approx((13_440 - 8_320) / 13_440)


def test_partial_kv_element_pair_is_refused() -> None:
    error = _refusal(manifests.with_change(resources={"kv_k_element_bytes": 17 / 16}))
    assert error.code == ManifestCode.INCONSISTENT
    assert error.field_path == "resources.kv_k_element_bytes"


def test_mixing_single_and_two_type_element_fields_is_refused() -> None:
    error = _refusal(
        manifests.with_change(
            resources={
                "kv_element_bytes": 17 / 16,
                "kv_k_element_bytes": 17 / 16,
                "kv_v_element_bytes": 9 / 16,
            }
        )
    )
    assert error.code == ManifestCode.INCONSISTENT
    assert error.field_path == "resources.kv_element_bytes"


def test_geometry_check_is_skipped_when_element_sizes_are_absent() -> None:
    manifest = _parse(manifests.valid_bytes())
    assert geometry_cross_check(manifest.resources) is None


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------


def _refusal_from(parser: ManifestParser, raw: bytes) -> ManifestError:
    outcome = parser.parse(raw)
    assert is_err(outcome)
    return outcome.error
