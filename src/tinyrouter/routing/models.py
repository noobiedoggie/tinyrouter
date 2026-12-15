"""Data models for the routing core. Implements R2.3, R4.1, R4.2, R14.1."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any, cast

from tinyrouter.errors import ConfigError

JsonDict = dict[str, Any]

# Token counts are estimates for non-OpenAI models, so keep 10% spare (TD-007).
SAFETY_MARGIN = 0.10
STRATEGIES = ("two_step", "flat")
# Room for the virtual search_tools (~90 tokens) plus at least one small tool.
MIN_TOOL_BUDGET = 128


@dataclass(frozen=True)
class Tool:
    """One entry of a request's `tools` array. `raw` is the original object, never mutated."""

    name: str
    description: str
    parameters: JsonDict
    raw: object
    position: int


@dataclass(frozen=True)
class RoutingConfig:
    routing_enabled: bool = True
    context_length: int = 8192
    budget_share: float = 0.15
    min_tools: int = 3
    max_tools: int = 8
    always_on: tuple[str, ...] = ()
    deny: tuple[str, ...] = ()
    history_turns: int = 3
    strategy: str = "two_step"  # "two_step" (category first, R3) or "flat" (BM25 over all)
    category_threshold: float = 0.6  # below this confidence, widen to the top 2 (R5.1)
    category_min_score: float = 0.0  # top category at or below this -> flat ranking (R5.2)

    @property
    def tool_budget(self) -> int:
        """Tokens the forwarded tool definitions may use (R4.2)."""
        return math.floor(self.context_length * self.budget_share * (1 - SAFETY_MARGIN))

    def __post_init__(self) -> None:
        # Runtime type checks: config files and callers can pass the wrong types.
        for name in ("always_on", "deny"):
            value: object = getattr(self, name)
            if not isinstance(value, tuple) or not all(
                isinstance(p, str) for p in cast(tuple[object, ...], value)
            ):
                raise ConfigError(
                    f"{name} must be a list of name patterns, got {value!r}",
                    hint=f'Write it as a list, e.g. {name} = ["github__*"].',
                )
        defaults = {f.name: f.default for f in fields(self)}
        for name in ("context_length", "min_tools", "max_tools", "history_turns"):
            value = cast(object, getattr(self, name))
            if not isinstance(value, int) or isinstance(value, bool):
                raise ConfigError(
                    f"{name} must be a whole number, got {value!r}",
                    hint=f"Use a whole number, e.g. {name} = {defaults[name]}.",
                )
        share = cast(object, self.budget_share)
        if not isinstance(share, int | float) or isinstance(share, bool):
            raise ConfigError(
                f"budget_share must be a number, got {share!r}",
                hint="Use a fraction such as 0.15 (15% of the context for tools).",
            )
        if not isinstance(cast(object, self.routing_enabled), bool):
            raise ConfigError(
                f"routing_enabled must be true or false, got {self.routing_enabled!r}",
                hint="Use routing_enabled = true (the default) or false.",
            )
        if self.context_length < 256:
            raise ConfigError(
                f"context_length must be at least 256, got {self.context_length}",
                hint="Set context_length to your model's context window, e.g. 8192.",
            )
        if not 0 < self.budget_share <= 1:
            raise ConfigError(
                f"budget_share must be in (0, 1], got {self.budget_share}",
                hint="Use a fraction such as 0.15 (15% of the context for tools).",
            )
        if self.tool_budget < MIN_TOOL_BUDGET:
            raise ConfigError(
                f"context_length x budget_share leaves only {self.tool_budget} tokens for tools "
                f"(minimum {MIN_TOOL_BUDGET}); raise budget_share or context_length",
                hint="With an 8192-token context the default budget_share 0.15 gives 1105 tokens.",
            )
        if self.min_tools < 1:
            raise ConfigError(
                f"min_tools must be at least 1, got {self.min_tools}",
                hint="Use min_tools = 3 (the default).",
            )
        if self.max_tools < self.min_tools:
            raise ConfigError(
                f"max_tools ({self.max_tools}) must be >= min_tools ({self.min_tools})",
                hint="Raise max_tools or lower min_tools.",
            )
        if self.history_turns < 0:
            raise ConfigError(
                f"history_turns must be >= 0, got {self.history_turns}",
                hint="Use history_turns = 3 (the default).",
            )
        if self.strategy not in STRATEGIES:
            raise ConfigError(
                f"strategy must be one of {', '.join(STRATEGIES)}, got {self.strategy!r}",
                hint='Use strategy = "two_step" (the default) or "flat".',
            )
        for name in ("category_threshold", "category_min_score"):
            value = cast(object, getattr(self, name))
            if not isinstance(value, int | float) or isinstance(value, bool):
                raise ConfigError(
                    f"{name} must be a number, got {value!r}",
                    hint=f"Use a number, e.g. {name} = {defaults[name]}.",
                )
        if not 0.5 <= self.category_threshold <= 1:
            raise ConfigError(
                f"category_threshold must be in [0.5, 1], got {self.category_threshold}",
                hint="Use 0.6 (the default); higher values widen to two categories more often.",
            )
        if not 0 <= self.category_min_score < math.inf:
            raise ConfigError(
                f"category_min_score must be >= 0, got {self.category_min_score}",
                hint="Use 0.0 (the default): fall back to flat only when nothing matches.",
            )


@dataclass(frozen=True)
class Selection:
    """What to forward. `tools` are the dicts to put in the request's `tools` array."""

    tools: tuple[object, ...]
    is_trimmed: bool
    explanation: Mapping[str, object] = field(default_factory=lambda: dict[str, object]())
