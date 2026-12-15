"""Routing queries built from the conversation. Implements R3.3.

Only user messages count. Assistant, system and tool messages are mostly tool output and
instructions, which would pull category scoring the wrong way.
"""

from collections.abc import Iterator, Sequence
from itertools import islice
from typing import Any, cast

from tinyrouter.routing.tokenize import tokenize


def _user_text(message: object) -> str | None:
    """Text of a user message (string content or its text parts); None for other messages."""
    entry = message
    if not isinstance(entry, dict):
        return None
    msg = cast(dict[str, Any], entry)
    if msg.get("role") != "user":
        return None
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts: list[str] = []
        for part in cast(list[object], content):
            if isinstance(part, dict):
                fields = cast(dict[str, Any], part)
                text = fields.get("text")
                if fields.get("type") == "text" and isinstance(text, str):
                    texts.append(text)
        return " ".join(texts)
    return ""


def _user_texts_newest_first(messages: Sequence[object]) -> Iterator[str]:
    for message in reversed(messages):
        text = _user_text(message)
        if text is not None:
            yield text


def latest_user_text(messages: Sequence[object]) -> str:
    """Text of the most recent user message, or "" when there is none."""
    return next(_user_texts_newest_first(messages), "")


def routing_query(messages: Sequence[object], history_turns: int) -> list[str]:
    """Latest user message tokens twice, plus up to `history_turns` earlier user messages once."""
    texts = list(islice(_user_texts_newest_first(messages), history_turns + 1))
    if not texts:
        return []
    latest = tokenize(texts[0])
    return latest + latest + [token for text in texts[1:] for token in tokenize(text)]
