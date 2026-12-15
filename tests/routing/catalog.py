"""A realistic multi-server tool catalog for table-driven routing tests (our own wording).

Names follow the `server__tool` convention many MCP clients use; the last group has no
server prefix, so it exercises automatic category assignment.
"""

from typing import Any

S = {"type": "string"}

_SERVERS: dict[str, list[tuple[str, str, dict[str, Any]]]] = {
    "filesystem": [
        ("read_file", "Read the complete contents of a file from disk", {"path": S}),
        ("write_file", "Create a new file or overwrite an existing one with text", {"path": S}),
        ("edit_file", "Make line-based edits to a text file", {"path": S, "edits": S}),
        ("list_directory", "List the files and folders inside a directory", {"path": S}),
        ("create_directory", "Create a new directory, including parents", {"path": S}),
        ("move_file", "Move or rename a file or directory", {"source": S, "destination": S}),
        (
            "search_files",
            "Recursively search for files whose names match a pattern",
            {"pattern": S},
        ),
        ("get_file_info", "Get size, dates and permissions of a file", {"path": S}),
        ("directory_tree", "Show a recursive tree view of a folder", {"path": S}),
        ("read_multiple_files", "Read several files at once", {"paths": S}),
    ],
    "git": [
        ("git_status", "Show the working tree status of the repository", {"repo_path": S}),
        ("git_diff", "Show unstaged changes in the working tree", {"repo_path": S}),
        ("git_commit", "Record staged changes to the repository with a message", {"message": S}),
        ("git_add", "Stage file contents for the next commit", {"files": S}),
        ("git_log", "Show the commit history", {"repo_path": S}),
        ("git_create_branch", "Create a new branch from a base", {"branch_name": S}),
        ("git_checkout", "Switch to another branch", {"branch_name": S}),
        ("git_show", "Show the contents of a commit", {"revision": S}),
    ],
    "github": [
        ("create_issue", "Open a new issue in a GitHub repository", {"title": S, "body": S}),
        ("list_issues", "List issues in a repository with filters", {"state": S}),
        ("create_pull_request", "Open a pull request between two branches", {"head": S, "base": S}),
        ("merge_pull_request", "Merge an open pull request", {"pull_number": S}),
        ("search_repositories", "Search GitHub for repositories", {"query": S}),
        ("get_file_contents", "Get a file or folder from a GitHub repository", {"path": S}),
        ("create_repository", "Create a new GitHub repository", {"name": S}),
        ("add_issue_comment", "Comment on an issue or pull request", {"body": S}),
    ],
    "playwright": [
        ("browser_navigate", "Navigate the browser to a URL", {"url": S}),
        ("browser_click", "Click an element on the current web page", {"element": S}),
        ("browser_type", "Type text into an input on the page", {"text": S}),
        ("browser_take_screenshot", "Take a screenshot of the current page", {"filename": S}),
        ("browser_snapshot", "Capture an accessibility snapshot of the page", {}),
        ("browser_close", "Close the browser page", {}),
    ],
    "fetch": [("fetch", "Fetch a URL from the internet and return it as markdown", {"url": S})],
    "brave-search": [
        ("brave_web_search", "Search the web for pages, news and articles", {"query": S}),
        ("brave_local_search", "Search for local businesses and places", {"query": S}),
    ],
    "gmail": [
        ("send_email", "Send an email to one or more recipients", {"to": S, "subject": S}),
        ("search_emails", "Search emails in the mailbox with a query", {"query": S}),
        ("read_email", "Read the full content of an email message", {"message_id": S}),
        ("draft_email", "Create a draft email without sending it", {"to": S}),
        ("delete_email", "Delete an email message", {"message_id": S}),
    ],
    "google-calendar": [
        ("list_events", "List upcoming events in a calendar for a time range", {"time_min": S}),
        ("create_event", "Create a new calendar event with attendees", {"summary": S}),
        ("update_event", "Change the time or details of an event", {"event_id": S}),
        ("delete_event", "Delete a calendar event", {"event_id": S}),
        ("find_free_time", "Find free slots across calendars", {"time_min": S}),
    ],
    "notion": [
        ("search_pages", "Search pages and databases in the workspace", {"query": S}),
        ("create_page", "Create a new page with content", {"title": S}),
        ("update_page", "Append or change content on a page", {"page_id": S}),
        ("query_database", "Query a Notion database with filters", {"database_id": S}),
    ],
    "slack": [
        ("post_message", "Post a message to a channel", {"channel": S, "text": S}),
        ("list_channels", "List public channels in the workspace", {}),
        ("reply_to_thread", "Reply to a message thread", {"thread_ts": S}),
        ("get_channel_history", "Get recent messages from a channel", {"channel": S}),
    ],
    "postgres": [
        ("query", "Run a read-only SQL query", {"sql": S}),
        ("list_tables", "List the tables in the database", {}),
        ("describe_table", "Show the columns of a table", {"table": S}),
    ],
    "memory": [
        ("create_entities", "Store new entities and facts in the knowledge graph", {"entities": S}),
        ("search_nodes", "Search stored entities by text", {"query": S}),
        ("read_graph", "Read the whole knowledge graph", {}),
    ],
    "blender": [
        ("get_scene_info", "Get the objects, cameras and lights in the current scene", {}),
        ("create_object", "Add a primitive object such as a cube, sphere or camera", {"type": S}),
        ("set_material", "Apply a material or color to an object", {"object_name": S}),
        ("render_image", "Render the scene to an image file", {"filepath": S}),
        ("execute_blender_code", "Run Python code inside Blender", {"code": S}),
    ],
    "shell": [("run_command", "Run a command in the system shell", {"command": S})],
}

_UNPREFIXED: list[tuple[str, str, dict[str, Any]]] = [
    ("get_current_time", "Get the current time in a time zone", {"timezone": S}),
    ("convert_timezone", "Convert a time between time zones", {"time": S}),
    ("get_weather", "Get the weather forecast for a city", {"city": S}),
    ("calculate", "Evaluate a math expression", {"expression": S}),
    ("translate_text", "Translate text into another language", {"text": S}),
    ("summarize_text", "Summarize a long text", {"text": S}),
    ("run_python", "Run a Python script and return its output", {"code": S}),
    ("lint_code", "Lint source code and report problems", {"code": S}),
    ("run_tests", "Run the project's test suite", {"path": S}),
    ("format_code", "Format source code", {"code": S}),
    ("generate_image", "Generate an image from a text prompt", {"prompt": S}),
    ("unit_convert", "Convert between units of measure", {"value": S}),
]


def _entry(name: str, description: str, params: dict[str, Any]) -> dict[str, Any]:
    # Built directly: some tools have a parameter called "name", which tool() can't take.
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": dict(params),
                "required": list(params)[:1],
            },
        },
    }


def catalog() -> list[dict[str, Any]]:
    tools = [
        _entry(f"{server}__{name}", description, params)
        for server, entries in _SERVERS.items()
        for name, description, params in entries
    ]
    tools += [_entry(name, description, params) for name, description, params in _UNPREFIXED]
    return tools
