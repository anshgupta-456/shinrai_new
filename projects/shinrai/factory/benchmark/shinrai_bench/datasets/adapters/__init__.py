"""Adapter package — importing it registers every adapter with the registry.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Add a new adapter module here and import it below; the registry's
``_ensure_adapters_loaded`` imports this package so the ``@register`` decorators run.
"""
from __future__ import annotations

from . import ai_test_manifest, factory_ir, prepared  # noqa: F401 (side-effect: registration)

__all__ = ["factory_ir", "ai_test_manifest", "prepared"]
