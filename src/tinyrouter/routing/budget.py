"""Token estimates for tool definitions and the per-request tool budget. Implements R4.1, R4.2."""

import json

import tiktoken

from tinyrouter.routing.models import SAFETY_MARGIN, RoutingConfig

__all__ = ["SAFETY_MARGIN", "TokenCounter", "compact_json", "tool_budget"]


def compact_json(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, default=repr)


def tool_budget(config: RoutingConfig) -> int:
    return config.tool_budget


class TokenCounter:
    """Counts tokens with tiktoken. The encoding loads on first use (first run downloads it)."""

    def __init__(self, encoding_name: str = "o200k_base") -> None:
        self._encoding_name = encoding_name
        self._encoding: tiktoken.Encoding | None = None

    def count_text(self, text: str) -> int:
        if self._encoding is None:
            self._encoding = tiktoken.get_encoding(self._encoding_name)
        return len(self._encoding.encode(text, disallowed_special=()))

    def count_tool(self, raw: object) -> int:
        return self.count_text(compact_json(raw))
