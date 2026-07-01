"""email_send_reply_draft — mint-only reply draft (shinrai_inbox).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="email_send_reply_draft",
    toolset="shinrai_inbox",
    description=(
        "Draft a REPLY to an existing email thread for human approval. "
        "既存メールスレッドへの返信ドラフトを作成します（人間の承認後にのみ送信）。"
    ),
    properties={
        "thread_id": {"type": "string", "description": "The email thread being replied to."},
        "to": {"type": "string", "description": "Recipient address(es), comma-separated."},
        "cc": {"type": "string", "description": "CC address(es), comma-separated (optional)."},
        "subject": {"type": "string", "description": "Reply subject line."},
        "body_text": {
            "type": "string",
            "description": (
                "The reply body. LANGUAGE RULE: match the language of the ORIGINAL "
                "email you are replying to (the language the sender wrote in), NOT "
                "the UI locale and NOT necessarily the language the user used to "
                "instruct you — unless the user explicitly asked for a different "
                "reply language this turn (e.g. 'reply in English', '英語で返信して')."
            ),
        },
    },
    required=["thread_id", "to", "subject", "body_text"],
    title_of=lambda a: f"Reply: {a.get('subject', '')}",
    summary_of=lambda a: f"Reply to {a.get('to', '')} on thread {a.get('thread_id', '')}",
    emoji="📧",
)
