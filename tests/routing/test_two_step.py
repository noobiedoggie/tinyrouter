"""Two-step routing: category confidence, widening, flat fallback. Implements R3.4, R5.1, R5.2."""

import copy
import statistics
import time
from typing import Any

import pytest

from tests.routing.catalog import catalog
from tests.routing.helpers import tool, user
from tinyrouter.routing.budget import TokenCounter
from tinyrouter.routing.index import ToolIndexCache
from tinyrouter.routing.models import RoutingConfig, Selection
from tinyrouter.routing.select import select_tools
from tinyrouter.routing.virtual import SEARCH_TOOL_NAME


def names(selection: Selection) -> list[str]:
    return [t["function"]["name"] for t in selection.tools]  # type: ignore[index]


def real(selection: Selection) -> list[str]:
    return [n for n in names(selection) if n != SEARCH_TOOL_NAME]


def mixed_catalog() -> list[dict[str, Any]]:
    """Three clear categories plus filler, interleaved so request order hides nothing."""
    files = [
        tool("read_file", "Read the contents of a file", path={"type": "string"}),
        tool("write_file", "Write text to a file", path={"type": "string"}),
        tool("list_directory", "List the files in a folder", path={"type": "string"}),
    ]
    email = [
        tool("send_email", "Send an email message", to={"type": "string"}),
        tool("search_inbox", "Search the email inbox", query={"type": "string"}),
    ]
    calendar = [tool("create_event", "Create a calendar event", title={"type": "string"})]
    filler = [tool(f"misc_noop_{i}", f"Placeholder number {i}") for i in range(20)]
    return [*filler[:7], *email, *filler[7:14], *files, *filler[14:], *calendar]


def run(raw: list[Any], messages: list[Any], counter: TokenCounter, **config: Any) -> Selection:
    return select_tools(raw, messages, RoutingConfig(**config), ToolIndexCache(), counter)


def test_r5_1_confident_query_uses_top_category(counter: TokenCounter) -> None:
    sel = run(mixed_catalog(), [user("read the file in my folder")], counter)
    assert sel.explanation["strategy"] == "two_step"
    assert sel.explanation["category_mode"] == "top1"
    assert sel.explanation["categories"] == ["files"]
    assert {"read_file", "write_file", "list_directory"} <= set(real(sel))


def test_r5_1_unsure_query_widens_to_two(counter: TokenCounter) -> None:
    messages = [user("send the file by email")]
    sel = run(mixed_catalog(), messages, counter, category_threshold=1.0)
    assert sel.explanation["category_mode"] == "top2"
    assert set(sel.explanation["categories"]) == {"files", "email"}  # type: ignore[arg-type]
    assert {"read_file", "send_email"} <= set(real(sel))
    confident = run(mixed_catalog(), messages, counter, category_threshold=0.5)
    assert confident.explanation["category_mode"] == "top1"
    assert 0.5 <= confident.explanation["category_confidence"] <= 1  # type: ignore[operator]


def test_r5_2_no_match_falls_back_to_flat(counter: TokenCounter) -> None:
    for messages, config in [
        ([user("zzqx")], {}),
        ([user("read the file")], {"category_min_score": 1000.0}),
    ]:
        sel = run(mixed_catalog(), messages, counter, **config)
        assert sel.explanation["category_mode"] == "flat"
        assert sel.explanation["categories"] == []
        flat = run(mixed_catalog(), messages, counter, strategy="flat", **config)
        assert sel.tools == flat.tools


def test_r5_1_fill_from_other_tools_when_categories_small(counter: TokenCounter) -> None:
    sel = run(mixed_catalog(), [user("create a calendar event")], counter)
    assert sel.explanation["categories"] == ["calendar"]
    assert "create_event" in real(sel)
    assert len(real(sel)) == RoutingConfig().max_tools  # one calendar tool + 7 filled


def test_r3_4_ranking_inside_category_uses_latest_message(counter: TokenCounter) -> None:
    messages = [user("read read read the file"), user("now write it to the file")]
    sel = run(mixed_catalog(), messages, counter, max_tools=1, min_tools=1)
    assert sel.explanation["categories"] == ["files"]
    assert real(sel) == ["write_file"]


