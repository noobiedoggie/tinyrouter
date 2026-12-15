"""Category set, automatic assignment, server map and prefix parsing. Implements R3.1, R3.2."""

import json

import pytest

from tests.routing.helpers import tool
from tinyrouter.routing.categories import (
    CATEGORIES,
    CATEGORY_IDS,
    SERVER_CATEGORIES,
    CategoryIndex,
    assign_categories,
    server_prefix,
)
from tinyrouter.routing.index import parse_tools
from tinyrouter.routing.tokenize import tokenize

EXPECTED_IDS = (
    "code", "files", "git", "web", "search", "email", "calendar",
    "docs", "chat", "data", "3d", "system", "other",
)  # fmt: skip


def test_r3_1_category_set_is_fixed_and_ordered() -> None:
    assert CATEGORY_IDS == EXPECTED_IDS
    assert tuple(c.id for c in CATEGORIES) == EXPECTED_IDS
    for category in CATEGORIES:
        assert category.id == category.id.lower() and " " not in category.id
        if category.id == "other":
            continue
        assert category.description
        assert len(category.keywords) >= 8, category.id
        assert len(set(category.keywords)) == len(category.keywords), category.id
        for keyword in category.keywords:
            assert tokenize(keyword) == [keyword], (category.id, keyword)


def categories_of(name: str, description: str = "") -> tuple[str, ...]:
    (parsed,) = parse_tools([tool(name, description)])
    return assign_categories(parsed, CategoryIndex())


@pytest.mark.parametrize(
    ("name", "description", "expected"),
    [
        ("read_file", "Read the contents of a file", {"files"}),
        ("create_pull_request", "Open a pull request on a repository", {"git", "code"}),
        ("send_email", "Send an email to a recipient", {"email"}),
        ("navigate_to_url", "Open a URL in the browser", {"web"}),
        ("create_event", "Create a calendar event", {"calendar"}),
        ("run_query", "Run a SQL query against the database", {"data"}),
    ],
)
def test_r3_1_assigns_expected_categories(name: str, description: str, expected: set[str]) -> None:
    assert categories_of(name, description)[0] in expected


def test_r3_1_at_most_two_categories() -> None:
    assert categories_of("send_email", "Send an email to a recipient") == ("email",)
    both = categories_of("commit_file", "Commit a file to the git repository")
    assert set(both) == {"git", "files"}
    long = "file git email calendar slack browser sql blender shell notion search code"
    assert 1 <= len(categories_of("do_everything", long)) <= 2


def test_r3_1_unmatched_and_malformed_tools_are_other() -> None:
    assert categories_of("zzqx", "qwv plk") == ("other",)
    malformed = parse_tools([None, "junk", {"function": {"name": 7}}, {}])
    index = CategoryIndex()
    assert [assign_categories(t, index) for t in malformed] == [("other",)] * 4
    odd = json.loads(
        '[{"type":"function","function":{"name":"\\ud800","description":"日本 café"}}]'
    )
    assert assign_categories(parse_tools(odd)[0], index) == ("other",)


def test_r3_5_assignment_is_deterministic() -> None:
    first = categories_of("commit_file", "Commit a file to the git repository")
    assert all(
        categories_of("commit_file", "Commit a file to the git repository") == first
        for _ in range(3)
    )


@pytest.mark.parametrize(
    ("name", "prefix"),
    [
        ("mcp__github__create_issue", "github"),
        ("filesystem__read_file", "filesystem"),
        ("MCP__Slack__post_message", "slack"),
        ("read_file", None),
        ("brave_web_search", None),  # single "_" is too ambiguous to guess
        ("__oops", None),
        ("mcp__", None),
        ("", None),
    ],
)
def test_r3_2_server_prefix_parsing(name: str, prefix: str | None) -> None:
    assert server_prefix(name) == prefix


@pytest.mark.parametrize(
    "raw_prefix", ["git", "Git", "mcp-server-git", "git_mcp", "git-mcp", "server-git", "GIT_SERVER"]
)
def test_r3_2_prefix_normalisation(raw_prefix: str) -> None:
    assert server_prefix(f"{raw_prefix}__status") == "git"


def test_r3_2_server_map_overrides_assignment() -> None:
    # The description says "email", but the github server is git + code.
    assert categories_of("github__notify", "Send an email notification") == ("git", "code")
    assert categories_of("mcp__blender__get_info", "Read a file") == ("3d",)
    assert categories_of("unknownserver__send_email", "Send an email")[0] == "email"


def test_r3_2_server_map_values_are_valid_ids() -> None:
    required = {
        "filesystem", "git", "github", "gitlab", "playwright", "puppeteer", "browser", "fetch",
        "brave-search", "tavily", "exa", "gmail", "google-calendar", "calendar", "notion",
        "gdrive", "google-drive", "slack", "discord", "postgres", "sqlite", "supabase",
        "memory", "blender", "shell", "terminal", "desktop-commander", "time",
    }  # fmt: skip
    assert required <= set(SERVER_CATEGORIES)
    for server, ids in SERVER_CATEGORIES.items():
        assert 1 <= len(ids) <= 2, server
        assert set(ids) <= set(CATEGORY_IDS), server
        assert server == server.lower(), server


@pytest.mark.parametrize(
    ("name", "description", "expected", "never"),
    [
        # Found by review: generic words in category documents pulled these the wrong way.
        ("search_repositories", "Search GitHub for repositories", "git", None),
        ("create_entities", "Store new entities and facts in the knowledge graph", "data", "docs"),
        ("get_weather", "Returns a JSON object with the forecast", None, "3d"),
        ("generate_image", "Generate an image with a diffusion model", None, "3d"),
        ("list_calendars", "List the user's calendars", "calendar", "files"),
        ("API-retrieve-a-page", "Retrieve a page from Notion", "docs", "code"),
        ("create_invoice", "Create an invoice via the API", None, "code"),
        ("translate_text", "Translate text like a professional", None, "docs"),
    ],
)
def test_r3_1_generic_words_do_not_mislead_assignment(
    name: str, description: str, expected: str | None, never: str | None
) -> None:
    got = categories_of(name, description)
    if expected is not None:
        assert expected in got, got
    if never is not None:
        assert never not in got, got


def test_r3_1_other_is_only_a_fallback() -> None:
    assert categories_of("list_tools", "List the available tools") == ("other",)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("sql-server__run", "sql"),  # affixes are dropped only at the ends
        ("  github  __x", "github"),
        ("mcp__claude_ai_Gmail__send", "claude-ai-gmail"),
    ],
)
def test_r3_2_prefix_edge_cases(name: str, expected: str) -> None:
    assert server_prefix(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("mcp__claude_ai_Gmail__send", ("email",)),  # Claude Code connector naming
        ("mcp__plugin_github_github__create_issue", ("git", "code")),
        ("my-server-git__status", ("git",)),
        ("mcp__notionApi__API-post-search", ("docs",)),  # official Notion server name
    ],
)
def test_r3_2_known_server_found_inside_longer_prefix(name: str, expected: tuple[str, ...]) -> None:
    assert categories_of(name, "Does something") == expected


def test_category_score_table_matches_bm25() -> None:
    from tinyrouter.routing.bm25 import Bm25
    from tinyrouter.routing.categories import category_tokens

    direct = Bm25([category_tokens(c) for c in CATEGORIES])
    table = CategoryIndex()
    for query in (["file"], ["file", "file", "git"], ["send", "email", "zzz"], []):
        assert table.scores(query) == pytest.approx(direct.scores(query), abs=1e-5)
