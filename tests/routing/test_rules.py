"""Deny list, always-on list and tool_choice checks. Implements R7.1, R7.2, R7.3; guards CP3."""

import pytest

from tests.routing.helpers import tool
from tinyrouter.errors import DeniedToolError
from tinyrouter.routing.index import parse_tools
from tinyrouter.routing.models import RoutingConfig
from tinyrouter.routing.rules import (
    apply_deny,
    check_tool_choice,
    is_always_on,
    matches,
    tool_choice_name,
)

TOOLS = parse_tools(
    [
        tool("github__create_issue"),
        tool("github__delete_repo"),
        tool("filesystem__read_file"),
        tool("Shell_exec"),
    ]
)


def test_r7_2_matches_supports_wildcards_and_is_case_sensitive() -> None:
    assert matches("github__delete_repo", ["github__*"])
    assert matches("github__delete_repo", ["*__delete_*"])
    assert matches("read_v2", ["read_v?"])
    assert matches("tool_a", ["tool_[ab]"])
    assert not matches("Shell_exec", ["shell_*"])  # case-sensitive
    assert not matches("anything", [])


def test_r7_2_deny_removes_matching_tools() -> None:
    config = RoutingConfig(deny=("*__delete_*", "Shell_*"))
    assert [t.name for t in apply_deny(TOOLS, config)] == [
        "github__create_issue",
        "filesystem__read_file",
    ]


def test_r7_1_always_on_matching() -> None:
    config = RoutingConfig(always_on=("filesystem__*",))
    assert [t.name for t in TOOLS if is_always_on(t, config)] == ["filesystem__read_file"]


def test_r7_1_deny_wins_over_always_on() -> None:
    config = RoutingConfig(always_on=("github__*",), deny=("github__delete_repo",))
    assert not is_always_on(TOOLS[1], config)
    assert is_always_on(TOOLS[0], config)


def test_tool_choice_name_extraction() -> None:
    assert tool_choice_name({"type": "function", "function": {"name": "x"}}) == "x"
    for value in [None, "auto", "none", "required", {"type": "function"}, {"function": 3}, 7]:
        assert tool_choice_name(value) is None


def test_r7_3_tool_choice_denied_raises() -> None:
    config = RoutingConfig(deny=("github__delete_*",))
    choice = {"type": "function", "function": {"name": "github__delete_repo"}}
    with pytest.raises(DeniedToolError) as exc:
        check_tool_choice(choice, config)
    assert "github__delete_repo" in exc.value.message
    assert "github__delete_*" in exc.value.hint


def test_r7_3_tool_choice_allowed_passes() -> None:
    config = RoutingConfig(deny=("github__delete_*",))
    check_tool_choice({"type": "function", "function": {"name": "github__create_issue"}}, config)
    check_tool_choice("auto", config)