def test_flat_strategy_keeps_phase_2_explanation(counter: TokenCounter) -> None:
    sel = run(mixed_catalog(), [user("read the file")], counter, strategy="flat")
    assert sel.explanation["strategy"] == "flat_bm25"
    assert "categories" not in sel.explanation


# Realistic prompts over a realistic catalog: (prompt, expected category, acceptable tools).
TABLE: list[tuple[str, str, set[str]]] = [
    ("open the README in my project folder", "files", {"filesystem__read_file"}),
    ("commit my changes with the message fix typo", "git", {"git__git_commit"}),
    ("what's on my calendar tomorrow", "calendar", {"google-calendar__list_events"}),
    ("add a cube and a camera to the scene", "3d", {"blender__create_object"}),
    ("send an email to Sam about the launch", "email", {"gmail__send_email"}),
    (
        "open github.com in the browser and take a screenshot",
        "web",
        {"playwright__browser_navigate", "playwright__browser_take_screenshot"},
    ),
    ("search the web for the latest Python release", "search", {"brave-search__brave_web_search"}),
    ("post a message in the team channel on slack", "chat", {"slack__post_message"}),
    ("show me all tables in the database", "data", {"postgres__list_tables"}),
    ("run ls in the terminal", "system", {"shell__run_command"}),
    ("create an issue on github for the login bug", "git", {"github__create_issue"}),
    ("schedule a meeting with Ana on Friday at 3pm", "calendar", {"google-calendar__create_event"}),
    ("find unread emails from my bank", "email", {"gmail__search_emails"}),
    ("list the files in the src directory", "files", {"filesystem__list_directory"}),
    ("show the diff of my working tree", "git", {"git__git_diff"}),
    (
        "add a note about the meeting to my notion page",
        "docs",
        {"notion__update_page", "notion__create_page"},
    ),
    ("remember that my favorite color is green", "data", {"memory__create_entities"}),
    ("render the scene to an image", "3d", {"blender__render_image"}),
    ("what time is it in Tokyo", "system", {"get_current_time", "convert_timezone"}),
    ("open a pull request for my feature branch", "git", {"github__create_pull_request"}),
]


def table_hits(counter: TokenCounter, strategy: str) -> list[str]:
    misses = []
    for prompt, category, expected in TABLE:
        sel = run(catalog(), [user(prompt)], counter, strategy=strategy)
        chosen = sel.explanation.get("categories")
        right_category = strategy == "flat" or category in chosen  # type: ignore[operator]
        if not (right_category and expected & set(real(sel))):
            misses.append(f"{prompt!r}: {chosen} {real(sel)}")
    return misses


def test_r3_realistic_prompts_table(counter: TokenCounter) -> None:
    misses = table_hits(counter, "two_step")
    flat_misses = table_hits(counter, "flat")
    print(
        f"\ntwo_step {len(TABLE) - len(misses)}/{len(TABLE)}, "
        f"flat {len(TABLE) - len(flat_misses)}/{len(TABLE)}"
    )
    assert len(misses) <= 2, "\n".join(misses)


def test_r3_3_multi_turn_category_from_history(counter: TokenCounter) -> None:
    messages = [
        user("create a calendar event for the standup on Monday"),
        {"role": "assistant", "content": "Created."},
        user("do the same for the other one"),
    ]
    sel = run(catalog(), messages, counter)
    assert "calendar" in sel.explanation["categories"]  # type: ignore[operator]
    assert "google-calendar__create_event" in real(sel)


@pytest.mark.bench
def test_bench_two_step_latency_1000_tools(counter: TokenCounter) -> None:
    base = catalog()
    raw = []
    for i in range(1000):
        entry = copy.deepcopy(base[i % len(base)])
        entry["function"]["name"] += f"_{i}"
        raw.append(entry)
    cache, config = ToolIndexCache(), RoutingConfig()
    messages = [user("commit my changes with the message fix typo")]
    select_tools(raw, messages, config, cache, counter)  # build and cache the index
    times = []
    for _ in range(20):
        start = time.perf_counter()
        select_tools(raw, messages, config, cache, counter)
        times.append(time.perf_counter() - start)
    median_ms = statistics.median(times) * 1000
    print(f"\nwarm two_step select, 1000 tools: median {median_ms:.1f} ms")
    assert median_ms < 50  # R9.1


