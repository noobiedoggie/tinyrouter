"""Routing query from the latest user message plus recent turns. Implements R3.3."""

from collections import Counter
from typing import Any

import pytest

from tests.routing.helpers import user
from tinyrouter.routing.query import latest_user_text, routing_query


def conversation() -> list[Any]:
    return [
        {"role": "system", "content": "systemword"},
        user("alpha"),
        {"role": "assistant", "content": "assistantword"},
        user("bravo"),
        {"role": "tool", "content": "toolword", "tool_call_id": "1"},
        user("charlie"),
        user("delta"),
        {"role": "assistant", "content": [{"type": "text", "text": "assistantpart"}]},
        user("echo"),
    ]


def test_r3_3_latest_message_weighted_twice() -> None:
    assert Counter(routing_query([user("read the file")], history_turns=3)) == Counter(
        {"read": 2, "file": 2}
    )


@pytest.mark.parametrize(
    ("turns", "expected"),
    [
        (0, {"echo": 2}),
        (1, {"echo": 2, "delta": 1}),
        (3, {"echo": 2, "delta": 1, "charlie": 1, "bravo": 1}),
        (10, {"echo": 2, "delta": 1, "charlie": 1, "bravo": 1, "alpha": 1}),
    ],
)
def test_r3_3_history_window_limits_turns(turns: int, expected: dict[str, int]) -> None:
    assert Counter(routing_query(conversation(), history_turns=turns)) == Counter(expected)


def test_r3_3_skips_non_user_messages() -> None:
    tokens = set(routing_query(conversation(), history_turns=10))
    assert not tokens & {"systemword", "assistantword", "toolword", "assistantpart"}


def test_r3_3_content_parts_and_malformed_messages() -> None:
    parts = {
        "role": "user",
        "content": [
            {"type": "text", "text": "open"},
            {"type": "image_url", "image_url": {"url": "x"}},
            {"type": "text", "text": 5},
            "junk",
        ],
    }
    messages: list[Any] = [None, "junk", {"role": "user"}, {"role": "user", "content": 7}, parts]
    assert Counter(routing_query(messages, history_turns=3)) == Counter({"open": 2})
    assert routing_query([], history_turns=3) == []
    assert latest_user_text(messages) == "open"
