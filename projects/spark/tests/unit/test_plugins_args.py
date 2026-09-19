"""The engine invocation, which had no test until the flags in it started mattering.

Every assertion here corresponds to a failure someone has actually had. These are not
preferences being locked in — an engine launched without them serves at a fraction of the
expected rate, returns empty responses, cannot make tool calls, or refuses to create a context
at all.
"""

from __future__ import annotations

import pytest

from spark.common.errors import ConfigurationError
from spark.models.manifest import RunnerKind
from spark.plugins.args import resolve_engine_argv

CONTEXT = 32_768
SEQUENCES = 4


def llamacpp(**overrides: object) -> tuple[str, ...]:
    kwargs: dict[str, object] = {
        "max_context_per_session": CONTEXT,
        "max_concurrent_sequences": SEQUENCES,
    }
    kwargs.update(overrides)
    return resolve_engine_argv(RunnerKind.LLAMACPP, "/models/genius.gguf", **kwargs)  # type: ignore[arg-type]


def pairs(argv: tuple[str, ...]) -> dict[str, str]:
    """Flags with values, as a mapping. Order-independent assertions read better this way."""
    return {argv[i]: argv[i + 1] for i in range(len(argv) - 1)}


# -- the flags that are correctness controls ------------------------------------------------


def test_the_quantized_kv_cache_is_requested_with_flash_attention() -> None:
    """The pair that fails at context creation if the engine was built without the kernels.

    ``-ctk q8_0 -ctv q4_0`` is unusable without Flash Attention, and mixed KV types need a
    llama.cpp built with ``GGML_CUDA_FA_ALL_QUANTS=ON``. Asserting FA is requested alongside
    them means a build that lacks it fails at launch rather than falling back to an unquantized
    cache the memory budget was never computed against.
    """
    argv = llamacpp()

    assert pairs(argv)["-ctk"] == "q8_0"
    assert pairs(argv)["-ctv"] == "q4_0"
    assert pairs(argv)["-fa"] == "on"


def test_the_reasoning_format_is_set_so_content_is_not_empty() -> None:
    """Without it a reasoning model puts its answer in the reasoning channel and ``content``
    returns empty — which reads as a broken model and has cost two investigations."""
    assert pairs(llamacpp())["--reasoning-format"] == "deepseek"


def test_the_chat_template_is_enabled_so_tool_calls_work() -> None:
    """No ``--jinja``, no tool calling; no tool calling, no agent loop."""
    assert "--jinja" in llamacpp()


def test_every_layer_is_offloaded_to_the_device() -> None:
    """Layers left on the CPU do not fail, they just serve slowly — a performance mystery
    rather than a visible misconfiguration."""
    assert int(pairs(llamacpp())["-ngl"]) >= 999


# -- the arithmetic that is easy to get backwards -------------------------------------------


def test_total_context_is_the_per_session_ceiling_times_the_slot_count() -> None:
    """``-c`` is the total across slots, not the per-session figure.

    Passing the per-session number straight through would give each of N sessions ``1/N`` of
    its declared context, and long conversations would truncate at a length nothing declared.
    """
    argv = llamacpp()

    assert pairs(argv)["-c"] == str(CONTEXT * SEQUENCES)
    assert pairs(argv)["-np"] == str(SEQUENCES)


def test_a_single_slot_gets_exactly_its_declared_context() -> None:
    """The degenerate case of the rule above, stated because it is the common deployment."""
    assert pairs(llamacpp(max_concurrent_sequences=1))["-c"] == str(CONTEXT)


# -- containment ----------------------------------------------------------------------------


def test_the_engine_binds_loopback_only() -> None:
    """An unauthenticated inference server holding the whole KV pool. A reachable port here is
    a GPU exposed without identity."""
    assert pairs(llamacpp())["--host"] == "127.0.0.1"


def test_the_model_path_is_passed_and_not_interpreted() -> None:
    assert pairs(llamacpp())["-m"] == "/models/genius.gguf"


# -- the other kinds ------------------------------------------------------------------------


def test_the_null_runner_takes_no_arguments() -> None:
    """It computes nothing. An empty tuple rather than a refusal, because the load and
    residency paths must be exercisable before an engine exists."""
    assert (
        resolve_engine_argv(
            RunnerKind.NULL,
            "/models/x",
            max_context_per_session=CONTEXT,
            max_concurrent_sequences=SEQUENCES,
        )
        == ()
    )


