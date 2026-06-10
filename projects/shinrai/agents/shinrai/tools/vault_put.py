"""vault_put — mint-only file/document write into the tenant vault (shinrai_files).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="vault_put",
    toolset="shinrai_files",
    description=(
        "Draft a document write into the tenant vault for human approval. "
        "テナント保管庫へのドキュメント保存ドラフトを作成します（人間の承認後にのみ保存）。"
    ),
    properties={
        "path": {"type": "string", "description": "Vault path for the document."},
        "content_md": {"type": "string", "description": "Document content (markdown/plain text)."},
        "reason": {"type": "string", "description": "Why this write is needed."},
    },
    required=["path", "content_md", "reason"],
    title_of=lambda a: f"Vault write: {a.get('path', '')}",
    summary_of=lambda a: a.get("reason", ""),
    emoji="🗄️",
)
