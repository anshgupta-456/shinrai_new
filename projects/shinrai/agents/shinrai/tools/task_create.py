"""task_create — mint-only task creation (shinrai_calendar productivity surface).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社"""
from shinrai.tools._mint import register_mint_tool

register_mint_tool(
    action_kind="task_create",
    toolset="shinrai_calendar",
    description=(
        "Draft a NEW task/to-do item for human approval. "
        "新規タスクのドラフトを作成します（人間の承認後にのみ登録）。"
    ),
    properties={
        "title": {"type": "string", "description": "Task title."},
        "due_at": {"type": "string", "description": "Due date, ISO-8601 (optional)."},
        "assignee": {"type": "string", "description": "Assignee (optional)."},
        "notes": {"type": "string", "description": "Task details (optional)."},
    },
    required=["title"],
    title_of=lambda a: f"New task: {a.get('title', '')}",
    summary_of=lambda a: f"{a.get('title', '')}" + (f" (due {a['due_at']})" if a.get("due_at") else ""),
    emoji="✅",
)
