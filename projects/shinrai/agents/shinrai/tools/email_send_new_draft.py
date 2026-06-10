"""email_send_new_draft — mint-only new-email draft (shinrai_inbox).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="email_send_new_draft",
    toolset="shinrai_inbox",
    description=(
        "Draft a NEW outgoing email for human approval. "
        "新規メールのドラフトを作成します（人間の承認後にのみ送信）。"
    ),
    properties={
        "to": {"type": "string", "description": "Recipient address(es), comma-separated."},
        "cc": {"type": "string", "description": "CC address(es), comma-separated (optional)."},
        "subject": {"type": "string", "description": "Subject line."},
        "body_text": {"type": "string", "description": "The email body, in the recipient's language."},
    },
    required=["to", "subject", "body_text"],
    title_of=lambda a: f"New email: {a.get('subject', '')}",
    summary_of=lambda a: f"New email to {a.get('to', '')}",
    emoji="📨",
)
