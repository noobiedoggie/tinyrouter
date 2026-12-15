"""RouterBench harness: run prompts against a tool catalog with one strategy and one model.

Talks to any OpenAI-compatible backend (Ollama's /v1) with httpx (TD-006). Each prompt
becomes one JSONL row; the file starts with a header row that records versions and data
hashes, so results can be reproduced (R13.4). Implements R13.1-R13.4.

Run: uv run python -m bench.run --model-alias qwen3-8b-8k --catalog 1000 --strategy two_step
"""

import argparse
import hashlib
import json
import random
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any, cast

import httpx

from tinyrouter.routing import (
    SEARCH_TOOL_NAME,
    RoutingConfig,
    TokenCounter,
    ToolIndexCache,
    search_tool_definition,
    select_tools,
)
from tinyrouter.routing.budget import compact_json
from tinyrouter.routing.virtual import SEARCH_QUERY_MAX_CHARS

BENCH_DIR = Path(__file__).parent
DATA_DIR = BENCH_DIR / "data"
RESULTS_DIR = BENCH_DIR / "results"
STRATEGIES = {"all_tools": None, "flat_bm25": "flat", "two_step": "two_step"}
MAX_SEARCH_ROUNDS = 2  # as in the product's backup search (R6, Phase 6)
SEED = 42
TEMPERATURE = 0
# Declared, not read from the server: start the benchmark server as bench/README.md shows.
SERVER_SETTINGS = {
    "OLLAMA_FLASH_ATTENTION": "1",
    "OLLAMA_KV_CACHE_TYPE": "q8_0",
    "OLLAMA_NUM_PARALLEL": "1",
    "OLLAMA_MAX_LOADED_MODELS": "1",
}
# Header fields that must match to resume into an existing results file.
RESUME_KEYS = ("num_ctx", "model_digest", "reasoning_effort", "tinyrouter_version")
TRUNCATION_SLACK = 64  # prompt this close to num_ctx: Ollama has cut it

Json = dict[str, Any]


@dataclass(frozen=True)
class Settings:
    alias: str
    num_ctx: int
    catalog: str  # "100" or "1000"
    strategy: str  # a key of STRATEGIES
    max_tokens: int = 512
    timeout_s: float = 300.0
    reasoning_effort: str | None = "none"  # switches Qwen3 thinking off; same for every strategy

    def __post_init__(self) -> None:
        if self.strategy not in STRATEGIES:
            raise ValueError(f"unknown strategy {self.strategy!r}; use one of {list(STRATEGIES)}")


