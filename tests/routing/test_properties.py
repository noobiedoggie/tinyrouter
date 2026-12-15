"""Property tests for the routing core: CP1, CP2, CP3, CP4, CP5, CP7, CP8 (design.md section 4)."""

import dataclasses
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tests.routing.strategies import configs, conversations, tool_choices, tool_lists
from tinyrouter.errors import DeniedToolError
from tinyrouter.routing.budget import TokenCounter, tool_budget
from tinyrouter.routing.categories import CATEGORY_IDS
from tinyrouter.routing.index import ToolIndex, ToolIndexCache, parse_tools
from tinyrouter.routing.models import RoutingConfig, Selection
from tinyrouter.routing.rules import is_denied, tool_choice_name
from tinyrouter.routing.select import select_tools
from tinyrouter.routing.shorten import shorten_tool
from tinyrouter.routing.two_step import choose_categories
from tinyrouter.routing.virtual import SEARCH_TOOL_NAME, search_tool_definition

# One shared counter: loading the encoding is slow, and counting is stateless.
COUNTER = TokenCounter()


def strip_descriptions(node: Any, *, in_properties: bool = False) -> Any:
    """A tool with every description *field* removed (parameter names are kept)."""
    if isinstance(node, dict):
        return {
            key: strip_descriptions(value, in_properties=key == "properties")
            for key, value in node.items()
            if not (key == "description" and not in_properties and isinstance(value, str))
        }
    if isinstance(node, list):
        return [strip_descriptions(item) for item in node]
    return node


def is_virtual(tool: object) -> bool:
    return tool == search_tool_definition()


def name_of(tool: object) -> object:
    """Nested name, or the flat top-level one (so CP3 also sees flat-format entries)."""
    if isinstance(tool, dict) and isinstance(tool.get("function"), dict):
        return tool["function"].get("name")
    return tool.get("name") if isinstance(tool, dict) else None


@st.composite
def requests(draw: st.DrawFn) -> tuple[list[Any], list[Any], RoutingConfig, object]:
    raw = draw(tool_lists)
    return raw, draw(conversations), draw(configs()), draw(tool_choices(raw))


def route(raw: list[Any], messages: list[Any], config: RoutingConfig, choice: object) -> Selection:
    return select_tools(raw, messages, config, ToolIndexCache(), COUNTER, choice)


def route_or_denied(
    request: tuple[list[Any], list[Any], RoutingConfig, object],
) -> Selection | None:
    raw, messages, config, choice = request
    name = tool_choice_name(choice)
    if name is not None and is_denied(name, config):
        with pytest.raises(DeniedToolError):  # CP3 / R7.3
            route(raw, messages, config, choice)
        return None
    return route(raw, messages, config, choice)


@given(requests())
def test_cp1_forwarded_tools_come_from_request(request: Any) -> None:
    selection = route_or_denied(request)
    if selection is None:
        return
    originals = [strip_descriptions(t) for t in request[0]]
    for tool in selection.tools:
        assert is_virtual(tool) or strip_descriptions(tool) in originals


@given(requests())
def test_cp2_names_and_schemas_unchanged(request: Any) -> None:
    selection = route_or_denied(request)
    if selection is None:
        return
    by_name: dict[object, list[Any]] = {}
    for original in request[0]:
        by_name.setdefault(name_of(original), []).append(strip_descriptions(original))
    for tool in selection.tools:
        if is_virtual(tool):
            continue
        assert strip_descriptions(tool) in by_name[name_of(tool)]


@given(requests())
def test_cp3_denied_tool_never_forwarded(request: Any) -> None:
    selection = route_or_denied(request)
    if selection is None:
        return
    config = request[2]
    for tool in selection.tools:
        name = name_of(tool)
        assert not (isinstance(name, str) and is_denied(name, config))


