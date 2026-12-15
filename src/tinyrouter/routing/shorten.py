"""Shorten tool definitions by trimming description text only. Implements R4.3, R4.4; guards CP2.

Names, types, required lists, enums, defaults and every other schema field are copied as-is.
JSON Schema keywords that hold *sub-schemas* are walked so nested descriptions shrink too,
while keys inside `properties` (parameter names, even one called "description") are never touched.
"""

import copy
import re
from types import MappingProxyType
from typing import Any, cast

ELLIPSIS = "…"
TOOL_DESCRIPTION_LIMIT = MappingProxyType({1: 160, 2: 80})
PARAMETER_DESCRIPTION_LIMIT = 80  # level 1; level 2 removes parameter descriptions

# A sentence ends at . ! or ? followed by a capitalised word, so "e.g. this" does not split.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_SCHEMA_MAPS = frozenset({"properties", "patternProperties", "definitions", "$defs"})
_SCHEMA_LISTS = frozenset({"anyOf", "oneOf", "allOf", "prefixItems"})
_SCHEMA_SINGLE = frozenset(
    {"items", "additionalItems", "additionalProperties", "not", "if", "then", "else", "contains"}
)


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit - len(ELLIPSIS)]
    space = head.rfind(" ")
    if space >= limit // 2:  # cut at a word boundary when one is reasonably close
        head = head[:space]
    return head.rstrip(" ,;:-") + ELLIPSIS


def _first_sentence(text: str) -> str:
    """First sentence; when more text followed, a trailing … marks the cut."""
    # No strip(): a leading space merges into the next token, removing it can add a token.
    first = _SENTENCE_END.split(text, maxsplit=1)[0]
    return first if first == text else first.rstrip(".") + ELLIPSIS


def _shorten_schema(node: object, level: int) -> object:
    if isinstance(node, list):
        return [_shorten_schema(item, level) for item in cast(list[object], node)]
    if not isinstance(node, dict):
        return copy.deepcopy(node)
    out: dict[str, Any] = {}
    for key, value in cast(dict[str, Any], node).items():
        if key == "description" and isinstance(value, str):
            if level == 1:
                out[key] = _cut(value, PARAMETER_DESCRIPTION_LIMIT)
            # level 2: drop it
        elif key in _SCHEMA_MAPS and isinstance(value, dict):
            schemas = cast(dict[str, object], value)
            out[key] = {name: _shorten_schema(sub, level) for name, sub in schemas.items()}
        elif key in _SCHEMA_LISTS and isinstance(value, list):
            out[key] = [_shorten_schema(sub, level) for sub in cast(list[object], value)]
        elif key in _SCHEMA_SINGLE:
            out[key] = _shorten_schema(value, level)
        else:
            out[key] = copy.deepcopy(value)
    return out


def shorten_tool(raw: object, level: int) -> Any:
    """Return a new, shorter copy of an OpenAI tool entry. Malformed entries come back as-is."""
    if level not in TOOL_DESCRIPTION_LIMIT:
        raise ValueError(f"level must be 1 or 2, got {level}")
    entry = raw
    if not isinstance(entry, dict):
        return raw
    tool = cast(dict[str, Any], entry)
    function = tool.get("function")
    if not isinstance(function, dict):
        return raw

    new_function: dict[str, Any] = {}
    for key, value in cast(dict[str, Any], function).items():
        if key == "description" and isinstance(value, str):
            new_function[key] = _cut(_first_sentence(value), TOOL_DESCRIPTION_LIMIT[level])
        elif key == "parameters":
            new_function[key] = _shorten_schema(value, level)
        else:
            new_function[key] = copy.deepcopy(value)

    out = {key: copy.deepcopy(value) for key, value in tool.items() if key != "function"}
    out["function"] = new_function
    return out
