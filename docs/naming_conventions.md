# Naming Conventions

Claude: read this before generating modules, CLI commands, config keys, HTTP headers or tests for TinyRouter.

## UI Foundations

Accessibility: terminal baseline — honor `NO_COLOR` and `--no-color`; plain text when not a TTY; never rely on color alone (✔/✖ + words); ASCII fallback.
Reference site: none specified (Rich defaults)
Component library: Rich (Panel, Table, Console); no GUI
Color scheme: terminal default (works on light and dark themes; no hard-coded background colors)

## REQUIRED: Test IDs

```
N/A: TinyRouter has no web UI, so there are no data-testid attributes.
Instead, test names map to requirement and property IDs:

test_cp3_denied_tool_never_forwarded          # property test for CP3
test_r7_3_tool_choice_denied_returns_400      # example test for R7.3
test_bench_two_step_vs_all_tools              # RouterBench (marker: bench)

NOT: test_1, test_filter_works, test_stuff
```

## REQUIRED: Modal Props

```
N/A: no UI dialogs. The CLI equivalent: confirmation prompts go through one helper.

confirm(message: str, *, default: bool = False) -> bool   # Rich prompt; returns default when not a TTY
NOT: input("Are you sure? ") scattered around commands
```

## REQUIRED: Error State

```python
# Exceptions: <Thing>Error, defined in tinyrouter/errors.py, all subclass TinyRouterError
class ConfigError(TinyRouterError): ...        # bad config (field, line, fix hint)
class BackendUnreachableError(TinyRouterError): ...
class DeniedToolError(TinyRouterError): ...

# Every TinyRouterError carries: message (what happened) + hint (how to fix)
raise BackendUnreachableError("Can't reach backend at http://localhost:11434", hint="Is Ollama running? Try `ollama serve`.")

# NOT: raise Exception("error"), bare `except:`, error strings without a fix hint
# NOT: returning None or (ok, err) tuples for errors inside the routing core
```

HTTP error bodies returned by the proxy follow the OpenAI shape:
```json
{"error": {"message": "...", "type": "tinyrouter_error", "code": "denied_tool"}}
```
NOT: plain-text error bodies.

## Naming Patterns

| Thing | Pattern | Example | NOT |
|-------|---------|---------|-----|
| Package / modules | `snake_case` | `tinyrouter/routing/budget.py` | `Budget.py`, `routingBudget.py` |
| Classes | `PascalCase` | `ToolIndex`, `Selection` | `tool_index` |
| Functions / methods / variables | `snake_case` | `select_tools()`, `context_length` | `selectTools` |
| Constants | `UPPER_SNAKE_CASE` | `DEFAULT_CONTEXT_LENGTH = 8192` | `defaultContextLength` |
| Private helpers | leading `_` | `_shorten_description()` | — |
| Booleans | `is_` / `has_` / `should_` / `*_enabled` | `is_denied`, `routing_enabled` | `denied_flag` |
| Durations | unit suffix | `timeout_ms`, `routing_time_ms` | `timeout` |
| Timestamps | `*_at` (UTC datetime) | `started_at` | `start_time`, `startDate` |
| Dates (no time) | `*_date` | `release_date` | `release_at` |
| CLI commands | lowercase verbs, subcommands | `tinyrouter serve`, `tinyrouter route --dry-run`, `tinyrouter stats --preview` | `tinyrouter startServer` |
| CLI flags | `--kebab-case` | `--no-color`, `--config` | `--noColor`, `--no_color` |
| Config keys (TOML) | `snake_case`, grouped in tables | `[routing] max_tools = 8`, `[stats] enabled = false` | `maxTools` |
| Environment variables | `TINYROUTER_` + `UPPER_SNAKE` | `TINYROUTER_BACKEND_URL` | `TR_URL`, `backendUrl` |
| HTTP debug headers | `x-tinyrouter-*`, lowercase | `x-tinyrouter-categories`, `x-tinyrouter-fallback` | `X-TinyRouter-Cats` |
| Virtual tool | exact name | `search_tools` | `searchTools`, `tool_search` |
| Category IDs | lowercase single words | `code`, `files`, `git`, `web`, `3d` | `Code`, `FILES` |
| Test files | `tests/test_<module>.py` | `tests/test_budget.py` | `tests/budget_test.py` |
| Property tests | `test_cpN_<rule>` | `test_cp6_search_tools_never_reaches_app` | — |
| Benchmark files | `bench/data/<catalog>_<size>.json`, `bench/results/<date>_<model>.jsonl` | `bench/data/catalog_1000.json` | — |
| Requirement references | in docstrings: `Implements R4.3; guards CP2.` | — | requirement IDs only in commit messages |

## Toolset-Enforced (No Action Needed)

| Tool | Enforces |
|------|----------|
| ruff (lint + format) | PEP 8 naming (N rules), import order, formatting, line length 100 |
| pyright | type annotations on public functions; strict mode for `tinyrouter/routing/` |
| pytest | test discovery: `test_*.py` files, `test_*` functions |
| Starlette / OpenAI format | JSON field names from the API (`tool_choice`, `max_tokens`) are kept as-is and never renamed |
