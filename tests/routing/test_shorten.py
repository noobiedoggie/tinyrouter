"""Description shortening. Implements R4.3, R4.4; guards CP2."""

import copy
from typing import Any

from tinyrouter.routing.budget import TokenCounter
from tinyrouter.routing.shorten import shorten_tool

LONG = (
    "Search the issue tracker for issues matching a query. Supports filters by label, "
    "assignee, milestone and state, and returns paginated results with full metadata."
)


def big_tool() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "github__search_issues",
            "description": LONG,
            "parameters": {
                "type": "object",
                "description": "Search parameters. " * 10,
                "properties": {
                    # A *parameter* literally named "description": its name and schema must survive.
                    "description": {"type": "string", "description": "Issue body text " * 10},
                    "state": {
                        "type": "string",
                        "enum": ["open", "closed"],
                        "default": "open",
                        "description": "Issue state filter " * 8,
                    },
                    "labels": {
                        "type": "array",
                        "items": {"type": "string", "description": "A label name " * 10},
                    },
                    "page": {
                        "anyOf": [
                            {"type": "integer", "description": "Page number " * 10},
                            {"type": "null"},
                        ]
                    },
                },
                "required": ["description"],
                "additionalProperties": False,
            },
        },
    }


def strip_descriptions(node: Any, *, in_properties: bool = False) -> Any:
    """Remove every description *field* (not parameters named 'description') for comparison."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "description" and not in_properties and isinstance(value, str):
                continue
            out[key] = strip_descriptions(value, in_properties=key == "properties")
        return out
    if isinstance(node, list):
        return [strip_descriptions(item) for item in node]
    return node


def test_r4_3_level_1_shortens_descriptions() -> None:
    out = shorten_tool(big_tool(), level=1)
    fn = out["function"]
    assert fn["description"] == (
        "Search the issue tracker for issues matching a query…"  # first sentence, cut marked
    )
    state = fn["parameters"]["properties"]["state"]
    assert len(state["description"]) <= 80
    assert state["description"].endswith("…")
    assert len(fn["parameters"]["properties"]["labels"]["items"]["description"]) <= 80
    assert len(fn["parameters"]["properties"]["page"]["anyOf"][0]["description"]) <= 80


def test_r4_3_level_2_removes_parameter_descriptions() -> None:
    out = shorten_tool(big_tool(), level=2)
    fn = out["function"]
    assert len(fn["description"]) <= 80
    assert "description" not in fn["parameters"]
    assert "description" not in fn["parameters"]["properties"]["state"]
    assert "description" not in fn["parameters"]["properties"]["labels"]["items"]


def test_r4_4_schema_structure_is_untouched() -> None:
    original = big_tool()
    for level in (1, 2):
        out = shorten_tool(original, level=level)
        assert strip_descriptions(out) == strip_descriptions(original)
        # The parameter named "description" keeps its name and type.
        props = out["function"]["parameters"]["properties"]
        assert props["description"]["type"] == "string"
        assert out["function"]["parameters"]["required"] == ["description"]
        assert out["function"]["name"] == "github__search_issues"


def test_r2_3_input_is_not_mutated() -> None:
    original = big_tool()
    before = copy.deepcopy(original)
    shorten_tool(original, level=1)
    shorten_tool(original, level=2)
    assert original == before


def test_r4_3_shortening_never_increases_tokens(counter: TokenCounter) -> None:
    original = big_tool()
    base = counter.count_tool(original)
    level_1 = counter.count_tool(shorten_tool(original, level=1))
    level_2 = counter.count_tool(shorten_tool(original, level=2))
    assert level_2 <= level_1 < base


def test_r4_3_short_text_is_left_alone() -> None:
    small = {"type": "function", "function": {"name": "x", "description": "Short."}}
    assert shorten_tool(small, level=1) == small


def test_r4_3_cut_does_not_split_words() -> None:
    out = shorten_tool(big_tool(), level=1)
    text = out["function"]["parameters"]["properties"]["state"]["description"]
    assert text.endswith("filter…") or text.endswith("state…") or text.endswith("Issue…")


def test_malformed_tools_are_returned_unchanged() -> None:
    for raw in ["not a dict", None, {"type": "function"}, {"function": "nope"}]:
        assert shorten_tool(raw, level=2) == raw


def test_r4_3_first_sentence_ignores_abbreviations() -> None:
    raw = {
        "type": "function",
        "function": {"name": "x", "description": "Use e.g. this tool. More."},
    }
    assert shorten_tool(raw, level=1)["function"]["description"] == "Use e.g. this tool…"


def test_r4_3_single_sentence_is_not_marked() -> None:
    raw = {"type": "function", "function": {"name": "x", "description": "Read a file."}}
    assert shorten_tool(raw, level=1)["function"]["description"] == "Read a file."


def test_r4_3_leading_space_is_kept() -> None:
    # Stripping it would change how tiktoken merges tokens and can add one (round-2 review).
    raw = {"type": "function", "function": {"name": "n", "description": " ,. x"}}
    assert shorten_tool(raw, level=1)["function"]["description"] == " ,. x"
