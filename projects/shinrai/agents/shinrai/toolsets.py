"""shinrai/toolsets.py — the SHINRAI toolset overlay (P4·5+).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

This module will define the shinrai_* toolsets (inbox · calendar · meetings · files ·
brain · grading · exams, composed into shinrai_god) and register the MINT-ONLY write
tools: every write tool's ONLY effect is minting an HMAC `approval_draft` via the moat
signer — the side effect physically cannot occur in the agent process (hermes hooks are
fail-open, so the moat is architectural, never a hook). Landing happens solely in Core's
verified POST /agent/approve.

P4·4 ships the empty skeleton deliberately: the assistant persona runs read-only
(memory · session_search · skills · todo) until the moat-in-the-loop step (P4·5) wires
these and mutation-proves the gate (neuter the signer → smoke must fail).
"""

# P4·5: from tools.registry import registry; registry.register("email_send_draft", ...)
SHINRAI_TOOLSETS: dict = {}
