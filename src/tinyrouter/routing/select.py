"""select_tools: decide which tools to forward for one request.

Implements R1.4, R2.1-R2.4, R3.4, R3.5, R4.2, R4.3, R6.1, R7.1-R7.3, R8.1, R8.2.
Guards CP1, CP2, CP3, CP4, CP5, CP7, CP8 (design.md section 4).

Steps (design.md section 5, "Route a chat request"):
  1. reject a denied tool_choice; drop denied tools
  2. pass through when routing is off or everything already fits
  3. rank the rest by BM25 against the latest user message (flat; two-step comes in Phase 3)
  4. pinned (always-on + tool_choice + the app's own search_tools) + top-ranked, up to max_tools
  5. fit the budget: shorten descriptions (level 1, then 2), then fill from the ranking,
     skipping any tool that doesn't fit, so one huge tool can't push out every small one
  6. add the virtual search_tools whenever routing removed something

Unnamed (malformed) entries are passed through untouched when nothing is trimmed, but are
never ranked or pinned. Denying the name search_tools also turns off the virtual one.
"""

from collections.abc import Sequence
from typing import Any, cast

from tinyrouter.routing.budget import TokenCounter, tool_budget
from tinyrouter.routing.index import ToolIndex, ToolIndexCache, parse_tools
from tinyrouter.routing.models import RoutingConfig, Selection, Tool
from tinyrouter.routing.rules import (
    apply_deny,
    check_tool_choice,
    is_always_on,
    is_denied,
    tool_choice_name,
)
from tinyrouter.routing.shorten import shorten_tool
from tinyrouter.routing.tokenize import tokenize
from tinyrouter.routing.virtual import SEARCH_TOOL_NAME, search_tool_definition


def latest_user_text(messages: Sequence[object]) -> str:
    """Text of the most recent user message (string content or its text parts)."""
    for message in reversed(messages):
        entry = message
        if not isinstance(entry, dict):
            continue
        msg = cast(dict[str, Any], entry)
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            texts: list[str] = []
            for part in cast(list[object], content):
                if isinstance(part, dict):
                    text = cast(dict[str, Any], part).get("text")
                    if cast(dict[str, Any], part).get("type") == "text" and isinstance(text, str):
                        texts.append(text)
            return " ".join(texts)
        return ""
    return ""


class _Sizer:
    """Token cost of a tool at a shortening level; level 0 reuses the index's cached counts."""

    def __init__(self, index: ToolIndex, counter: TokenCounter) -> None:
        self._index = index
        self._counter = counter
        self._forms: dict[tuple[int, int], tuple[object, int]] = {}

    def form(self, tool: Tool, level: int) -> tuple[object, int]:
        if level == 0:
            return tool.raw, self._index.token_counts[tool.position]
        key = (tool.position, level)
        if key not in self._forms:
            short = shorten_tool(tool.raw, level)
            self._forms[key] = (short, self._counter.count_tool(short))
        return self._forms[key]


def select_tools(
    raw_tools: Sequence[object],
    messages: Sequence[object],
    config: RoutingConfig,
    cache: ToolIndexCache,
    counter: TokenCounter,
    tool_choice: object = None,
) -> Selection:
    check_tool_choice(tool_choice, config)  # R7.3: raises DeniedToolError
    if not raw_tools:
        return Selection(tools=(), is_trimmed=False, explanation={"strategy": "no_tools"})

    tools = parse_tools(raw_tools)
    allowed = apply_deny(tools, config)
    base: dict[str, object] = {"denied": len(tools) - len(allowed)}

    if not config.routing_enabled:  # R8.2
        return Selection(tuple(t.raw for t in allowed), False, {**base, "strategy": "disabled"})

    index = cache.get(tools, counter)
    budget = tool_budget(config)
    full_cost = sum(index.token_counts[t.position] for t in allowed)
    if len(allowed) <= config.max_tools and full_cost <= budget:  # R8.1, CP4
        explanation = {**base, "strategy": "pass_through", "tokens": full_cost, "budget": budget}
        return Selection(tuple(t.raw for t in allowed), False, explanation)

    # Rank: BM25 on the latest user message; ties keep request order (R3.5, CP8).
    scores = index.scores(tokenize(latest_user_text(messages)))
    choice = tool_choice_name(tool_choice)
    named = [t for t in allowed if t.name]  # malformed entries never compete for a slot

    def is_pinned(t: Tool) -> bool:
        # The app's own search_tools stays so a search tool is always offered (CP5).
        return is_always_on(t, config) or t.name in (choice, SEARCH_TOOL_NAME)

    pinned = [t for t in named if is_pinned(t)]
    ranked = sorted(
        (t for t in named if not is_pinned(t)), key=lambda t: (-scores[t.position], t.position)
    )
    slots = max(0, config.max_tools - len(pinned))

    # No virtual search_tools if the app has its own, or if the user denied that name (CP3).
    search_conflict = any(t.name == SEARCH_TOOL_NAME for t in allowed)
    search_denied = is_denied(SEARCH_TOOL_NAME, config)
    virtual = None if search_conflict or search_denied else search_tool_definition()
    virtual_cost = counter.count_tool(virtual) if virtual is not None else 0
    sizer = _Sizer(index, counter)

    def cost(selected: Sequence[Tool], level: int) -> int:
        is_trimmed = len(selected) < len(allowed)
        extra = virtual_cost if is_trimmed else 0
        return sum(sizer.form(t, level)[1] for t in selected) + extra

    def fill(level: int, should_skip: bool) -> tuple[list[Tool], int] | None:
        """Add ranked tools while they fit; unless should_skip, stop at the first misfit."""
        chosen: list[Tool] = []
        dropped = 0
        for t in ranked:
            if len(chosen) == slots:
                break
            # cost() adds search_tools only while something is left out, so the full set may fit.
            if cost([*pinned, *chosen, t], level) <= budget:
                chosen.append(t)
            elif not should_skip:
                return None
            else:
                dropped += 1
        if not should_skip and cost([*pinned, *chosen], level) > budget:
            return None
        return chosen, dropped

    # Fit the budget (R4.2, R4.3, CP7): the least shortening that keeps the top-ranked tools;
    # failing that, shorten fully and skip tools too big for what's left. Pinned never drop.
    level, result = next(
        ((lvl, r) for lvl in (0, 1) if (r := fill(lvl, should_skip=False)) is not None),
        (2, None),
    )
    chosen, dropped = result or fill(2, should_skip=True) or ([], 0)
    selected = sorted([*pinned, *chosen], key=lambda t: t.position)  # original request order
    over_budget = cost(selected, level) > budget
    is_trimmed = len(selected) < len(allowed)

    forwarded: list[object] = [sizer.form(t, level)[0] for t in selected]
    if is_trimmed and virtual is not None:
        forwarded.append(virtual)  # R6.1, CP5
    explanation: dict[str, object] = {
        **base,
        "strategy": "flat_bm25",
        "candidates": len(allowed),
        "chosen": [t.name for t in selected],
        "pinned": len(pinned),
        "dropped_for_budget": dropped,
        "shorten_level": level,
        "tokens": cost(selected, level),
        "budget": budget,
        "over_budget": over_budget,
        "search_tool_conflict": search_conflict,
        "search_tool_denied": search_denied,
    }
    return Selection(tuple(forwarded), is_trimmed, explanation)
