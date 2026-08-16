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
_MMPROJ_PREFERRED: str = "mmproj.gguf"


def resolve_model_artefact(locator: str) -> str:
    """Return the absolute path of the model file for ``-m`` / ``--model``.

    * File locator → used as-is (tests and explicit paths).
    * Directory → ``weights.gguf`` if present, else exactly one ``*.gguf``
      that is not the mmproj filename.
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

    ggufs = sorted(
        p
        for p in path.glob("*.gguf")
        if p.is_file() and p.name != _MMPROJ_PREFERRED and not p.name.startswith("mmproj")
    )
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


def resolve_mmproj_artefact(locator: str, mmproj_name: str) -> str:
    """Return the absolute path of the multimodal projector file.

    ``mmproj_name`` is a basename relative to the plugin directory (manifest
    ``runtime.mmproj``). Absolute paths are refused — residency must not invent
    filesystem locations outside the registered plugin tree.
    """
    raw = mmproj_name.replace("\\", "/")
    if raw.startswith("/") or raw.startswith("../") or "/../" in raw or ":" in Path(mmproj_name).drive:
        raise ConfigurationError(
            f"mmproj must be a basename under the plugin directory, not {mmproj_name!r}"
        )
    name = Path(mmproj_name)
    if name.is_absolute() or len(name.parts) != 1 or name.name != raw.split("/")[-1]:
        raise ConfigurationError(
            f"mmproj must be a basename under the plugin directory, not {mmproj_name!r}"
        )
    root = Path(locator)
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        raise ConfigurationError(f"plugin locator is not a directory: {locator}")
    candidate = root / name.name
    if not candidate.is_file():
        # Prefer staged mmproj.gguf symlink when the manifest still names the HF file.
        preferred = root / _MMPROJ_PREFERRED
        if preferred.is_file():
            return str(preferred.resolve())
        raise ConfigurationError(
            f"mmproj not staged at {candidate} (or {_MMPROJ_PREFERRED}); "
            "symlink the projector beside weights.gguf before enable"
        )
    return str(candidate.resolve())
