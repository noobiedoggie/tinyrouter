"""Tool parsing, BM25 index and the content-keyed index cache. Implements R2.3, R9.2, R14."""

import copy
from typing import Any

from tests.routing.helpers import tool
from tinyrouter.errors import ConfigError, DeniedToolError, TinyRouterError
from tinyrouter.routing.budget import TokenCounter
from tinyrouter.routing.index import ToolIndex, ToolIndexCache, parse_tools
from tinyrouter.routing.tokenize import tokenize


def test_errors_carry_message_and_hint() -> None:
    err = DeniedToolError("Tool 'x' is denied", hint="Remove it from deny")
    assert isinstance(err, TinyRouterError)
    assert err.message == "Tool 'x' is denied"
    assert err.hint == "Remove it from deny"
    assert str(err) == "Tool 'x' is denied"
    assert ConfigError("bad").hint == ""


def test_parse_tools_reads_openai_format() -> None:
    raw = [tool("fs__read_file", "Read a file", path={"type": "string"})]
    [parsed] = parse_tools(raw)
    assert parsed.name == "fs__read_file"
    assert parsed.description == "Read a file"
    assert parsed.parameters["properties"] == {"path": {"type": "string"}}
    assert parsed.raw is raw[0]
    assert parsed.position == 0


def test_malformed_tools_never_raise() -> None:
    raw: list[Any] = [
        "not a dict",
        {"type": "function"},
        {"type": "function", "function": "nope"},
        {"function": {"name": 42, "description": None, "parameters": "x"}},
        None,
    ]
    parsed = parse_tools(raw)
    assert [t.position for t in parsed] == [0, 1, 2, 3, 4]
    assert all(t.name == "" and t.description == "" and t.parameters == {} for t in parsed)
    assert [t.raw for t in parsed] == raw


def test_r2_3_parse_does_not_mutate_input() -> None:
    raw = [tool("a", "desc", x={"type": "string", "description": "the x"})]
    before = copy.deepcopy(raw)
    parse_tools(raw)
    assert raw == before


def test_r3_4_ranking_scores_matching_tool_highest(counter: TokenCounter) -> None:
    tools = parse_tools(
        [
            tool("gmail__send_email", "Send an email message"),
            tool("filesystem__read_file", "Read the contents of a file", path={"type": "string"}),
            tool("git__commit", "Record changes to the repository"),
        ]
    )
    index = ToolIndex(tools, counter)
    scores = index.scores(tokenize("please read the file config.yaml"))
    assert scores.index(max(scores)) == 1


def test_index_handles_empty_corpus_and_empty_query(counter: TokenCounter) -> None:
    assert ToolIndex([], counter).scores(["read"]) == []
    empty_text = ToolIndex(parse_tools([{}, {}]), counter)
    assert empty_text.scores(["read"]) == [0.0, 0.0]
    normal = ToolIndex(parse_tools([tool("read_file")]), counter)
    assert normal.scores([]) == [0.0]


def test_r9_2_index_cached_by_content(counter: TokenCounter) -> None:
    cache = ToolIndexCache()
    a = [tool("read_file", "Read a file")]
    b = copy.deepcopy(a)
    first = cache.get(parse_tools(a), counter)
    assert cache.get(parse_tools(b), counter) is first  # same content, new objects
    changed = copy.deepcopy(a)
    changed[0]["function"]["description"] = "Read a file!"
    assert cache.get(parse_tools(changed), counter) is not first


def test_r9_2_cache_is_bounded(counter: TokenCounter) -> None:
    cache = ToolIndexCache(max_entries=2)
    first = cache.get(parse_tools([tool("a")]), counter)
    cache.get(parse_tools([tool("b")]), counter)
    cache.get(parse_tools([tool("c")]), counter)  # evicts "a"
    assert cache.get(parse_tools([tool("a")]), counter) is not first
    assert len(cache) == 2


def test_r9_2_cache_key_respects_key_order(counter: TokenCounter) -> None:
    # Token counts depend on key order, so differently ordered tools must not share an index.
    cache = ToolIndexCache()
    a = [{"type": "function", "function": {"name": "x", "description": "d"}}]
    b = [{"function": {"description": "d", "name": "x"}, "type": "function"}]
    assert cache.get(parse_tools(a), counter) is not cache.get(parse_tools(b), counter)


def test_r14_1_no_module_level_mutable_state() -> None:
    import importlib
    import pkgutil

    import tinyrouter.routing as pkg

    mutable = (dict, list, set)
    offenders = [
        f"{info.name}.{name}"
        for info in pkgutil.iter_modules(pkg.__path__)
        for name, value in vars(importlib.import_module(f"{pkg.__name__}.{info.name}")).items()
        if not name.startswith("__") and isinstance(value, mutable)
    ]
    assert offenders == []


def test_r9_2_categories_cached_with_index(counter: TokenCounter) -> None:
    raw = [tool("read_file", "Read a file"), tool("send_email", "Send an email"), "junk"]
    cache = ToolIndexCache()
    index = cache.get(parse_tools(raw), counter)
    assert index.categories == (("files",), ("email",), ("other",))
    assert cache.get(parse_tools(raw), counter).categories is index.categories
