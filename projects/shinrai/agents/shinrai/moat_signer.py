"""Path-bound shim to the byte-intact moat (projects/shinrai/moat/hmac/approvals.py).

NOT a copy, NOT sys.path: the byte-parity .mjs gate slices the shipped approvals.py
bytes — this shim loads THAT file so the gate keeps covering what the agent mints.
Resolved relative to __file__ (run-api-server.sh runs from the hermes dir, so cwd
is unusable). MOAT_SECRET is read by the tool handlers, never here.
"""
import importlib.util
from pathlib import Path

_MOAT_PATH = Path(__file__).resolve().parents[2] / "moat" / "hmac" / "approvals.py"
_spec = importlib.util.spec_from_file_location("shinrai_moat_approvals", _MOAT_PATH)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

sign_approval_token = _mod.sign_approval_token
verify_approval_token = _mod.verify_approval_token
APPROVAL_ACTION_KINDS = _mod.APPROVAL_ACTION_KINDS
