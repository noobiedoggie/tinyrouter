"""Small builders for OpenAI-style tool definitions used across routing tests."""

from typing import Any


def tool(name: str, description: str = "", **properties: dict[str, Any]) -> dict[str, Any]:
    """Build an OpenAI `tools` entry: {"type": "function", "function": {...}}."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties)[:1],
            },
        },
    }


def user(text: str) -> dict[str, Any]:
    return {"role": "user", "content": text}
