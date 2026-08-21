"""Resolving the engine invocation from a manifest.

The argv this module produces is the **only** thing that decides how the inference engine is
launched, which makes it the one place where a wrong flag is a production incident rather than a
preference. Two of the flags below were paid for in lost hours, so each carries the reason it is
there rather than a description of what it does.

Table-driven and keyed strictly on ``RunnerKind``: a family branch anywhere else in the startup
path is how "which engine are we running" stops being answerable by reading one function.

**Nothing here may be model-specific.** The numbers come from the manifest and arrive as
arguments; the only model-shaped string in this file is the engine's own executable name, which
is why ``test_no_model_specific_logic.py`` lists it as a permitted exception.
"""

from __future__ import annotations

from typing import Final

from spark.common.errors import ConfigurationError
from spark.models.manifest import RunnerKind

_LOOPBACK: Final = "127.0.0.1"
"""The engine listens on loopback only.

It is an unauthenticated inference server holding the whole KV pool. Nothing but the control
plane in the same network namespace has any business reaching it, and a published port here would
be a GPU exposed without identity."""

_DEFAULT_PORT: Final = 8080

_ALL_LAYERS: Final = "999"
"""``-ngl``: offload every layer to the device.

A count rather than a boolean in llama.cpp, and any number at or above the model's layer count
means "all". Leaving layers on the CPU does not fail — it silently serves at a fraction of the
expected rate, which presents as a performance mystery rather than as a misconfiguration."""

_KV_TYPE_K: Final = "q8_0"
_KV_TYPE_V: Final = "q4_0"
"""``-ctk``/``-ctv``: the quantized KV cache this project serves in production.

**Requires Flash Attention, and mixed types require a llama.cpp built with
``GGML_CUDA_FA_ALL_QUANTS=ON``.** A default build carries FA kernels for matched pairs only, so
this combination fails at *context creation* — not at model load — with "quantized V cache was
requested, but this requires Flash Attention". Found on the H200 2026-07-29; the engine image
sets that build flag for exactly this reason. See
``docs/implementation/spark-m0-engine-selection.md``, Step 4."""

_FLASH_ATTENTION: Final = ("-fa", "on")
"""Requested explicitly rather than left to autodetection.

The quantized KV above is unusable without it, and an engine that quietly ran without FA would be
refusing the KV configuration the budget was computed against. Stated so that a build lacking the
kernels fails at launch rather than falling back silently.

Syntax note: this is the ``on``/``off``/``auto`` form. Older llama.cpp took a bare ``-fa``."""

_REASONING_FORMAT: Final = ("--reasoning-format", "deepseek")
"""Without this a reasoning model emits its answer into the reasoning channel and ``content``
comes back **empty** — which reads as a broken model and has cost this project two separate
investigations. A correctness control, not a preference."""

_JINJA: Final = "--jinja"
"""Required for tool calling: the chat template is what turns a tool schema into something the
model can answer with ``finish_reason == "tool_calls"``. An engine that cannot make tool-calling
turns cannot run the agent loop regardless of how fast it generates."""


