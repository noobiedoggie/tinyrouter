"""Hypothesis strategies for random tool lists, conversations and routing configs."""

from typing import Any

from hypothesis import strategies as st

from tinyrouter.routing.models import MIN_TOOL_BUDGET, SAFETY_MARGIN, RoutingConfig

SERVERS = ["github", "filesystem", "gmail", "slack", "browser", "blender", "git", "misc"]
VERBS = ["read", "write", "send", "create", "delete", "list", "search", "update", "run"]
NOUNS = ["file", "email", "issue", "message", "page", "mesh", "commit", "repo", "event"]
WORDS = [*VERBS, *NOUNS, "the", "a", "please", "project", "config", "today", "café", "日本"]

realistic_names = st.builds(
    lambda s, v, n: f"{s}__{v}_{n}",
    st.sampled_from(SERVERS),
    st.sampled_from(VERBS),
    st.sampled_from(NOUNS),
)
odd_names = st.text(alphabet="abcXYZ_-.:é0", min_size=0, max_size=12)
mcp_names = realistic_names.map(lambda name: f"mcp__{name}")  # Claude Code style
tool_names = st.one_of(realistic_names, realistic_names, mcp_names, odd_names)

sentences = st.lists(st.sampled_from(WORDS), min_size=0, max_size=40).map(" ".join)
descriptions = st.one_of(sentences, st.text(max_size=300))

leaf_schemas = st.fixed_dictionaries(
    {"type": st.sampled_from(["string", "integer", "boolean", "number"])},
    optional={
        "description": descriptions,
        "enum": st.lists(
            st.sampled_from(["open", "closed", "description", "x"]), min_size=1, max_size=3
        ),
        "default": st.sampled_from(["open", 1, True, "a description"]),
        "format": st.sampled_from(["date", "uri"]),
    },
)


def _extend(children: st.SearchStrategy[Any]) -> st.SearchStrategy[Any]:
    property_names = st.sampled_from(["path", "query", "description", "items", "type", "id"])
    return st.one_of(
        st.fixed_dictionaries(
            {
                "type": st.just("object"),
                "properties": st.dictionaries(property_names, children, max_size=4),
            },
            optional={
                "description": descriptions,
                "required": st.lists(property_names, max_size=2),
                "additionalProperties": st.booleans(),
            },
        ),
        st.fixed_dictionaries(
            {"type": st.just("array"), "items": children}, optional={"description": descriptions}
        ),
        st.fixed_dictionaries(
            {"anyOf": st.lists(children, min_size=1, max_size=2)},
            optional={"description": descriptions},
        ),
    )


schemas = st.recursive(leaf_schemas, _extend, max_leaves=6)

well_formed_tools = st.builds(
    lambda name, desc, params: {
        "type": "function",
        "function": {"name": name, "description": desc, "parameters": params},
    },
    tool_names,
    descriptions,
    schemas,
)
malformed_tools = st.sampled_from(
    [
        None,
        "junk",
        3,
        {},
        {"type": "function"},
        {"function": "x"},
        {"function": {"name": 7}},
        {"type": "function", "name": "misc__flat_tool"},  # flat format: name not readable
    ]
)
tool_lists = st.lists(
    st.one_of(well_formed_tools, well_formed_tools, well_formed_tools, malformed_tools),
    max_size=60,
)

user_messages = st.one_of(
    sentences.map(lambda s: {"role": "user", "content": s}),
    st.lists(sentences, max_size=3).map(
        lambda parts: {"role": "user", "content": [{"type": "text", "text": p} for p in parts]}
    ),
)
other_messages = st.sampled_from(
    [{"role": "assistant", "content": "ok"}, {"role": "system", "content": "be brief"}, "junk"]
)
conversations = st.lists(st.one_of(user_messages, other_messages), max_size=5)

patterns = st.one_of(
    realistic_names,
    st.sampled_from(SERVERS).map(lambda s: f"{s}__*"),
    st.sampled_from(["*", "search_*", "*_file", "?", "misc__*"]),
)


@st.composite
def configs(draw: st.DrawFn) -> RoutingConfig:
    min_tools = draw(st.integers(1, 5))
    context_length = draw(st.integers(256, 32768))
    # Only valid configs: the tool budget must reach MIN_TOOL_BUDGET (+1 for float rounding).
    lowest_share = max(0.01, (MIN_TOOL_BUDGET + 1) / (context_length * (1 - SAFETY_MARGIN)))
    return RoutingConfig(
        routing_enabled=draw(st.booleans() | st.just(True)),
        context_length=context_length,
        budget_share=draw(st.floats(lowest_share, 1.0)),
        min_tools=min_tools,
        max_tools=draw(st.integers(min_tools, 12)),
        always_on=tuple(draw(st.lists(patterns, max_size=2))),
        deny=tuple(draw(st.lists(patterns, max_size=2))),
        history_turns=draw(st.integers(0, 4)),
        strategy=draw(st.sampled_from(["two_step", "flat"])),
        category_threshold=draw(st.floats(0.5, 1.0)),
        category_min_score=draw(st.sampled_from([0.0, 0.0, 0.5, 5.0])),
    )


def tool_choices(raw_tools: list[Any]) -> st.SearchStrategy[object]:
    names = [
        t["function"]["name"]
        for t in raw_tools
        if isinstance(t, dict)
        and isinstance(t.get("function"), dict)
        and isinstance(t["function"].get("name"), str)
    ]
    named = (
        st.sampled_from(names).map(lambda n: {"type": "function", "function": {"name": n}})
        if names
        else st.nothing()
    )
    return st.one_of(st.sampled_from([None, "auto", "none", "required"]), named)
