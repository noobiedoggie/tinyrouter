"""Collect real tool lists from pinned MCP servers into `bench/data/servers/<id>.json`.

Each server is started over stdio with no real credentials (dummy values only), asked for
`tools/list`, then stopped. Only well-known, permissively licensed servers are listed here;
others are copied from source by hand (`method: "source"`). Implements R13.1, R13.4.

Run: uv run python -m bench.collect_tools [server_id ...]
"""

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SERVERS_DIR = Path(__file__).parent / "data" / "servers"
TIMEOUT_S = 180  # the first npx/uvx run downloads the package
PROTOCOL_VERSION = "2025-06-18"
WORKDIR = "{workdir}"  # replaced by a fresh empty temp dir


@dataclass(frozen=True)
class Server:
    id: str  # also the tool-name prefix in the catalogs
    command: tuple[str, ...]
    license: str
    source_url: str
    env: dict[str, str] = field(default_factory=dict)


def _npx(package: str, *args: str) -> tuple[str, ...]:
    return ("npx", "-y", package, *args)


def _uvx(package: str, *args: str) -> tuple[str, ...]:
    return ("uvx", package, *args)


# Dummy AWS credentials, and no shared config files, so a real profile is never read.
_AWS_ENV = {
    "AWS_REGION": "us-east-1",
    "AWS_ACCESS_KEY_ID": "dummy",
    "AWS_SECRET_ACCESS_KEY": "dummy",
    "AWS_SHARED_CREDENTIALS_FILE": "nul",
    "AWS_CONFIG_FILE": "nul",
    "FASTMCP_LOG_LEVEL": "ERROR",
}
MCP_REPO = "https://github.com/modelcontextprotocol/servers"
MCP_ARCHIVED = "https://github.com/modelcontextprotocol/servers-archived"

