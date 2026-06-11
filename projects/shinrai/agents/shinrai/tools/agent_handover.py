"""agent_handover — visible cross-page handoff inside ONE tenant×product ns (P9·2 mirror).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

NOT a mint tool: nothing leaves the namespace and nothing executes — the Core
BE (the only consumer of the marker frame) appends a context note into the
TARGET page agent's dock chat and surfaces the handover banner. The page key
is a fixed enum; tenant/product never appear here (the BE's ns-bound handle
is the wall — same doctrine as every store route).
"""
import json

from tools.registry import registry, tool_error, tool_result

_PAGES = ["assistant", "inbox", "calendar", "meetings", "files", "brain", "grading", "exams"]


def _agent_handover(to_page: str, reason: str, context_note: str = "") -> str:
    if to_page not in _PAGES:
        return tool_error(f"unknown page: {to_page!r} (expected one of {_PAGES})")
    reason = str(reason or "").strip()
    if not reason:
        return tool_error("reason is required")
    payload = {
        "__shinrai_handover__": True,
        "to": to_page,
        "reason": reason[:500],
        "context_note": str(context_note or "")[:2000],
    }
    return tool_result(json.dumps(payload, ensure_ascii=False))


registry.register(
    name="agent_handover",
    toolset="shinrai_mesh",
    schema={
        "name": "agent_handover",
        "description": (
            "Hand the user's ask to another SHINRAI page agent WITH context. "
            "Use when the ask belongs to a teammate's domain (see your AGENT "
            "MESH roster). The note lands in that agent's conversation; the "
            "user sees a visible handover banner. Never claim the teammate "
            "acted — this only passes context.\n"
            "他ページの担当エージェントへ文脈付きで引き継ぎます（同一テナント内のみ）。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "to_page": {
                    "type": "string",
                    "enum": _PAGES,
                    "description": "Target page agent.",
                },
                "reason": {
                    "type": "string",
                    "description": "One line: why this belongs to that agent.",
                },
                "context_note": {
                    "type": "string",
                    "description": "The context the target agent needs (≤2000 chars).",
                },
            },
            "required": ["to_page", "reason"],
        },
    },
    handler=lambda args, **kw: _agent_handover(args.get("to_page",""), args.get("reason",""), args.get("context_note","")),
    emoji="⇄",
)
