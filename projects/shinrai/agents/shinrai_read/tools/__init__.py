"""shinrai_read.tools — READ-class tools (import == registration).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from shinrai_read.tools import (  # noqa: F401  (import == registration)
    calendar_tools,
    doc_tools,
    email_tools,
    web_tools,
)

SHINRAI_READ_TOOL_NAMES = frozenset((
    "email_list",
    "email_search",
    "email_read",
    "calendar_list",
    "calendar_propose",
    "web_research",
    "files_list",
    "file_read",
    "brain_search",
))
