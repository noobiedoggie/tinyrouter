"""Tool categories for two-step routing. Implements R3.1, R3.2.

The order of CATEGORIES is the tie-break everywhere, so routing stays deterministic (R3.5).
Only the keywords are scored. Descriptions are documentation: their everyday words ("list",
"like", "object") pulled tools into the wrong category. Keywords are already in tokenize()
form (lowercase single words, no stopwords); with no stemming, plurals are listed too.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from tinyrouter.routing.bm25 import Bm25
from tinyrouter.routing.models import Tool
from tinyrouter.routing.tokenize import tokenize

OTHER = "other"
# A second category is assigned when it scores at least this share of the top one.
SECOND_CATEGORY_SHARE = 0.5


@dataclass(frozen=True)
class Category:
    id: str
    description: str
    keywords: tuple[str, ...]


# fmt: off
CATEGORIES: tuple[Category, ...] = (
    Category(
        "code",
        "Write, run, test, debug and review source code and software projects.",
        (
            "code", "function", "class", "bug", "debug", "test", "tests", "compile", "build",
            "lint", "refactor", "script", "python", "javascript", "typescript", "snippet",
            "source", "stacktrace", "package", "dependency", "format", "formatter",
        ),
    ),
    Category(
        "files",
        "Read, write, move, list and search files and folders on disk.",
        (
            "file", "files", "folder", "folders", "directory", "directories", "path", "paths",
            "read", "write", "save", "move", "rename", "copy", "disk", "readme", "txt",
            "contents", "tree",
        ),
    ),
    Category(
        "git",
        "Version control: commits, branches, diffs, pull requests and repository hosting.",
        (
            "git", "commit", "commits", "branch", "branches", "merge", "diff", "repo", "repos",
            "repository", "repositories", "pull", "push", "issue", "issues", "pr", "rebase",
            "checkout", "stash", "github", "gitlab", "changes", "staged",
        ),
    ),
    Category(
        "web",
        "Browse websites, open URLs, click and fill pages, take screenshots, fetch web content.",
        (
            "web", "website", "websites", "webpage", "browser", "browse", "url", "urls", "link",
            "links", "navigate", "click", "screenshot", "html", "fetch", "download", "site",
            "tab", "scrape", "http", "https",
        ),
    ),
    Category(
        "search",
        "Search the internet and look up news, facts and answers.",
        (
            "search", "lookup", "google", "news", "internet", "online", "latest", "answer",
            "research", "articles", "bing", "brave",
        ),
    ),
    Category(
        "email",
        "Read, write, send and organise email messages and inboxes.",
        (
            "email", "emails", "mail", "mailbox", "inbox", "reply", "forward", "draft",
            "drafts", "attachment", "gmail", "outlook", "subject", "unread", "recipient",
            "recipients",
        ),
    ),
    Category(
        "calendar",
        "Meetings, events, schedules, reminders and availability.",
        (
            "calendar", "calendars", "event", "events", "meeting", "meetings", "schedule",
            "appointment", "reminder", "tomorrow", "today", "week", "availability", "invite",
            "agenda", "attendees",
        ),
    ),
    Category(
        "docs",
        "Documents, notes, wikis and pages in tools like Notion or Google Docs.",
        (
            "doc", "docs", "document", "documents", "note", "notes", "notion", "wiki", "page",
            "pages", "drive", "spreadsheet", "sheet", "slides", "workspace",
        ),
    ),
    Category(
        "chat",
        "Team chat: channels, direct messages and threads in Slack, Discord or similar.",
        (
            "chat", "slack", "discord", "channel", "channels", "message", "messages", "dm",
            "thread", "threads", "team", "teams", "mention",
        ),
    ),
    Category(
        "data",
        "Databases, SQL, tables, records, analytics, stored memory and knowledge graphs.",
        (
            "data", "database", "databases", "sql", "table", "tables", "rows", "records",
            "columns", "postgres", "sqlite", "csv", "analytics", "memory", "remember",
            "entity", "entities", "knowledge", "graph", "nodes", "observations", "relations",
        ),
    ),
    Category(
        "3d",
        "3D modelling and scenes: meshes, materials, cameras, lighting and rendering.",
        (
            "3d", "blender", "mesh", "meshes", "scene", "cube", "sphere", "camera", "material",
            "render", "animation", "texture", "vertex", "polygon", "modifier", "primitive",
        ),
    ),
    Category(
        "system",
        "Run shell commands and manage the computer: processes, terminal, time and settings.",
        (
            "shell", "terminal", "command", "commands", "execute", "process", "processes",
            "bash", "powershell", "system", "time", "timezone", "kill", "install",
        ),
    ),
    # No keywords: "other" is only the fallback, it never wins on score.
    Category("other", "Tools that fit no other category.", ()),
)
# fmt: on

CATEGORY_IDS: tuple[str, ...] = tuple(category.id for category in CATEGORIES)


# Well-known MCP servers, keyed by normalised server prefix (R3.2). Overrides assignment.
SERVER_CATEGORIES: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "filesystem": ("files",),
        "git": ("git",),
        "github": ("git", "code"),
        "gitlab": ("git", "code"),
        "playwright": ("web",),
        "puppeteer": ("web",),
        "browser": ("web",),
        "fetch": ("web",),
        "brave-search": ("search",),
        "tavily": ("search",),
        "exa": ("search",),
        "gmail": ("email",),
        "google-calendar": ("calendar",),
        "calendar": ("calendar",),
        "notion": ("docs",),
        "notionapi": ("docs",),  # the official Notion server's default name
        "gdrive": ("docs",),
        "google-drive": ("docs",),
        "slack": ("chat",),
        "discord": ("chat",),
        "postgres": ("data",),
        "sqlite": ("data",),
        "supabase": ("data",),
        "memory": ("data",),
        "blender": ("3d",),
        "shell": ("system",),
        "terminal": ("system",),
        "desktop-commander": ("system",),
        "time": ("system",),
    }
)
_PREFIX_AFFIXES = frozenset({"mcp", "server"})


def server_prefix(name: str) -> str | None:
    """Normalised MCP server prefix: `mcp__github__create_issue` -> `github`.

    Only `__` separates a server from its tool; a single `_` is too ambiguous to guess.
    Lowercased and trimmed, `_` read as `-`, and the words "mcp"/"server" dropped from the
    ends (`mcp-server-git` -> `git`, `sql-server` -> `sql`).
    """
    parts = [part.strip() for part in name.lower().split("__")]
    if parts[0] == "mcp":
        parts = parts[1:]
    if len(parts) < 2 or not parts[0] or not "".join(parts[1:]):
        return None
    words = [word for word in parts[0].replace("_", "-").split("-") if word]
    while words and words[0] in _PREFIX_AFFIXES:
        words.pop(0)
    while words and words[-1] in _PREFIX_AFFIXES:
        words.pop()
    return "-".join(words) or None


def known_server_categories(prefix: str | None) -> tuple[str, ...] | None:
    """Built-in categories for a prefix, also when it ends in a known server name:
    `claude-ai-gmail` -> gmail, `plugin-github-github` -> github (R3.2)."""
    words = prefix.split("-") if prefix else []
    for start in range(len(words)):
        found = SERVER_CATEGORIES.get("-".join(words[start:]))
        if found is not None:
            return found
    return None


def category_tokens(category: Category) -> list[str]:
    """The static document for a category: its keywords."""
    return list(category.keywords)


class CategoryIndex:
    """BM25 over the static category documents, precomputed per word.

    BM25 sums one term per query word, so a table of each keyword's 13 category scores
    gives the same result as querying the index, without a bm25s call per tool.
    """

    def __init__(self) -> None:
        documents = [category_tokens(category) for category in CATEGORIES]
        bm25 = Bm25(documents)
        vocabulary = sorted({token for document in documents for token in document})
        self._table: Mapping[str, tuple[float, ...]] = MappingProxyType(
            {token: tuple(bm25.scores([token])) for token in vocabulary}
        )

    def scores(self, query_tokens: Sequence[str]) -> list[float]:
        rows = [row for token in query_tokens if (row := self._table.get(token)) is not None]
        if not rows:
            return [0.0] * len(CATEGORIES)
        return [sum(column) for column in zip(*rows, strict=True)]


# Built once: the category documents never change, and the index is read-only.
CATEGORY_INDEX = CategoryIndex()


def top_categories(scores: list[float], share: float) -> tuple[str, ...]:
    """The best category, plus the runner-up when it reaches `share` of the best.

    Ties go to the earlier category in CATEGORIES (R3.5). No positive score gives ().
    """
    order = sorted(range(len(CATEGORIES)), key=lambda i: (-scores[i], i))
    best, runner_up = order[0], order[1]
    if scores[best] <= 0:
        return ()
    if scores[runner_up] > 0 and scores[runner_up] >= share * scores[best]:
        return (CATEGORY_IDS[best], CATEGORY_IDS[runner_up])
    return (CATEGORY_IDS[best],)


def assign_categories(
    tool: Tool, index: CategoryIndex, query_tokens: Sequence[str] | None = None
) -> tuple[str, ...]:
    """Categories from the built-in server map (R3.2), else from the tool's name (counted
    twice) and description scored against the category documents (R3.1).

    `query_tokens` lets a caller that already tokenized the tool skip doing it again.
    """
    if not tool.name:  # malformed entries are never routed by category
        return (OTHER,)
    known = known_server_categories(server_prefix(tool.name))
    if known is not None:  # R3.2: the built-in map wins over automatic assignment
        return known
    if query_tokens is None:
        name_tokens = tokenize(tool.name)
        query_tokens = name_tokens + name_tokens + tokenize(tool.description)
    chosen = top_categories(index.scores(query_tokens), SECOND_CATEGORY_SHARE)
    return chosen or (OTHER,)