def test_vllm_keeps_the_prompt_out_of_its_own_logs() -> None:
    """Unverified branch — M0 selected llama.cpp — but the privacy control is asserted anyway:
    the prompt crosses the process boundary once and is logged on neither side."""
    argv = resolve_engine_argv(
        RunnerKind.VLLM,
        "/models/x",
        max_context_per_session=CONTEXT,
        max_concurrent_sequences=SEQUENCES,
    )

    assert "--disable-log-requests" in argv


def test_an_embeddings_kind_requests_pooling_cls() -> None:
    """bge-m3 was trained with CLS pooling; any other pool is silently wrong."""
    argv = resolve_engine_argv(
        RunnerKind.EMBEDDINGS,
        "/models/bge.gguf",
        max_context_per_session=CONTEXT,
        max_concurrent_sequences=SEQUENCES,
    )
    assert "--embedding" in argv
    assert pairs(argv)["--pooling"] == "cls"


@pytest.mark.parametrize("kind", [RunnerKind.EMBEDDINGS, RunnerKind.RERANK])
def test_an_encoder_kind_sizes_the_physical_batch_to_its_context(kind: RunnerKind) -> None:
    """An encoder is non-causal: llama.cpp must hold the whole sequence in ONE physical
    batch. Without ``-b``/``-ub`` the default ``n_ubatch`` (512) becomes the real input
    ceiling no matter what ``-c`` declares, and a longer chunk returns 500 "input (N
    tokens) is too large to process". Measured on the H200 2026-08-22: at 512 a 570-token
    chunk failed; at 1024 a 1135-token chunk failed; at 8192 a 2685-token chunk passed for
    +294 MiB. That 500 surfaced as GBrain's "embedding backend unavailable" and left every
    table-heavy document unindexed."""
    argv = resolve_engine_argv(
        kind,
        "/models/encoder.gguf",
        max_context_per_session=CONTEXT,
        max_concurrent_sequences=SEQUENCES,
    )
    assert pairs(argv)["-b"] == str(CONTEXT)
    assert pairs(argv)["-ub"] == str(CONTEXT)


def test_a_rerank_kind_requests_the_reranking_flag() -> None:
    argv = resolve_engine_argv(
        RunnerKind.RERANK,
        "/models/rerank.gguf",
        max_context_per_session=CONTEXT,
        max_concurrent_sequences=SEQUENCES,
    )
    assert "--reranking" in argv


def test_an_ocr_kind_requests_embedding_mode_for_encoder_weights() -> None:
    """S3-M12 gate co-resides beside the LLM; staged weights are encoders (bge-m3 class).

    Without ``--embedding`` llama-server aborts (H200 exit -6). OCR remains a distinct
    ``RunnerKind`` / ``ExecuteKind`` — the flag is how the process loads, not what the kind is.
    """
    argv = resolve_engine_argv(
        RunnerKind.OCR,
        "/models/ocr.gguf",
        max_context_per_session=CONTEXT,
        max_concurrent_sequences=SEQUENCES,
    )
    assert pairs(argv)["-m"] == "/models/ocr.gguf"
    assert "--embedding" in argv
    assert pairs(argv)["--pooling"] == "cls"
    assert "--reranking" not in argv
    assert pairs(argv)["--host"] == "127.0.0.1"


@pytest.mark.parametrize(
    "kind",
    [RunnerKind.CTRANSLATE2, RunnerKind.PYTORCH, RunnerKind.ONNX, RunnerKind.CUSTOM],
)
def test_a_kind_with_no_resolver_is_refused_rather_than_half_built(kind: RunnerKind) -> None:
    """Declarable in a manifest, so the refusal has to be explicit. Raised before anything is
    reserved rather than handed to a subprocess as an incomplete command line."""
    with pytest.raises(ConfigurationError, match="Cannot resolve engine argv"):
        resolve_engine_argv(
            kind,
            "/models/x",
            max_context_per_session=CONTEXT,
            max_concurrent_sequences=SEQUENCES,
        )


def test_llamacpp_optional_vision_serving_flags() -> None:
    argv = resolve_engine_argv(
        RunnerKind.LLAMACPP,
        "/models/w.gguf",
        max_context_per_session=CONTEXT,
        max_concurrent_sequences=1,
        mmproj_path="/models/m.gguf",
        served_name="factory-served",
        disable_thinking=True,
    )
    p = pairs(argv)
    assert p["--mmproj"] == "/models/m.gguf"
    assert p["--alias"] == "factory-served"
    assert p["--reasoning-budget"] == "0"
    assert p["--chat-template-kwargs"] == '{"enable_thinking":false}'
