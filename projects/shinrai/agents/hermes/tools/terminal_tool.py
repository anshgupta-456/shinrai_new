"""SHINRAI on-prem stub — the terminal/shell capability is REMOVED from shipped SKUs.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This file replaces upstream tools/terminal_tool.py (hermes-agent @68a997f). It preserves
the module's import surface (run_agent, agent/tool_executor, agent/chat_completion_helpers,
tools/file_tools, tools/thread_context, tools/delegate_tool all import names from here at
module level) as inert no-ops, and deliberately makes NO ``registry.register()`` call —
the AST-based tool discovery therefore never registers a ``terminal`` tool, so the
capability does not exist in this build rather than being merely disabled.

``check_terminal_requirements()`` returns False, which also makes every file tool
unavailable (tools/__init__.check_file_requirements delegates here). Any path that would
actually create an execution environment raises ``RuntimeError`` (fail-closed).
"""
from __future__ import annotations

import os
import threading

_REMOVED = "terminal capability removed (SHINRAI on-prem build)"

# ── shared state mirrors (read by tools/file_tools.py + tools/file_operations.py) ──
_env_lock = threading.Lock()
_active_environments: dict = {}
_last_activity: dict = {}
_task_env_overrides: dict = {}
_creation_locks: dict = {}
_creation_locks_lock = threading.Lock()

_approval_callback = None
_sudo_password_callback = None


def set_approval_callback(cb):  # noqa: D103 — upstream signature
    global _approval_callback
    _approval_callback = cb


def _get_approval_callback():
    return _approval_callback


def set_sudo_password_callback(cb):
    global _sudo_password_callback
    _sudo_password_callback = cb


def _get_sudo_password_callback():
    return _sudo_password_callback


def check_terminal_requirements() -> bool:
    """No terminal backend exists in this build."""
    return False


def get_active_env(task_id: str = "default"):
    return None


def is_persistent_env(*args, **kwargs) -> bool:
    return False


def cleanup_vm(*args, **kwargs):
    return None


def cleanup_all_environments(*args, **kwargs):
    return None


def _resolve_container_task_id(task_id: str = "default") -> str:
    return task_id


def _get_env_config() -> dict:
    # Shape consumed by tools/file_tools.py + agent/prompt_builder.py; the
    # "disabled" env_type matches no creation branch, and creation itself raises.
    return {"env_type": "disabled", "docker_image": "", "cwd": os.getcwd()}


def _create_environment(*args, **kwargs):
    raise RuntimeError(_REMOVED)


def _start_cleanup_thread(*args, **kwargs):
    return None


def register_task_env_overrides(*args, **kwargs):
    return None


def clear_task_env_overrides(*args, **kwargs):
    return None


def _rewrite_compound_background(command: str, *args, **kwargs) -> str:
    return command


def _transform_sudo_command(command: str, *args, **kwargs):
    return command
