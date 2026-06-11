"""shinrai.tools — the MINT-ONLY write tools (one module per frozen action_kind).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Importing this package registers every SHINRAI write tool (tool name ==
action_kind, 1:1 with the frozen 10-member union — invariant #2). All minting
flows through ``_mint.mint_draft``; no module here may import an I/O sink
(smtplib/imaplib/caldav/socket/...) — enforced by the mutation-proof gate.
"""
from shinrai.tools import (  # noqa: F401  (import == registration)
    agent_handover,
    calendar_create_event,
    calendar_update_event,
    email_send_new_draft,
    email_send_reply_draft,
    exam_publish,
    grading_commit,
    meeting_minutes_writeback,
    task_create,
    task_update,
    vault_put,
)

# The Core BE's mint allowlist mirror — every tool that may emit an
# approval_draft frame (== the frozen union; never widen, invariant #2).
SHINRAI_MINT_TOOL_NAMES = frozenset((
    "email_send_reply_draft",
    "email_send_new_draft",
    "calendar_create_event",
    "calendar_update_event",
    "task_create",
    "task_update",
    "meeting_minutes_writeback",
    "vault_put",
    "grading_commit",
    "exam_publish",
))