def test_cp3_unusable_categories_do_not_steer_choice(counter: TokenCounter) -> None:
    # Review finding: denied, unnamed and pinned tools still pulled the category choice.
    files = [tool(f"filesystem__op_{i}", "Work with files") for i in range(6)]
    chat = [tool(f"slack__post_{i}", "Post a message to a channel") for i in range(4)]
    email = [tool(f"gmail__send_{i}", "Send an email to the inbox") for i in range(6)]
    prompt = [user("send an email to bob saying the build is green and post it")]
    denied = run([*files, *chat, *email], prompt, counter, deny=("gmail__*",), max_tools=3)
    assert "email" not in denied.explanation["categories"]  # type: ignore[operator]
    assert "chat" in denied.explanation["categories"]  # type: ignore[operator]
    assert any(n.startswith("slack__") for n in real(denied))

    unnamed: list[Any] = [{"function": {"description": "send email inbox"}}] * 5
    sel = run([*files, *chat, *unnamed], prompt, counter, max_tools=3)
    assert "other" not in sel.explanation["categories"]  # type: ignore[operator]

    pinned = run([*files, *chat], prompt, counter, always_on=("slack__*",), max_tools=6)
    assert "chat" not in pinned.explanation["categories"]  # type: ignore[operator]


def test_r4_2_two_step_keeps_min_tools_when_flat_could(counter: TokenCounter) -> None:
    # Review finding: one large in-focus tool used the whole budget; flat fits 5 tools.
    enum_fields = {
        f"field_{i}": {"type": "string", "enum": [f"value_{j}_{i}" for j in range(6)]}
        for i in range(3)
    }
    small = [tool(f"filesystem__op{i}", "x") for i in range(6)]
    large = [tool(f"gmail__send_email_{i}", "email", **enum_fields) for i in range(2)]
    messages = [user("email inbox gmail mail"), user("do it for the report")]
    config = {"context_length": 2048}
    flat = run([*small, *large], messages, counter, strategy="flat", **config)
    two = run([*small, *large], messages, counter, **config)
    assert len(real(flat)) >= RoutingConfig().min_tools
    assert len(real(two)) >= RoutingConfig().min_tools


def test_r3_3_clear_latest_message_beats_long_history(counter: TokenCounter) -> None:
    history = "read the file in the folder, then copy the directory tree and rename the files"
    messages = [user(history), user("now send it by email to alice")]
    sel = run(catalog(), messages, counter)
    assert sel.explanation["categories"][0] == "email"  # type: ignore[index]
    assert "gmail__send_email" in real(sel)


def test_r5_1_matching_tool_outside_focus_beats_non_matching_in_focus(
    counter: TokenCounter,
) -> None:
    prompt = "send the report email to bob and also post in slack channel general"
    sel = run(catalog(), [user(prompt)], counter)
    assert {"gmail__send_email", "slack__post_message"} <= set(real(sel))


ASSISTANT_OK = {"role": "assistant", "content": "Done."}


@pytest.mark.parametrize(
    ("earlier", "latest", "needed"),
    [
        # Review finding: one stray keyword in the follow-up made it ignore the conversation.
        ("send an email to Sam about the launch", "do it for tomorrow too", "gmail__send_email"),
        ("what's the weather in Paris", "and for tomorrow too", "get_weather"),
        ("add a cube to the scene", "and the other one too, make it red", "blender__"),
        (
            "schedule a meeting with Ana on Friday",
            "send her an invite too",
            "google-calendar__create_event",
        ),
    ],
)
def test_r3_3_follow_up_with_stray_keyword_keeps_conversation(
    counter: TokenCounter, earlier: str, latest: str, needed: str
) -> None:
    sel = run(catalog(), [user(earlier), ASSISTANT_OK, user(latest)], counter)
    assert any(name.startswith(needed) for name in real(sel)), (sel.explanation, real(sel))


def test_r3_1_capital_3d_reaches_3d_category(counter: TokenCounter) -> None:
    sel = run(catalog(), [user("make a 3D model of a chair")], counter)
    assert "3d" in sel.explanation["categories"]  # type: ignore[operator]
    assert any(name.startswith("blender__") for name in real(sel))
