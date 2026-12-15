"""Deny list, always-on list and tool_choice checks. Implements R7.1, R7.2, R7.3; guards CP3."""

from collections.abc import Sequence
from fnmatch import fnmatchcase
from typing import Any, cast

from tinyrouter.errors import DeniedToolError
from tinyrouter.routing.models import RoutingConfig, Tool


def matches(name: str, patterns: Sequence[str]) -> bool:
    """Case-sensitive wildcard match (`*`, `?`, `[...]`); `github__*` covers a server prefix."""
    return any(fnmatchcase(name, pattern) for pattern in patterns)


def _matching_pattern(name: str, patterns: Sequence[str]) -> str | None:
    return next((pattern for pattern in patterns if fnmatchcase(name, pattern)), None)


def is_denied(name: str, config: RoutingConfig) -> bool:
    return matches(name, config.deny)


def apply_deny(tools: Sequence[Tool], config: RoutingConfig) -> list[Tool]:
    """Drop denied tools. Fail closed: with a deny list, entries without a readable name go too."""
    if not config.deny:
        return list(tools)
    return [tool for tool in tools if tool.name and not is_denied(tool.name, config)]


def is_always_on(tool: Tool, config: RoutingConfig) -> bool:
    """Deny wins over always-on (R7.2). Unnamed (malformed) entries are never pinned."""
    return (
        bool(tool.name)
        and matches(tool.name, config.always_on)
        and not is_denied(tool.name, config)
    )


def tool_choice_name(tool_choice: object) -> str | None:
    """Name from {"type": "function", "function": {"name": "x"}} or the flat {"name": "x"}."""
    choice = tool_choice
    if not isinstance(choice, dict):
        return None
    holder = cast(dict[str, Any], choice)
    function = holder.get("function")
    if isinstance(function, dict):
        holder = cast(dict[str, Any], function)
    name = holder.get("name")
    return name if isinstance(name, str) else None


def check_tool_choice(tool_choice: object, config: RoutingConfig) -> None:
    """Raise DeniedToolError if tool_choice names a denied tool (R7.3).

    Checked even when that tool is not in the request: asking for a denied tool is the error.
    """
    name = tool_choice_name(tool_choice)
    if name is None:
        return
    pattern = _matching_pattern(name, config.deny)
    if pattern is not None:
        raise DeniedToolError(
            f"The request asks for tool '{name}', which is denied",
            hint=f"It matches the deny pattern '{pattern}'. Remove the pattern to allow it.",
        )