SERVERS: tuple[Server, ...] = (
    Server(
        "filesystem",
        _npx("@modelcontextprotocol/server-filesystem@2.4.3", WORKDIR),
        "MIT",
        MCP_REPO,
    ),
    Server("memory", _npx("@modelcontextprotocol/server-memory@2.2.3"), "MIT", MCP_REPO),
    Server("git", _uvx("mcp-server-git==2026.12.11"), "MIT", MCP_REPO),
    Server("fetch", _uvx("mcp-server-fetch==2026.12.11"), "MIT", MCP_REPO),
    Server("time", _uvx("mcp-server-time==2026.12.5"), "MIT", MCP_REPO),
    Server(
        "gitlab",
        _npx("@modelcontextprotocol/server-gitlab@2025.4.25"),
        "MIT",
        MCP_ARCHIVED,
        {"GITLAB_PERSONAL_ACCESS_TOKEN": "dummy"},
    ),
    Server(
        "slack",
        _npx("@modelcontextprotocol/server-slack@2025.4.25"),
        "MIT",
        MCP_ARCHIVED,
        {"SLACK_BOT_TOKEN": "dummy", "SLACK_TEAM_ID": "dummy"},
    ),
    Server(
        "puppeteer", _npx("@modelcontextprotocol/server-puppeteer@2025.5.12"), "MIT", MCP_ARCHIVED
    ),
    Server(
        "brave-search",
        _npx("@modelcontextprotocol/server-brave-search@0.6.2"),
        "MIT",
        MCP_ARCHIVED,
        {"BRAVE_API_KEY": "dummy"},
    ),
    Server(
        "google-maps",
        _npx("@modelcontextprotocol/server-google-maps@0.6.2"),
        "MIT",
        MCP_ARCHIVED,
        {"GOOGLE_MAPS_API_KEY": "dummy"},
    ),
    Server(
        "postgres",
        _npx("@modelcontextprotocol/server-postgres@0.6.2", "postgresql://localhost/dummy"),
        "MIT",
        MCP_ARCHIVED,
    ),
    Server(
        "redis",
        _npx("@modelcontextprotocol/server-redis@2025.4.25", "redis://localhost:6379"),
        "MIT",
        MCP_ARCHIVED,
    ),
    Server(
        "playwright",
        _npx("@playwright/mcp@0.0.87"),
        "Apache-2.0",
        "https://github.com/microsoft/playwright-mcp",
    ),
    Server(
        "chrome-devtools",
        _npx("chrome-devtools-mcp@1.16.0"),
        "Apache-2.0",
        "https://github.com/ChromeDevTools/chrome-devtools-mcp",
    ),
    Server(
        "notionapi",
        _npx("@notionhq/notion-mcp-server@2.6.2"),
        "MIT",
        "https://github.com/makenotion/notion-mcp-server",
        {"NOTION_TOKEN": "dummy"},
    ),
    Server(
        "supabase",
        _npx("@supabase/mcp-server-supabase@0.21.0"),
        "Apache-2.0",
        "https://github.com/supabase-community/supabase-mcp",
        {"SUPABASE_ACCESS_TOKEN": "dummy"},
    ),
    Server(
        "mongodb",
        _npx("mongodb-mcp-server@3.5.0"),
        "Apache-2.0",
        "https://github.com/mongodb-js/mongodb-mcp-server",
    ),
    Server(
        "kubernetes",
        _npx("kubernetes-mcp-server@0.2.0"),
        "Apache-2.0",
        "https://github.com/containers/kubernetes-mcp-server",
    ),
    Server(
        "heroku",
        _npx("@heroku/mcp-server@1.3.0"),
        "Apache-2.0",
        "https://github.com/heroku/heroku-mcp-server",
        {"HEROKU_API_KEY": "dummy"},
    ),
    Server(
        "neon",
        _npx("@neondatabase/mcp-server-neon@0.6.5", "start", "dummy"),
        "MIT",
        "https://github.com/neondatabase/mcp-server-neon",
    ),
    Server(
        "firecrawl",
        _npx("firecrawl-mcp@3.43.1"),
        "MIT",
        "https://github.com/firecrawl/firecrawl-mcp-server",
        {"FIRECRAWL_API_KEY": "dummy"},
    ),
    Server(
        "tavily",
        _npx("tavily-mcp@0.2.22"),
        "MIT",
        "https://github.com/tavily-ai/tavily-mcp",
        {"TAVILY_API_KEY": "dummy"},
    ),
    Server(
        "exa",
        _npx("exa-mcp-server@3.5.2"),
        "MIT",
        "https://github.com/exa-labs/exa-mcp-server",
        {"EXA_API_KEY": "dummy"},
    ),
    Server(
        "stripe",
        _npx("@stripe/mcp@0.3.4", "--tools=all", "--api-key=sk_test_dummy"),
        "MIT",
        "https://github.com/stripe/agent-toolkit",
    ),
    Server(
        "context7",
        _npx("@upstash/context7-mcp@4.9.9"),
        "MIT",
        "https://github.com/upstash/context7",
    ),
    Server(
        "elasticsearch",
        _npx("@elastic/mcp-server-elasticsearch@0.3.1"),
        "Apache-2.0",
        "https://github.com/elastic/mcp-server-elasticsearch",
        {"ES_URL": "http://localhost:9200", "ES_API_KEY": "dummy"},
    ),
    Server("netlify", _npx("@netlify/mcp@1.23.0"), "ISC", "https://github.com/netlify/netlify-mcp"),
    Server(
        "shopify-dev", _npx("@shopify/dev-mcp@1.19.7"), "ISC", "https://github.com/Shopify/dev-mcp"
    ),
    Server(
        "hubspot",
        _npx("@hubspot/mcp-server@0.4.0"),
        "MIT",
        "https://github.com/HubSpot/mcp-server",
        {"PRIVATE_APP_ACCESS_TOKEN": "dummy"},
    ),
    Server(
        "mapbox",
        _npx("@mapbox/mcp-server@0.20.0"),
        "MIT",
        "https://github.com/mapbox/mcp-server",
        {"MAPBOX_ACCESS_TOKEN": "pk.dummy"},
    ),
    Server(
        "browserbase",
        _npx("@browserbasehq/mcp-server-browserbase@2.4.3"),
        "Apache-2.0",
        "https://github.com/browserbase/mcp-server-browserbase",
        {"BROWSERBASE_API_KEY": "dummy", "BROWSERBASE_PROJECT_ID": "dummy"},
    ),
    Server(
        "azure-devops",
        _npx("@azure-devops/mcp@2.11.1", "dummy-org"),
        "MIT",
        "https://github.com/microsoft/azure-devops-mcp",
    ),
    Server(
        "azure",
        _npx("@azure/mcp@3.0.3", "server", "start"),
        "MIT",
        "https://github.com/microsoft/mcp",
    ),
    Server(
        "cloudflare",
        _npx("@cloudflare/mcp-server-cloudflare@0.2.0", "run", "dummy-account"),
        "Apache-2.0",
        "https://github.com/cloudflare/mcp-server-cloudflare",
    ),
    *(
        Server(
            f"aws-{name.removeprefix('aws-')}",
            _uvx(f"awslabs.{name}-mcp-server=={ver}"),
            "Apache-2.0",
            "https://github.com/awslabs/mcp",
            _AWS_ENV,
        )
        for name, ver in (
            ("iam", "1.1.5"),
            ("dynamodb", "2.1.12"),
            ("eks", "0.2.6"),
            ("ecs", "0.1.39"),
            ("cloudwatch", "0.3.2"),
            ("aws-documentation", "1.2.8"),
            ("cost-explorer", "0.0.21"),
            ("s3-tables", "0.1.2"),
            ("aws-pricing", "1.1.3"),
            ("cdk", "1.0.15"),
            ("aws-dataprocessing", "0.2.4"),
            ("billing-cost-management", "0.0.49"),
        )
    ),
    # Community servers (user-approved, MIT): no vendor server covers these categories.
    Server(
        "google-workspace",
        _uvx("workspace-mcp==2.10.2", "--tool-tier", "complete"),
        "MIT",
        "https://github.com/taylorwilsdon/google_workspace_mcp",
        {"GOOGLE_OAUTH_CLIENT_ID": "dummy", "GOOGLE_OAUTH_CLIENT_SECRET": "dummy"},
    ),
    Server(
        "desktop-commander",
        _npx("@wonderwhy-er/desktop-commander@0.3.5"),
        "MIT",
        "https://github.com/wonderwhy-er/DesktopCommanderMCP",
    ),
    Server(
        "unity",
        ("uvx", "--from", "mcpforunityserver==10.3.0", "mcp-for-unity"),
        "MIT",
        "https://github.com/CoplayDev/unity-mcp",
    ),
)

