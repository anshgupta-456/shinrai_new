"""SHINRAI on-prem stub — the browser capability is REMOVED from shipped SKUs.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Replaces upstream tools/browser_tool.py (hermes-agent @68a997f). Preserves the import
surface (run_agent.py:131 ``cleanup_browser``, cli.py ``_emergency_cleanup_all_sessions``,
hermes_cli guarded diagnostics) as inert no-ops and makes NO ``registry.register()`` call,
so no ``browser_*`` tool exists in this build. The browser provider cluster
(browser_cdp/dialog/supervisor/camofox, agent/browser_registry, plugins/browser/*) is
deleted outright.
"""
from __future__ import annotations

_REMOVED = "browser capability removed (SHINRAI on-prem build)"

_cached_chromium_installed = None


def check_browser_requirements() -> bool:
    return False


def cleanup_browser(*args, **kwargs):
    return None


def cleanup_all_browsers(*args, **kwargs):
    return None


def _emergency_cleanup_all_sessions(*args, **kwargs):
    return None


def _ensure_cdp_supervisor(*args, **kwargs):
    return None


def _stop_cdp_supervisor(*args, **kwargs):
    return None


def _get_cloud_provider(*args, **kwargs):
    return None


def _get_browser_engine(*args, **kwargs):
    return None


def _get_cdp_override(*args, **kwargs):
    return None


def _chromium_installed(*args, **kwargs) -> bool:
    return False


def _running_in_docker(*args, **kwargs) -> bool:
    return False


def _is_camofox_mode(*args, **kwargs) -> bool:
    return False


def _using_lightpanda_engine(*args, **kwargs) -> bool:
    return False
