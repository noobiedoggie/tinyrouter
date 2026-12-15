"""Token estimates and the per-request tool budget. Implements R4.1, R4.2, R9.2."""

import pytest

from tests.routing.helpers import tool
from tinyrouter.errors import ConfigError
from tinyrouter.routing.budget import TokenCounter, tool_budget
from tinyrouter.routing.index import ToolIndexCache, parse_tools
from tinyrouter.routing.models import RoutingConfig


def test_r4_1_default_budget() -> None:
    assert tool_budget(RoutingConfig()) == 1105  # floor(8192 * 0.15 * 0.9)


def test_r4_2_budget_scales_with_context_and_share() -> None:
    assert tool_budget(RoutingConfig(context_length=32768, budget_share=0.25)) == 7372


def test_count_tool_is_positive_and_grows_with_text(counter: TokenCounter) -> None:
    short = counter.count_tool(tool("read_file", "Read a file"))
    long = counter.count_tool(tool("read_file", "Read a file " * 20))
    assert 0 < short < long


def test_count_tool_handles_malformed_entries(counter: TokenCounter) -> None:
    assert counter.count_tool("not a dict") > 0
    assert counter.count_tool(None) > 0


class CountingCounter(TokenCounter):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def count_tool(self, raw: object) -> int:
        self.calls += 1
        return super().count_tool(raw)


def test_r9_2_token_counts_computed_once_per_index() -> None:
    counting = CountingCounter()
    cache = ToolIndexCache()
    raw = [tool("a", "first"), tool("b", "second"), tool("c", "third")]
    index = cache.get(parse_tools(raw), counting)
    cache.get(parse_tools(raw), counting)
    assert counting.calls == 3
    assert len(index.token_counts) == 3
    assert all(n > 0 for n in index.token_counts)


@pytest.mark.parametrize(
    ("kwargs", "field"),
    [
        ({"context_length": 100}, "context_length"),
        ({"budget_share": 0}, "budget_share"),
        ({"budget_share": 1.5}, "budget_share"),
        ({"min_tools": 0}, "min_tools"),
        ({"min_tools": 5, "max_tools": 4}, "max_tools"),
        ({"history_turns": -1}, "history_turns"),
        ({"deny": "zz*"}, "deny"),  # a bare string would be read letter by letter, incl. "*"
        ({"always_on": "x"}, "always_on"),
        ({"context_length": float("inf")}, "context_length"),
        ({"context_length": 256, "budget_share": 0.2}, "budget_share"),  # tool budget < 128
        ({"max_tools": 8.5}, "max_tools"),
        ({"min_tools": "3"}, "min_tools"),
        ({"history_turns": None}, "history_turns"),
        ({"budget_share": "0.15"}, "budget_share"),
        ({"routing_enabled": "false"}, "routing_enabled"),
        ({"strategy": "fast"}, "strategy"),
        ({"strategy": 2}, "strategy"),
        ({"category_threshold": 0.4}, "category_threshold"),
        ({"category_threshold": 1.1}, "category_threshold"),
        ({"category_threshold": "0.6"}, "category_threshold"),
        ({"category_min_score": -1.0}, "category_min_score"),
        ({"category_min_score": None}, "category_min_score"),
    ],
)
def test_config_rejects_invalid_values(kwargs: dict[str, object], field: str) -> None:
    with pytest.raises(ConfigError) as exc:
        RoutingConfig(**kwargs)  # type: ignore[arg-type]
    assert field in exc.value.message
    assert exc.value.hint


def test_config_hints_are_accurate() -> None:
    with pytest.raises(ConfigError) as exc:
        RoutingConfig(category_threshold=2.0)
    assert "always widens" not in exc.value.hint