# Only what npx/uvx need to run; the user's own environment (tokens, keys) is never passed on.
_PASS_ENV = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "APPDATA",
    "LOCALAPPDATA",
    "USERPROFILE",
    "HOME",
    "PROGRAMFILES",
    "NUMBER_OF_PROCESSORS",
)


def to_openai(tool: dict[str, Any]) -> dict[str, Any]:
    """MCP tool -> OpenAI function tool, keeping the real name, description and schema."""
    function: dict[str, Any] = {"name": tool["name"], "description": tool.get("description", "")}
    function["parameters"] = tool.get("inputSchema") or {"type": "object", "properties": {}}
    return {"type": "function", "function": function}


class _Session:
    def __init__(self, server: Server, workdir: str) -> None:
        exe = shutil.which(server.command[0])
        if exe is None:
            raise RuntimeError(f"{server.command[0]} not found on PATH")
        args = [exe, *(a.replace(WORKDIR, workdir) for a in server.command[1:])]
        env = {k: os.environ[k] for k in _PASS_ENV if k in os.environ} | server.env
        # A throwaway home, so no server can read credential files (~/.azure, ~/.kube, ...).
        # APPDATA/LOCALAPPDATA stay: npx and uvx keep their package caches there.
        env |= {"HOME": workdir, "USERPROFILE": workdir}
        self.proc = subprocess.Popen(
            args,
            cwd=workdir,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()
        self.next_id = 0

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)

    def _send(self, message: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        while True:
            if self.proc.poll() is not None and self.lines.empty():
                raise RuntimeError(f"server exited during {method}")
            try:
                line = self.lines.get(timeout=1)
            except queue.Empty:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue  # some servers log plain text to stdout
            if isinstance(message, dict) and message.get("id") == self.next_id:
                if "error" in message:
                    raise RuntimeError(f"{method} failed: {message['error']}")
                return message["result"]

    def notify(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def close(self) -> None:
        if os.name == "nt":  # npx/uvx are wrappers: kill the whole tree, or node keeps running
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(self.proc.pid)],
                capture_output=True,
                check=False,
            )
        self.proc.kill()
        self.proc.wait()


def list_tools(server: Server) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as workdir:
        session = _Session(server, workdir)
        # Hard limit per server: a hung server (or a blocked stdin write) is killed, not waited on.
        watchdog = threading.Timer(TIMEOUT_S, session.close)
        watchdog.start()
        try:
            session.request(
                "initialize",
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "routerbench-collector", "version": "1"},
                },
            )
            session.notify("notifications/initialized")
            tools: list[dict[str, Any]] = []
            cursor: str | None = None
            while True:
                result = session.request("tools/list", {"cursor": cursor} if cursor else {})
                tools.extend(result.get("tools", []))
                cursor = result.get("nextCursor")
                if not cursor:
                    break
        finally:
            watchdog.cancel()
            session.close()
        text = json.dumps(tools)
        user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
        # Whole words only: public tool text can contain the name inside longer words.
        leaked = user and re.search(rf"(?<![A-Za-z]){re.escape(user)}(?![A-Za-z])", text, re.I)
        if workdir in text or workdir.replace("\\", "\\\\") in text or leaked:
            raise RuntimeError("tool list contains a local path or the username")
        return tools


def package_version(server: Server) -> str:
    spec = next(a for a in server.command[1:] if not a.startswith("-"))
    return spec


def collect(server: Server) -> Path:
    tools = list_tools(server)
    record = {
        "server": server.id,
        "source_url": server.source_url,
        "license": server.license,
        "version": package_version(server),
        "method": "tools_list",
        "tools": sorted((to_openai(t) for t in tools), key=lambda t: t["function"]["name"]),
    }
    SERVERS_DIR.mkdir(parents=True, exist_ok=True)
    path = SERVERS_DIR / f"{server.id}.json"
    path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return path


def main(argv: list[str]) -> int:
    wanted = set(argv)
    failed = 0
    for server in SERVERS:
        if wanted and server.id not in wanted:
            continue
        try:
            path = collect(server)
            count = len(json.loads(path.read_text(encoding="utf-8"))["tools"])
            print(f"ok    {server.id:16} {count:4} tools")
        except Exception as exc:  # report and continue: one broken server must not stop the rest
            failed += 1
            print(f"FAIL  {server.id:16} {type(exc).__name__}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
