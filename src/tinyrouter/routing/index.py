"""Tool parsing, BM25 index and a content-keyed index cache. Implements R2.3, R9.2, R14."""

import hashlib
import json
import warnings
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any, cast

import bm25s  # pyright: ignore[reportMissingTypeStubs]
import numpy as np

from tinyrouter.routing.budget import TokenCounter
from tinyrouter.routing.models import JsonDict, Tool
from tinyrouter.routing.tokenize import tokenize


def _str_or_empty(value: object) -> str:
    return value if isinstance(value, str) else ""


def _parse_one(raw: object, position: int) -> Tool:
    name, description, parameters = "", "", cast(JsonDict, {})
    entry = raw  # narrowed copy; `raw` itself is stored untouched
    if isinstance(entry, dict):
        function = cast(dict[str, Any], entry).get("function")
        if isinstance(function, dict):
            fn = cast(dict[str, Any], function)
            name = _str_or_empty(fn.get("name"))
            description = _str_or_empty(fn.get("description"))
            params = fn.get("parameters")
            if isinstance(params, dict):
                parameters = cast(JsonDict, params)
    return Tool(name, description, parameters, raw, position)


def parse_tools(raw_tools: Sequence[object]) -> list[Tool]:
    """Parse an OpenAI `tools` array. Never raises: malformed entries become empty tools."""
    return [_parse_one(raw, position) for position, raw in enumerate(raw_tools)]


def _parameter_names(parameters: JsonDict) -> list[str]:
    properties = parameters.get("properties")
    if isinstance(properties, dict):
        return list(cast(dict[str, Any], properties))
    return []


def tool_tokens(tool: Tool) -> list[str]:
    # The name counts twice: it's the strongest signal of what a tool does.
    name_tokens = tokenize(tool.name)
    text = " ".join([tool.description, *_parameter_names(tool.parameters)])
    return name_tokens + name_tokens + tokenize(text)


class ToolIndex:
    """BM25 index over a fixed tool list. Scores line up with the tools' positions."""

    def __init__(self, tools: Sequence[Tool], counter: TokenCounter) -> None:
        self.size = len(tools)
        # Estimated tokens of each tool's original definition, computed once (R9.2).
        self.token_counts = tuple(counter.count_tool(tool.raw) for tool in tools)
        corpus = [tool_tokens(tool) for tool in tools]
        self._bm25: bm25s.BM25 | None = None
        if any(corpus):  # bm25s fails on an empty corpus or one with no tokens at all
            self._bm25 = bm25s.BM25()
            with warnings.catch_warnings(), np.errstate(divide="ignore", invalid="ignore"):
                warnings.simplefilter("ignore", RuntimeWarning)
                self._bm25.index(corpus, show_progress=False)  # pyright: ignore[reportUnknownMemberType]

    def scores(self, query_tokens: Sequence[str]) -> list[float]:
        if self._bm25 is None or not query_tokens:
            return [0.0] * self.size
        raw_scores: Any = self._bm25.get_scores(list(query_tokens))  # pyright: ignore[reportUnknownMemberType]
        return [float(score) for score in raw_scores]


def _content_key(tools: Sequence[Tool]) -> str:
    payload = json.dumps(
        [tool.raw for tool in tools],  # key order kept: token counts depend on it
        separators=(",", ":"),
        ensure_ascii=False,
        default=repr,
    )
    return hashlib.sha256(payload.encode("utf-8", "surrogatepass")).hexdigest()


class ToolIndexCache:
    """LRU cache of ToolIndex by tool-list content. Owned by the caller (no global state, R14)."""

    def __init__(self, max_entries: int = 32) -> None:
        self._max_entries = max_entries
        self._entries: OrderedDict[str, ToolIndex] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, tools: Sequence[Tool], counter: TokenCounter) -> ToolIndex:
        key = _content_key(tools)
        index = self._entries.get(key)
        if index is None:
            index = ToolIndex(tools, counter)
            self._entries[key] = index
            if len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
        else:
            self._entries.move_to_end(key)
        return index
