"""Resolve the on-disk artefact a plugin directory points the engine at.

The registry's ``locator`` is the directory that holds ``model.yaml``. llama.cpp's ``-m``
needs a file. Passing the directory works until ``measure_weights`` reads
``st_size`` (directory metadata, not the GGUF) and reconciliation quarantines the load —
or until the engine fails to open a directory as a model.

Operator contract: stage exactly one ``*.gguf`` under the plugin directory, preferably
named ``weights.gguf`` (symlink to the staged artefact is fine). Multiple GGUFs without
``weights.gguf`` are refused rather than guessed.
"""

from __future__ import annotations

from pathlib import Path

from spark.common.errors import ConfigurationError

_PREFERRED: str = "weights.gguf"


def resolve_model_artefact(locator: str) -> str:
    """Return the absolute path of the model file for ``-m`` / ``--model``.

    * File locator → used as-is (tests and explicit paths).
    * Directory → ``weights.gguf`` if present, else exactly one ``*.gguf``.
    """
    path = Path(locator)
    if path.is_file():
        return str(path.resolve())
    if not path.is_dir():
        raise ConfigurationError(
            f"model locator is neither a file nor a directory: {locator}"
        )

    preferred = path / _PREFERRED
    if preferred.is_file():
        return str(preferred.resolve())

    ggufs = sorted(p for p in path.glob("*.gguf") if p.is_file())
    if len(ggufs) == 1:
        return str(ggufs[0].resolve())
    if not ggufs:
        raise ConfigurationError(
            f"plugin directory {locator!r} has no {_PREFERRED} and no *.gguf; "
            "symlink the staged artefact as weights.gguf before enable"
        )
    names = ", ".join(p.name for p in ggufs)
    raise ConfigurationError(
        f"plugin directory {locator!r} has multiple *.gguf ({names}); "
        f"stage exactly one as {_PREFERRED}"
    )
