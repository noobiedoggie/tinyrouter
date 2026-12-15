"""select_tools: pass-through, flat BM25 selection, tool_choice, budget, search_tools.

Implements R1.4, R2.1-R2.4, R3.4, R3.5, R4.2, R4.3, R6.1, R7.1, R8.1, R8.2.
"""

import json
import sys
from typing import Any

import pytest

from tests.routing.helpers import tool, user
from tinyrouter.errors import DeniedToolError
from tinyrouter.routing.budget import TokenCounter, tool_budget
from tinyrouter.routing.index import ToolIndexCache
from tinyrouter.routing.models import RoutingConfig, Selection
from tinyrouter.routing.query import latest_user_text
from tinyrouter.routing.select import select_tools
from tinyrouter.routing.virtual import SEARCH_TOOL_NAME


def names(selection: Selection) -> list[str]:
    return [t["function"]["name"] for t in selection.tools]  # type: ignore[index]


def catalog(n: int) -> list[dict[str, Any]]:
    """n filler tools plus a few recognisable ones in the middle."""
    tools = [tool(f"misc__noop_{i}", f"Placeholder number {i}") for i in range(n)]
    tools[n // 2] = tool("filesystem__read_file", "Read a file from disk", path={"type": "string"})
    tools[n // 3] = tool("gmail__send_email", "Send an email", to={"type": "string"})
    return tools


@pytest.fixture(autouse=True, params=["flat", "two_step"])
def strategy(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Every example test here runs under both strategies (Phase 3, R5)."""
    monkeypatch.setattr(sys.modules[__name__], "STRATEGY", request.param)
    return request.param


STRATEGY = "flat"


def run(
    raw: list[Any],
    messages: list[Any],
    counter: TokenCounter,
    cache: ToolIndexCache,
    tool_choice: object = None,
    **config: Any,
) -> Selection:
    config.setdefault("strategy", STRATEGY)
    return select_tools(raw, messages, RoutingConfig(**config), cache, counter, tool_choice)


# --- pass-through (Task 5) -------------------------------------------------------------


def test_r1_4_no_tools_passes_through(counter: TokenCounter, cache: ToolIndexCache) -> None:
    sel = run([], [user("hi")], counter, cache)
    assert sel.tools == () and not sel.is_trimmed


def test_r8_1_small_tool_list_passes_through(counter: TokenCounter, cache: ToolIndexCache) -> None:
    raw = [tool("a", "first"), tool("b", "second")]
    sel = run(raw, [user("anything")], counter, cache)
    assert list(sel.tools) == raw
    assert all(out is original for out, original in zip(sel.tools, raw, strict=True))
    assert not sel.is_trimmed
    assert SEARCH_TOOL_NAME not in names(sel)


def test_r8_2_routing_disabled_passes_through(counter: TokenCounter, cache: ToolIndexCache) -> None:
    raw = catalog(40)
    sel = run(raw, [user("read a file")], counter, cache, routing_enabled=False, deny=("gmail__*",))
    assert names(sel) == [
        t["function"]["name"] for t in raw if t["function"]["name"] != "gmail__send_email"
    ]
    assert not sel.is_trimmed


def test_r7_2_deny_applies_even_in_pass_through(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    raw = [tool("a"), tool("danger__rm")]
    sel = run(raw, [user("x")], counter, cache, deny=("danger__*",))
    assert names(sel) == ["a"]
    assert not sel.is_trimmed  # deny removal alone does not add search_tools


# --- selection (Task 6) ----------------------------------------------------------------


def test_r3_4_ranking_prefers_matching_tool(counter: TokenCounter, cache: ToolIndexCache) -> None:
    sel = run(catalog(60), [user("please read the file config.yaml")], counter, cache)
    assert "filesystem__read_file" in names(sel)
    assert sel.is_trimmed
    assert names(sel)[-1] == SEARCH_TOOL_NAME
    assert len(names(sel)) <= 8 + 1


def test_r2_1_selected_tools_keep_original_order(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    sel = run(catalog(60), [user("read file and send email")], counter, cache)
    real = names(sel)[:-1]
    positions = {t["function"]["name"]: i for i, t in enumerate(catalog(60))}
    assert real == sorted(real, key=positions.__getitem__)


def test_r3_3_query_uses_latest_user_message(counter: TokenCounter, cache: ToolIndexCache) -> None:
    messages = [
        user("send an email"),
        {"role": "assistant", "content": "ok"},
        user("read the file"),
    ]
    sel = run(catalog(60), messages, counter, cache, max_tools=3)
    assert "filesystem__read_file" in names(sel)


def test_r3_3_latest_user_text_handles_content_parts() -> None:
    parts = [
        {"type": "text", "text": "read"},
        {"type": "image_url"},
        {"type": "text", "text": "file"},
    ]
    assert latest_user_text([{"role": "user", "content": parts}]) == "read file"
    assert latest_user_text([{"role": "system", "content": "x"}]) == ""
    assert latest_user_text(["junk", None]) == ""


def test_r3_5_no_user_message_ranks_by_original_order(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    raw = catalog(30)
    sel = run(raw, [], counter, cache, max_tools=3)
    assert names(sel)[:-1] == [t["function"]["name"] for t in raw[:3]]


def test_r2_4_tool_choice_tool_kept(counter: TokenCounter, cache: ToolIndexCache) -> None:
    choice = {"type": "function", "function": {"name": "misc__noop_7"}}
    sel = run(catalog(60), [user("read the file")], counter, cache, tool_choice=choice, max_tools=3)
    assert "misc__noop_7" in names(sel)
    assert "filesystem__read_file" in names(sel)


@pytest.mark.parametrize("choice", [None, "auto", "none", "required"])
def test_r2_4_generic_tool_choice_has_no_effect(
    choice: object, counter: TokenCounter, cache: ToolIndexCache
) -> None:
    base = run(catalog(60), [user("read the file")], counter, cache)
    assert names(run(catalog(60), [user("read the file")], counter, cache, choice)) == names(base)


def test_r7_3_denied_tool_choice_raises(counter: TokenCounter, cache: ToolIndexCache) -> None:
    choice = {"type": "function", "function": {"name": "gmail__send_email"}}
    with pytest.raises(DeniedToolError):
        run(catalog(60), [user("x")], counter, cache, tool_choice=choice, deny=("gmail__*",))


def test_r7_1_always_on_kept_and_counted(counter: TokenCounter, cache: ToolIndexCache) -> None:
    sel = run(
        catalog(60), [user("read the file")], counter, cache, always_on=("gmail__*",), max_tools=3
    )
    assert "gmail__send_email" in names(sel)
    assert len(names(sel)) - 1 <= 3  # always-on counts toward max_tools


def test_r4_2_selection_fits_budget(counter: TokenCounter, cache: ToolIndexCache) -> None:
    wordy = [tool(f"svc__op_{i}", "Does a thing. " + "Very long detail. " * 60) for i in range(30)]
    config = {"context_length": 4096, "budget_share": 0.1}
    sel = run(wordy, [user("op")], counter, cache, **config)
    total = sum(counter.count_tool(t) for t in sel.tools)
    assert total <= tool_budget(RoutingConfig(**config))
    assert sel.explanation["shorten_level"] in (1, 2)
    assert not sel.explanation["over_budget"]


def test_cp7_pinned_over_budget_is_flagged(counter: TokenCounter, cache: ToolIndexCache) -> None:
    huge = [
        tool(f"big__t{i}", "x", **{f"p{j}": {"type": "string"} for j in range(80)})
        for i in range(12)
    ]
    sel = run(huge, [user("x")], counter, cache, always_on=("big__*",), context_length=1024)
    assert sel.explanation["over_budget"]
    real = [n for n in names(sel) if n != SEARCH_TOOL_NAME]
    assert len(real) == 12  # pinned tools are never dropped, even past max_tools


def test_cp5_app_search_tools_wins_over_virtual(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    # The query doesn't match the app's search tool, so ranking alone would drop it (CP5).
    raw = [*catalog(40), tool(SEARCH_TOOL_NAME, "App's own search", q={"type": "string"})]
    sel = run(raw, [user("placeholder 3")], counter, cache)
    found = [t for t in sel.tools if t["function"]["name"] == SEARCH_TOOL_NAME]  # type: ignore[index]
    assert sel.is_trimmed
    assert len(found) == 1 and found[0] is raw[-1]
    assert sel.explanation["search_tool_conflict"]


def test_r4_2_big_top_ranked_tool_does_not_starve_selection(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    huge_enum = {"type": "string", "enum": [f"value_{i}" for i in range(600)]}
    raw = [tool("read_file", "Read a file", mode=huge_enum)]
    raw += [tool(f"read_thing_{i}", "read") for i in range(10)]
    sel = run(raw, [user("read file")], counter, cache)
    real = [n for n in names(sel) if n != SEARCH_TOOL_NAME]
    assert len(real) >= RoutingConfig().min_tools  # small tools that fit are still sent
    assert not sel.explanation["over_budget"]


def test_r4_2_small_budget_still_sends_a_real_tool(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    # Budget 138: search_tools (~89) + one ~30-token tool fits; don't count search_tools twice.
    raw = [tool(f"t{i}", "thing") for i in range(12)]
    sel = run(raw, [user("thing")], counter, cache, context_length=1024)
    assert [n for n in names(sel) if n != SEARCH_TOOL_NAME]
    assert not sel.explanation["over_budget"]


def wide_tool(name: str) -> dict[str, Any]:
    param = {"type": "string", "description": "long param description words " * 4}
    return tool(name, "Pinned.", **{f"p{i}": dict(param) for i in range(45)})


def test_r4_3_tool_that_fits_shortened_is_not_over_budget(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    # ~1250 tokens raw, ~1020 at level 1: fits the 1105 budget once shortened.
    raw = [wide_tool("pinned_tool"), tool("r", "r")]
    sel = run(raw, [user("r")], counter, cache, always_on=("pinned_tool",))
    assert not sel.explanation["over_budget"]
    assert sum(counter.count_tool(t) for t in sel.tools) <= tool_budget(RoutingConfig())
    unpinned = run([wide_tool("alpha"), tool("r", "r")], [user("alpha")], counter, cache)
    assert "alpha" in names(unpinned)  # the top-ranked tool is kept, shortened


def test_lone_surrogate_in_tool_text_does_not_crash(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    raw = json.loads('[{"type":"function","function":{"name":"a","description":"x\\ud800"}}]')
    assert run(raw, [user("x")], counter, cache).tools == tuple(raw)


def test_cp3_unnamed_tool_is_dropped_when_deny_is_set(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    # Fail closed: a flat (Responses-style) entry has no name we can check against deny.
    flat = {"type": "function", "name": "danger__rm", "parameters": {}}
    sel = run([flat, tool("ok")], [user("x")], counter, cache, deny=("danger__*",))
    assert flat not in sel.tools
    assert run([flat, tool("ok")], [user("x")], counter, cache).tools[0] is flat  # no deny


def test_r7_3_flat_tool_choice_is_checked(counter: TokenCounter, cache: ToolIndexCache) -> None:
    choice = {"type": "function", "name": "danger__rm"}
    with pytest.raises(DeniedToolError):
        run(catalog(5), [user("x")], counter, cache, tool_choice=choice, deny=("danger__*",))


def test_malformed_entries_are_never_ranked_or_pinned(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    raw: list[Any] = ["junk", None, {"function": "x"}, *[tool(f"t{i}") for i in range(20)]]
    sel = run(raw, [user("zzz")], counter, cache)  # all scores tie at 0
    assert sel.is_trimmed
    assert all(isinstance(t, dict) and isinstance(t.get("function"), dict) for t in sel.tools)
    pinned_all = run(raw[:13], [user("zzz")], counter, cache, always_on=("*",))
    assert "junk" not in pinned_all.tools and None not in pinned_all.tools


def test_cp3_denied_search_tools_name_blocks_virtual(
    counter: TokenCounter, cache: ToolIndexCache
) -> None:
    # Found by test_cp3 (Hypothesis): deny=("search_*",) must also block the virtual tool.
    sel = run(catalog(40), [user("read the file")], counter, cache, deny=("search_*",))
    assert sel.is_trimmed
    assert SEARCH_TOOL_NAME not in names(sel)
    assert sel.explanation["search_tool_denied"]


def test_r3_5_selection_is_deterministic(counter: TokenCounter) -> None:
    raw = catalog(80)
    first = run(raw, [user("read the file")], counter, ToolIndexCache())
    second = run(raw, [user("read the file")], counter, ToolIndexCache())
    assert first == second