def _name(tool: Any) -> str:
    return tool["function"]["name"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", *args], cwd=BENCH_DIR, capture_output=True, text=True, check=True, timeout=10
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def build_header(settings: Settings, data_files: Sequence[Path], model_digest: str) -> Json:
    return {
        "type": "header",
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tinyrouter_version": version("tinyrouter"),
        "git_sha": _git("rev-parse", "HEAD") or "unknown",
        "git_dirty": bool(_git("status", "--porcelain")),
        "server_settings": SERVER_SETTINGS,
        "model_alias": settings.alias,
        "model_digest": model_digest,
        "num_ctx": settings.num_ctx,
        "catalog": settings.catalog,
        "strategy": settings.strategy,
        "seed": SEED,
        "temperature": TEMPERATURE,
        "max_tokens": settings.max_tokens,
        "reasoning_effort": settings.reasoning_effort,
        "max_search_rounds": MAX_SEARCH_ROUNDS,
        "tool_order": "shuffled per prompt: random.Random(f'{seed}:{prompt_id}')",
        "routing_ms": "warm index cache",
        "data_sha256": {p.name: _sha256(p) for p in data_files},
    }


class Runner:
    """Sends one prompt per call and scores the model's answer."""

    def __init__(
        self,
        settings: Settings,
        tools: Sequence[Json],
        client: httpx.Client,
        counter: TokenCounter | None = None,
    ) -> None:
        self.settings = settings
        self.tools = list(tools)
        self.client = client
        self.counter = counter or TokenCounter()
        self.cache = ToolIndexCache()  # one index per catalog, like a long-running proxy
        strategy = STRATEGIES[settings.strategy]
        self.config = RoutingConfig(
            strategy=strategy or "two_step", context_length=settings.num_ctx
        )
        self.search_config = RoutingConfig(strategy="flat", context_length=settings.num_ctx)

    def _route(self, tools: list[Json], messages: list[Json]) -> tuple[list[Json], Json, float]:
        if STRATEGIES[self.settings.strategy] is None:
            return tools, {}, 0.0
        # Warm the index first (untimed): a real app resends the same tool list, so the
        # proxy's index cache is warm; a new order per prompt would otherwise miss it.
        select_tools(tools, messages, self.config, self.cache, self.counter)
        start = time.perf_counter()
        selection = select_tools(tools, messages, self.config, self.cache, self.counter)
        routing_ms = (time.perf_counter() - start) * 1000
        return [cast(Json, t) for t in selection.tools], dict(selection.explanation), routing_ms

    def _search(self, query: str, offered: set[str]) -> list[Json]:
        candidates = [t for t in self.tools if _name(t) not in offered]
        selection = select_tools(
            candidates,
            [{"role": "user", "content": query}],
            self.search_config,
            self.cache,
            self.counter,
        )
        return [cast(Json, t) for t in selection.tools if _name(t) != SEARCH_TOOL_NAME]

    def _chat(self, messages: list[Json], tools: list[Json]) -> Json:
        body: Json = {
            "model": self.settings.alias,
            "messages": messages,
            "tools": tools,
            "temperature": TEMPERATURE,
            "seed": SEED,
            "max_tokens": self.settings.max_tokens,
            "stream": False,
        }
        if self.settings.reasoning_effort is not None:
            body["reasoning_effort"] = self.settings.reasoning_effort
        response = self.client.post(
            "/v1/chat/completions", json=body, timeout=self.settings.timeout_s
        )
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
        data = response.json()
        message = data["choices"][0]["message"]  # no message at all -> error row
        usage = data.get("usage") or {}
        tokens = usage.get("prompt_tokens")
        return {"message": message, "prompt_tokens": tokens if isinstance(tokens, int) else None}

    def _estimate(self, messages: list[Json], tools: list[Json]) -> int:
        return self.counter.count_text(compact_json(messages)) + sum(
            self.counter.count_tool(t) for t in tools
        )

    def run_prompt(self, prompt: Json) -> Json:
        s = self.settings
        row: Json = {
            "type": "row",
            "model": s.alias,
            "num_ctx": s.num_ctx,
            "catalog": s.catalog,
            "strategy": s.strategy,
            "prompt_id": prompt["id"],
            "category": prompt["category"],
            "kind": prompt["kind"],
            "expected": list(prompt["expected"]),
            "called": [],
            "first_call": None,
            "correct": False,
            "invalid_name": False,
            "no_call": True,
            "backup_rounds": 0,
            "tools_sent": 0,
            "prompt_tokens": None,
            "prompt_tokens_total": 0,
            "estimated_tokens": None,
            "truncated": False,
            "routing_ms": 0.0,
            "latency_ms": 0.0,
            "categories": None,
            "error": None,
        }
        messages: list[Json] = [dict(m) for m in prompt["messages"]]
        start = time.perf_counter()
        try:
            # Each prompt gets its own fixed tool order, the same for every strategy: when
            # all tools overflow the context, what Ollama keeps depends on position.
            ordered = list(self.tools)
            random.Random(f"{SEED}:{prompt['id']}").shuffle(ordered)
            tools, explanation, row["routing_ms"] = self._route(ordered, messages)
            row["categories"] = explanation.get("categories")
            row["tools_sent"] = len(tools)
            row["estimated_tokens"] = self._estimate(messages, tools)
            self._converse(row, messages, tools)
        except Exception as exc:  # recorded in the row, never swallowed: the summary counts it
            row["error"] = f"{type(exc).__name__}: {exc}"[:300]
        row["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
        row["routing_ms"] = round(row["routing_ms"], 3)
        return row

    def _converse(self, row: Json, messages: list[Json], tools: list[Json]) -> None:
        is_first_round = True
        while True:
            reply = self._chat(messages, tools)
            tokens = reply["prompt_tokens"]
            if is_first_round:
                is_first_round = False
                row["prompt_tokens"] = tokens
                # Ollama cuts an overflowing prompt silently (it can keep only about half the
                # context), so also trust our own estimate when it says the request can't fit.
                limit = self.settings.num_ctx - TRUNCATION_SLACK
                row["truncated"] = (tokens or 0) >= limit or row["estimated_tokens"] > limit
            # None once any round lacks a count: a missing number is not a measured zero.
            if tokens is None or row["prompt_tokens_total"] is None:
                row["prompt_tokens_total"] = None
            else:
                row["prompt_tokens_total"] += tokens
            calls = [c for c in reply["message"].get("tool_calls") or [] if isinstance(c, dict)]
            offered = {_name(t) for t in tools}
            names = [_call_name(c) for c in calls]  # "" for a call with no usable name
            if any(n not in offered for n in names):
                row["invalid_name"] = True
            real = [n for n in names if n and n != SEARCH_TOOL_NAME]
            if real:
                row["called"] = real
                row["first_call"] = real[0]
                # A name the model wasn't offered is a guess, even when it's the right one.
                row["correct"] = real[0] in row["expected"] and real[0] in offered
                row["no_call"] = False
                return
            search = [c for c in calls if _call_name(c) == SEARCH_TOOL_NAME]
            if not search or SEARCH_TOOL_NAME not in offered:
                return
            query = _search_query(search[0]["function"].get("arguments"))
            if query is None:
                return  # invalid arguments end the search (TD-007: schema-checked)
            row["backup_rounds"] += 1
            found = self._search(query, offered)
            tools = [t for t in tools if _name(t) != SEARCH_TOOL_NAME] + found
            if row["backup_rounds"] < MAX_SEARCH_ROUNDS:
                tools.append(search_tool_definition())
            messages = [
                *messages,
                {"role": "assistant", "content": "", "tool_calls": [_as_sent(search[0])]},
                {
                    "role": "tool",
                    "tool_call_id": search[0].get("id", "call_0"),
                    "content": (
                        "Found tools: "
                        + ", ".join(_name(t) for t in found)
                        + ". They are now available."
                        if found
                        else "No new tools found."
                    ),
                },
            ]


def _call_name(call: Json) -> str:
    function = call.get("function")
    name = function.get("name") if isinstance(function, dict) else None
    return name if isinstance(name, str) else ""


def _as_sent(call: Json) -> Json:
    """A tool call as the OpenAI API expects it back: arguments as a JSON string."""
    function = dict(call["function"])
    if not isinstance(function.get("arguments"), str):
        function["arguments"] = json.dumps(function.get("arguments") or {})
    return {"id": call.get("id", "call_0"), "type": "function", "function": function}


def _search_query(arguments: object) -> str | None:
    """The `query` of a search_tools call, or None when the arguments break its schema."""
    try:
        parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
    except json.JSONDecodeError:
        return None
    query = parsed.get("query") if isinstance(parsed, dict) else None
    if not isinstance(query, str) or not query.strip() or len(query) > SEARCH_QUERY_MAX_CHARS:
        return None
    return query


def _read_rows(out: Path) -> tuple[list[Json], list[Json]]:
    headers: list[Json] = []
    rows: list[Json] = []
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                (headers if record.get("type") == "header" else rows).append(record)
    return headers, rows


def run_prompts(runner: Runner, prompts: Sequence[Json], out: Path, header: Json) -> Json:
    """Append one row per prompt to `out`, skipping prompts already done without error."""
    headers, rows = _read_rows(out)
    for old in headers:
        before, now = old.get("data_sha256", {}), header.get("data_sha256", {})
        if any(before[name] != now[name] for name in before.keys() & now.keys()):
            raise ValueError(f"{out.name} was written with different data files; use a new --out")
        is_same_run = all(
            old.get(k) == header.get(k) for k in ("model_alias", "catalog", "strategy")
        )
        changed = [k for k in RESUME_KEYS if is_same_run and old.get(k) != header.get(k)]
        if changed:
            raise ValueError(
                f"{out.name} has this run with other settings ({', '.join(changed)}); "
                "use a new --out"
                + (
                    " (the model digest couldn't be read: is the server up?)"
                    if header.get("model_digest") == "unknown"
                    else ""
                )
            )
    s = runner.settings
    done = {
        r["prompt_id"]
        for r in rows
        if r.get("error") is None
        and (r["model"], r["catalog"], r["strategy"]) == (s.alias, s.catalog, s.strategy)
    }
    summary: Json = {"done": 0, "skipped": 0, "errors": 0, "correct": 0, "invalid_name": 0}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(header) + "\n")
        for prompt in prompts:
            if prompt["id"] in done:
                summary["skipped"] += 1
                continue
            row = runner.run_prompt(prompt)
            f.write(json.dumps(row) + "\n")
            f.flush()
            summary["done"] += 1
            summary["errors"] += row["error"] is not None
            summary["correct"] += row["correct"]
            summary["invalid_name"] += row["invalid_name"]
    return summary


def load_json(path: Path) -> Json:
    return json.loads(path.read_text(encoding="utf-8"))


def catalog_path(size: str) -> Path:
    return DATA_DIR / f"catalog_{size}.json"


def prompts_for(catalog_tools: Sequence[Json], prompts: Sequence[Json]) -> list[Json]:
    """Prompts with at least one correct tool in the catalog (`expected` lists alternatives)."""
    names = {_name(t) for t in catalog_tools}
    return [p for p in prompts if any(e in names for e in p["expected"])]


def model_digest(client: httpx.Client, alias: str) -> str:
    try:
        models = client.get("/api/tags", timeout=30).json().get("models", [])
    except (httpx.HTTPError, ValueError):
        return "unknown"
    wanted = alias if ":" in alias else f"{alias}:latest"
    return next((m.get("digest", "unknown") for m in models if m.get("name") == wanted), "unknown")


def model_num_ctx(client: httpx.Client, alias: str) -> int | None:
    try:
        params = client.post("/api/show", json={"model": alias}, timeout=30).json()
    except (httpx.HTTPError, ValueError):
        return None
    for line in str(params.get("parameters", "")).splitlines():
        key, _, value = line.partition(" ")
        if key == "num_ctx" and value.strip().isdigit():
            return int(value.strip())
    return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench.run", description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--model-alias", required=True)
    parser.add_argument("--catalog", choices=["100", "1000"], required=True)
    parser.add_argument("--strategy", choices=list(STRATEGIES), required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:11435")  # README's bench server
    parser.add_argument("--num-ctx", type=int, help="default: read from the Ollama model")
    parser.add_argument("--limit", type=int, help="only the first N prompts")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--smoke", action="store_true", help="write under bench/results/smoke/")
    args = parser.parse_args(argv)

    with httpx.Client(base_url=args.base_url) as client:
        num_ctx = args.num_ctx or model_num_ctx(client, args.model_alias)
        if num_ctx is None:
            parser.error("couldn't read num_ctx from the backend; pass --num-ctx")
        settings = Settings(
            alias=args.model_alias, num_ctx=num_ctx, catalog=args.catalog, strategy=args.strategy
        )
        data_files = [catalog_path(args.catalog), DATA_DIR / "prompts.json"]
        tools = load_json(data_files[0])["tools"]
        prompts = prompts_for(tools, load_json(data_files[1])["prompts"])[: args.limit]
        folder = RESULTS_DIR / "smoke" if args.smoke else RESULTS_DIR
        model = args.model_alias.replace(":", "-")
        out = args.out or folder / f"{datetime.now(UTC).date().isoformat()}_{model}.jsonl"
        header = build_header(settings, data_files, model_digest(client, args.model_alias))
        summary = run_prompts(Runner(settings, tools, client), prompts, out, header)

    n = summary["done"]
    rate = f"{summary['correct'] / n:.0%}" if n else "n/a"
    print(
        f"{args.model_alias} catalog_{args.catalog} {args.strategy}: {n} run, "
        f"{summary['skipped']} skipped, correct {summary['correct']}/{n} ({rate}), "
        f"invalid names {summary['invalid_name']}, errors {summary['errors']} -> {out.name}"
    )
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