@given(requests())
def test_cp4_small_tool_lists_pass_through(request: Any) -> None:
    raw, _, config, _ = request
    selection = route_or_denied(request)
    if selection is None or not raw:
        return
    # Deny fails closed: with a deny list, unnamed entries are dropped too.
    allowed = [
        t for t in parse_tools(raw) if (t.name or not config.deny) and not is_denied(t.name, config)
    ]
    cost = sum(COUNTER.count_tool(t.raw) for t in allowed)
    if not config.routing_enabled or (
        len(allowed) <= config.max_tools and cost <= tool_budget(config)
    ):
        assert list(selection.tools) == [t.raw for t in allowed]
        assert all(a is b for a, b in zip(selection.tools, (t.raw for t in allowed), strict=True))
        assert not selection.is_trimmed


@given(requests())
def test_cp5_search_tools_present_when_trimmed(request: Any) -> None:
    raw, _, config, _ = request
    selection = route_or_denied(request)
    if selection is None:
        return
    has_virtual = any(is_virtual(t) for t in selection.tools)
    app_search = [t for t in raw if name_of(t) == SEARCH_TOOL_NAME and not is_virtual(t)]
    if is_denied(SEARCH_TOOL_NAME, config):
        assert not has_virtual
        assert not any(name_of(t) == SEARCH_TOOL_NAME for t in selection.tools)
    elif app_search and config.routing_enabled:
        assert not has_virtual
        if selection.is_trimmed:  # the app's own search tool is kept instead
            assert any(name_of(t) == SEARCH_TOOL_NAME for t in selection.tools)
    elif not app_search:
        assert has_virtual == selection.is_trimmed


@given(requests())
def test_cp7_selection_fits_budget(request: Any) -> None:
    selection = route_or_denied(request)
    if selection is None or not selection.is_trimmed:
        return
    total = sum(COUNTER.count_tool(t) for t in selection.tools)
    if selection.explanation["over_budget"]:
        # Over budget only when the pinned tools can't fit even fully shortened: nothing
        # ranked was added, and shortening went all the way to level 2.
        assert selection.explanation["pinned"] != 0
        chosen = selection.explanation["chosen"]
        assert isinstance(chosen, list) and len(chosen) == selection.explanation["pinned"]
        assert selection.explanation["shorten_level"] == 2
    else:
        assert total <= tool_budget(request[2])


@given(requests())
def test_cp8_selection_is_deterministic(request: Any) -> None:
    first = route_or_denied(request)
    second = route_or_denied(request)
    assert first == second


@given(tool_lists, st.sampled_from([1, 2]))
def test_r4_3_shortening_never_increases_tokens(raw: list[Any], level: int) -> None:
    for tool in raw:
        assert COUNTER.count_tool(shorten_tool(tool, level)) <= COUNTER.count_tool(tool)


@given(requests())
def test_cp8_two_step_is_deterministic(request: Any) -> None:
    raw, messages, config, choice = request
    config = dataclasses.replace(config, strategy="two_step")
    name = tool_choice_name(choice)
    if name is not None and is_denied(name, config):
        return
    shared = ToolIndexCache()
    first = select_tools(raw, messages, config, shared, COUNTER, choice)
    reused = select_tools(raw, messages, config, shared, COUNTER, choice)
    fresh = select_tools(raw, messages, config, ToolIndexCache(), COUNTER, choice)
    assert first == reused == fresh
    assert first.explanation == fresh.explanation


@given(tool_lists, conversations, configs())
def test_r3_1_category_assignment_properties(
    raw: list[Any], messages: list[Any], config: RoutingConfig
) -> None:
    index = ToolIndex(parse_tools(raw), COUNTER)
    assert len(index.categories) == len(raw)
    for ids in index.categories:
        assert 1 <= len(ids) <= 2 and set(ids) <= set(CATEGORY_IDS)
    choice = choose_categories(messages, index, config)
    expected_count = {"top1": 1, "top2": 2, "flat": 0}[choice.mode]
    assert len(choice.categories) == expected_count
    for category in choice.categories:  # a chosen category always has tools in this request
        assert any(category in ids for ids in index.categories)
    assert choice.mode == "flat" or 0.5 <= choice.confidence <= 1
    usable = {c for ids in index.categories[: len(raw) // 2] for c in ids}
    masked = choose_categories(messages, index, config, usable)
    assert set(masked.categories) <= usable  # never a category without rankable tools
