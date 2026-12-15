"""The virtual `search_tools` tool TinyRouter adds when it removes tools. Implements R6.1; TD-007.

Only the definition lives here; TinyRouter answers calls to it itself (Phase 6).
"""

from typing import Any

SEARCH_TOOL_NAME = "search_tools"
SEARCH_QUERY_MAX_CHARS = 500


def search_tool_definition() -> dict[str, Any]:
    """A fresh copy each time, so no caller can change a shared definition."""
    return {
        "type": "function",
        "function": {
            "name": SEARCH_TOOL_NAME,
            "description": (
                "Find more tools. Only some tools are shown; call this with a short description "
                "of what you need to get matching tools."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What the tool should do, e.g. 'create a GitHub issue'.",
                        "maxLength": SEARCH_QUERY_MAX_CHARS,
                    }
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    }
