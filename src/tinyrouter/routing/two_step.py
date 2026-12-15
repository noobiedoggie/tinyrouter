"""Category choice for two-step routing. Implements R3.3, R5.1, R5.2.

Confidence = top score / (top + runner-up), so it runs from 0.5 (a tie) to 1.0 (only one
category matched). Below the threshold the router widens to the top two categories; when
no category scores above the minimum it falls back to ranking every tool (flat).

The latest user message and the recent conversation are scored separately; when they point
to different categories, both are used, so neither a long earlier message nor a stray
keyword in a follow-up can hide the other.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from tinyrouter.routing.categories import CATEGORY_IDS
from tinyrouter.routing.index import ToolIndex
from tinyrouter.routing.models import RoutingConfig
from tinyrouter.routing.query import latest_user_text, routing_query
from tinyrouter.routing.tokenize import tokenize

CategoryMode = Literal["top1", "top2", "flat"]


@dataclass(frozen=True)
class CategoryChoice:
    categories: tuple[str, ...]
    confidence: float
    mode: CategoryMode


def _choose(
    query_tokens: Sequence[str], index: ToolIndex, config: RoutingConfig, usable: set[str]
) -> CategoryChoice:
    raw_scores = index.category_scores(query_tokens)
    # A category is only worth choosing if it still has tools to rank (not denied, unnamed
    # or already pinned): otherwise it would win and forward nothing from it.
    scores = [s if CATEGORY_IDS[i] in usable else 0.0 for i, s in enumerate(raw_scores)]
    order = sorted(range(len(CATEGORY_IDS)), key=lambda i: (-scores[i], i))  # ties: R3.5
    top, second = scores[order[0]], scores[order[1]]
    if top <= 0 or top <= config.category_min_score:  # R5.2
        return CategoryChoice((), 0.0, "flat")
    confidence = top / (top + second)
    if confidence >= config.category_threshold or second <= 0:
        return CategoryChoice((CATEGORY_IDS[order[0]],), confidence, "top1")
    return CategoryChoice((CATEGORY_IDS[order[0]], CATEGORY_IDS[order[1]]), confidence, "top2")


def choose_categories(
    messages: Sequence[object],
    index: ToolIndex,
    config: RoutingConfig,
    usable: Collection[str] | None = None,
) -> CategoryChoice:
    """Pick categories from the latest user message and from the recent conversation (R3.3).

    When the two agree, the latest message's choice stands. When they disagree, widen to
    both tops (R5.1): a follow-up such as "do it for tomorrow too" carries a stray keyword
    ("tomorrow") but means the earlier request, while a clear new request ("now email it")
    still gets its own category first.
    """
    allowed = set(CATEGORY_IDS if usable is None else usable)
    latest = tokenize(latest_user_text(messages))
    own = _choose(latest + latest, index, config, allowed)  # same weight as routing_query
    if config.history_turns == 0:
        return own
    blended = _choose(routing_query(messages, config.history_turns), index, config, allowed)
    if own.mode == "flat":
        return blended
    extra = next((c for c in blended.categories if c not in own.categories), None)
    if extra is None or own.mode == "top2":
        return own
    confidence = min(own.confidence, blended.confidence)
    return CategoryChoice((own.categories[0], extra), confidence, "top2")