def resolve_engine_argv(
    kind: RunnerKind,
    model_path: str,
    *,
    max_context_per_session: int,
    max_concurrent_sequences: int,
    host: str = _LOOPBACK,
    port: int | None = None,
    kv_type_k: str = _KV_TYPE_K,
    kv_type_v: str = _KV_TYPE_V,
    mmproj_path: str | None = None,
    served_name: str | None = None,
    disable_thinking: bool = False,
) -> tuple[str, ...]:
    """Resolve the command line that boots an engine for one model.

    The context and concurrency figures are the manifest's, passed in rather than read here:
    this module sits beside ``spark.models`` rather than under it, and a resolver that reached
    for a manifest would also be deciding *which* manifest — a question its caller has already
    answered.

    ``mmproj_path`` / ``served_name`` / ``disable_thinking`` are optional projector and
    OpenAI-serving controls declared on the manifest and resolved by the manager — never
    invented here.

    ``port`` accepts ``None`` for "this caller has no opinion", which is what lets the manager
    pass the parameter unconditionally instead of splatting a ``dict`` that a type checker cannot
    constrain to a single key.
    """
    port = _DEFAULT_PORT if port is None else port

    if kind is RunnerKind.LLAMACPP:
        argv: list[str] = [
            "llama-server",
            "-m",
            model_path,
            "--host",
            host,
            "--port",
            str(port),
            "-ngl",
            _ALL_LAYERS,
            # `-c` is the TOTAL context across slots, divided among `-np` of them, so the
            # per-session ceiling has to be multiplied up. Passing the per-session figure
            # directly would give each of N sessions a fraction of its declared context and
            # truncate long conversations at 1/N of the promised length.
            "-c",
            str(max_context_per_session * max_concurrent_sequences),
            "-np",
            str(max_concurrent_sequences),
            *_FLASH_ATTENTION,
            "-ctk",
            kv_type_k,
            "-ctv",
            kv_type_v,
            _JINJA,
            *_REASONING_FORMAT,
        ]
        if mmproj_path is not None:
            argv.extend(("--mmproj", mmproj_path))
        if served_name is not None:
            argv.extend(("--alias", served_name))
        if disable_thinking:
            argv.extend(
                (
                    "--reasoning-budget",
                    "0",
                    "--chat-template-kwargs",
                    '{"enable_thinking":false}',
                )
            )
        return tuple(argv)

    if kind is RunnerKind.VLLM:
        # Never booted. M0 selected llama.cpp, so this branch has had no contact with a running
        # engine and its flags are unverified — treat it as a sketch and re-derive against a live
        # server before trusting it. The two figures below are the closest equivalents of the
        # llama.cpp arguments above; vLLM's KV and attention settings are deliberately absent
        # rather than guessed.
        return (
            "python",
            "-m",
            "vllm.entrypoints.openai.api_server",
            "--model",
            model_path,
            "--served-model-name",
            "spark-engine",
            "--host",
            host,
            "--port",
            str(port),
            "--max-model-len",
            str(max_context_per_session),
            "--max-num-seqs",
            str(max_concurrent_sequences),
            # The prompt must not reach the engine's own logs: it crosses the process boundary
            # in one frame and is logged on neither side by design.
            "--disable-log-requests",
        )

    if kind is RunnerKind.NULL:
        # The Phase 1 runner computes nothing and takes no arguments. An empty tuple rather than
        # a refusal: the load and residency paths have to be exercisable before an engine
        # exists, which is the whole reason the kind is a real manifest value.
        return ()

    if kind is RunnerKind.EMBEDDINGS:
        # OpenAI-compatible `/v1/embeddings`. `--pooling cls` is what bge-m3 was trained with;
        # a different pool produces individually plausible and collectively useless vectors.
        # Verified on the H200 2026-08-01 against this llama.cpp build.
        #
        # `-b`/`-ub` are NOT optional here. An encoder is non-causal, so llama.cpp must hold the
        # WHOLE sequence in one physical batch; without these the default `n_ubatch` (512) is the
        # real input ceiling and a longer chunk returns 500 "input (N tokens) is too large to
        # process. increase the physical batch size" — regardless of the declared `-c`. Measured
        # on the H200 2026-08-22: 2500-char chunks embedded, 3000-char chunks (570 tokens) 500'd,
        # which surfaced as GBrain's honest "embedding backend unavailable" and left every
        # table-heavy document (one big table chunk) UNINDEXED. Batch = the per-session context,
        # so the batch ceiling can never be lower than what the manifest promises.
        return (
            "llama-server",
            "-m",
            model_path,
            "--embedding",
            "--pooling",
            "cls",
            "--host",
            host,
            "--port",
            str(port),
            "-ngl",
            _ALL_LAYERS,
            "-c",
            str(max_context_per_session * max_concurrent_sequences),
            "-np",
            str(max_concurrent_sequences),
            "-b",
            str(max_context_per_session),
            "-ub",
            str(max_context_per_session),
        )

    if kind is RunnerKind.RERANK:
        # Jina/Cohere-compatible `/v1/rerank`. Current llama.cpp spelling is ``--reranking``
        # (``--rerank`` is not accepted on every build and leaves a chat server that never
        # answers `/v1/rerank`, which presents as a readiness timeout). ``--reranking`` also
        # implies the embedding+rank-pooling setup the classifier head needs.
        # `-b`/`-ub` for the same reason as the embeddings runner: the reranker is the same
        # encoder class, so a long passage silently exceeds the 512-token default physical
        # batch and 500s instead of being scored.
        return (
            "llama-server",
            "-m",
            model_path,
            "--reranking",
            "--host",
            host,
            "--port",
            str(port),
            "-ngl",
            _ALL_LAYERS,
            "-c",
            str(max_context_per_session * max_concurrent_sequences),
            "-np",
            str(max_concurrent_sequences),
            "-b",
            str(max_context_per_session),
            "-ub",
            str(max_context_per_session),
        )

    if kind is RunnerKind.OCR:
        # Architectural proof co-resides beside a pinned LLM, so the staged artefact is a small
        # encoder (bge-m3 class). Encoders abort without ``--embedding`` (H200: exit -6). The
        # transport projects ``/v1/embeddings`` into OCR-shaped text; this is not product OCR.
        return (
            "llama-server",
            "-m",
            model_path,
            "--embedding",
            "--pooling",
            "cls",
            "--host",
            host,
            "--port",
            str(port),
            "-ngl",
            _ALL_LAYERS,
            "-c",
            str(max_context_per_session * max_concurrent_sequences),
            "-np",
            str(max_concurrent_sequences),
        )

    # CTRANSLATE2, PYTORCH, ONNX and CUSTOM are declarable in a manifest but have no resolver.
    # Refused here, before any byte is reserved, rather than handed to a subprocess as a
    # half-formed command line.
    raise ConfigurationError(f"Cannot resolve engine argv for runner kind {kind}")
