"""task_update — mint-only task update (shinrai_calendar productivity surface).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="task_update",
    toolset="shinrai_calendar",
    description=(
        "Draft an UPDATE to an existing task for human approval. "
        "既存タスクの変更ドラフトを作成します（人間の承認後にのみ反映）。"
    ),
    properties={
        "task_id": {"type": "string", "description": "The task being updated."},
        "status": {"type": "string", "description": "New status (optional)."},
        "due_at": {"type": "string", "description": "New due date, ISO-8601 (optional)."},
        "notes": {"type": "string", "description": "What changed and why."},
    },
    required=["task_id", "notes"],
    title_of=lambda a: f"Update task {a.get('task_id', '')}",
    summary_of=lambda a: a.get("notes", ""),
    emoji="✅",
)
