"""Tool parsing, BM25 index and a content-keyed index cache. Implements R2.3, R9.2, R14."""

import hashlib
import json
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any, cast

from tinyrouter.routing.bm25 import Bm25
from tinyrouter.routing.budget import TokenCounter
from tinyrouter.routing.categories import (
    CATEGORIES,
    CATEGORY_IDS,
    CATEGORY_INDEX,
    assign_categories,
    category_tokens,
)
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


def _tool_token_parts(tool: Tool) -> tuple[list[str], list[str], list[str]]:
    """Name, description and parameter-name tokens, each tokenized once."""
    parameters = " ".join(_parameter_names(tool.parameters))
    return tokenize(tool.name), tokenize(tool.description), tokenize(parameters)


class ToolIndex:
    """BM25 index over a fixed tool list. Scores line up with the tools' positions."""

    def __init__(self, tools: Sequence[Tool], counter: TokenCounter) -> None:
        self.size = len(tools)
        # Estimated tokens of each tool's original definition, computed once (R9.2).
        self.token_counts = tuple(counter.count_tool(tool.raw) for tool in tools)
        parts = [_tool_token_parts(tool) for tool in tools]
        # The name counts twice: it's the strongest signal of what a tool does.
        corpus = [name + name + description + params for name, description, params in parts]
        self._bm25 = Bm25(corpus)
        # Categories per tool position, assigned once per distinct tool list (R3.1, R9.2).
        self.categories = tuple(
            assign_categories(tool, CATEGORY_INDEX, name + name + description)
            for tool, (name, description, _) in zip(tools, parts, strict=True)
        )
        # Request category documents: the static document plus the text of every tool in
        # that category, so category scores reflect the tools this app actually has (R3.3).
        documents = [category_tokens(category) for category in CATEGORIES]
        for tokens, ids in zip(corpus, self.categories, strict=True):
            for category_id in ids:
                documents[CATEGORY_IDS.index(category_id)].extend(tokens)
        self._category_bm25 = Bm25(documents)
        self.category_sizes = tuple(
            sum(category.id in ids for ids in self.categories) for category in CATEGORIES
        )

    def scores(self, query_tokens: Sequence[str]) -> list[float]:
        return self._bm25.scores(query_tokens)

    def category_scores(self, query_tokens: Sequence[str]) -> list[float]:
        """BM25 score per category (CATEGORIES order); 0 for categories with no tools here."""
        scores = self._category_bm25.scores(query_tokens)
        return [
            score if size else 0.0 for score, size in zip(scores, self.category_sizes, strict=True)
        ]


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
