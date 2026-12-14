# TinyRouter

**Send small models only the MCP tools they need.**

TinyRouter is a local, OpenAI-compatible proxy. Your AI app (Open WebUI, Cherry Studio, …) sends every connected MCP tool with each request; TinyRouter picks the few that matter for that message and forwards a request that fits your model's context window, so small local models stop picking the wrong tool.

> 🚧 **Work in progress.** Nothing to install yet. The plan:
>
> ```
> uvx tinyrouter serve
> ```
>
> then point your app's OpenAI base URL at TinyRouter.

## Development

```
uv sync                 # install
uv run pytest           # tests (RouterBench excluded; run with -m bench)
uv run ruff check .     # lint
uv run pyright          # types
```

CI runs on Windows, macOS and Linux × Python 3.11/3.12. Dependabot opens grouped updates monthly; patch and minor updates auto-merge only after the required CI checks pass on `main`.

## More

- How it works and why: [`docs/`](docs/) (requirements, design, technology decisions, implementation plan)
- License: [Apache-2.0](LICENSE)
