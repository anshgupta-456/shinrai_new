from __future__ import annotations

from typing import Final

from spark.common.errors import ConfigurationError
from spark.models.manifest import RunnerKind


def resolve_engine_argv(kind: RunnerKind, model_path: str) -> tuple[str, ...]:
    """Resolve the command-line arguments to boot an engine.

    A table-driven resolution keyed strictly by the runner kind, preventing family branches 
    inside the startup path.
    """
    if kind == RunnerKind.VLLM:
        return (
            "python",
            "-m",
            "vllm.entrypoints.openai.api_server",
            "--model",
            model_path,
            "--served-model-name",
            "spark-vllm",
            "--disable-log-requests",
        )
    if kind == RunnerKind.LLAMACPP:
        return (
            "llama-server",
            "-m",
            model_path,
            "--port",
            "8080",
            "--host",
            "127.0.0.1",
        )
    if kind == RunnerKind.NULL:
        return ()
    
    # In M4, custom or unrecognized engines are refused here
    raise ConfigurationError(f"Cannot resolve engine argv for runner kind {kind}")
