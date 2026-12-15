# Technology Decisions: TinyRouter

## Purpose
This file records every technology choice for TinyRouter, with the reasons, so later work (`/plan-phase`, `/execute-phase`, `/commit-phase`) builds on the same choices.

## Decision-Making Philosophy
- **Smallest stack that fully works.** TinyRouter is a small local proxy built by one person a few hours a week. Every dependency has to earn its place.
- **Cross-platform from day one.** Windows (the builder's PC), macOS and Linux.
- **Deterministic first.** Routing is plain code (category scoring + BM25), not AI. Models are only what we route *to*, and what RouterBench measures.
- **Keep the hosted version possible.** The routing core stays a pure module (R14) that a future cloud service can reuse.

## Confirmed Constraints
- Solo developer, a few hours a week; first public version in ~2–3 months.
- Free and open source; a hosted cloud router may become the paid product later.
- Local CLI tool: no GUI, no user accounts, no database in v1.
- OpenAI-compatible API in and out (R1); filter mode only (the app runs the tools).
- Nothing leaves the PC except requests to the backend; anonymous stats are opt-in (R11).
- Must install with one command on Windows, macOS and Linux (R10).
- Routing overhead ≤ 50 ms p95 for 1,000 tools (R9).

## Categories Skipped (not needed for v1)
- **Database:** no stored data; the optional routing log is a local file.
- **Frontend framework / UI/UX foundations:** CLI only, no GUI.
- **File/document storage, email service:** not used.
- **Authentication:** none; TinyRouter passes the app's API key through to the backend unchanged.

## Decision Log

### TD-001 — Backend Language & Framework: Python 3.12 + Starlette + httpx + uvicorn
- **Date**: 2026-12-14
- **Options Considered**:
  - **Python**: easiest to learn; strongest for RouterBench, BM25 and token counting; Hypothesis for property tests; `uvx` install.
  - **TypeScript (Node)**: `npx` install, good edge hosting; weaker BM25 and benchmark ecosystem.
  - **Go / Rust**: single binary and fastest; steep learning curve; would need hand-written BM25 and tokenizers.
  - **C# (.NET)**: known from Unity; uncommon for this kind of tool; clumsier one-command install.
- **Rationale**: RouterBench (step 0, the go/no-go checkpoint) and the routing core (BM25 + token budgeting) both depend on libraries where Python is strongest. Property testing of CP1–CP10 is best with Hypothesis. Speed is fine: BM25 over 1,000 tools is far under the 50 ms budget.
- **Framework choice within Python**:
  - **Starlette** (not FastAPI) for the HTTP server: the proxy must forward request fields it doesn't know about unchanged (CP10), so strict request models would be a risk. Starlette is FastAPI's lightweight base, with first-class streaming responses.
  - **httpx** (async) for calls to the backend, including streaming.
  - **uvicorn** as the server.
  - **bm25s** for BM25 ranking; **tiktoken** for estimating tool-definition tokens (approximate for non-OpenAI models, so the budget keeps a safety margin).
  - **uv** for the project, dependency locking and publishing; users run `uvx tinyrouter`.
- **Key Tradeoffs Accepted**: slightly more per-request overhead than Go or Rust; users need `uv` (or `pipx`) installed; token counts are estimates for local models.
- **Dependencies**: decides the testing tools (pytest + Hypothesis), packaging (PyPI) and CI (GitHub Actions with uv).
- **Environment Notes**: pure-Python dependencies, plus tiktoken with pre-built wheels for Windows, macOS and Linux, so no compiler is needed. Use `pathlib` for all paths. Config location comes from `platformdirs` (each OS's standard config folder).

### TD-002 — Local Development Environment: native Windows + uv + VS Code
- **Date**: 2026-12-14
- **Options Considered**:
  - **Native Windows + uv**: simplest; matches Windows users; Ollama uses the GPU directly.
  - **WSL2**: matches Linux users; extra setup, trickier GPU for Ollama, stops everyday Windows testing.
  - **Docker**: same setup everywhere; overkill for a CLI tool; complicates model access.
- **Rationale**: one developer on one Windows laptop; the benchmark needs the GPU; GitHub Actions covers macOS and Linux (see TD-003).
- **Verified machine (2026-12-14)**: NVIDIA RTX 5060 Laptop GPU with 8 GB VRAM (enough for ~8B models at 4-bit, with a modest context); uv 0.13.10 ✔; git 2.56 ✔; **Python not installed** (install with `uv python install 3.12`, no Microsoft Store Python); **Ollama not installed** (needed before RouterBench).
- **Key Tradeoffs Accepted**: macOS and Linux problems are only caught in CI, not locally.
- **Dependencies**: CI must run on all three OSes (TD-003); RouterBench model choice is limited to ~8B at 4-bit on 8 GB VRAM (TD-005).
- **Environment Notes**:
  - `.gitattributes` with `* text=auto eol=lf` (keeps Windows line endings out of the repo).
  - All paths through `pathlib`; config folder from `platformdirs`; no shell scripts, only Python entry points (`uv run ...`).
  - On Windows, uvicorn runs without `uvloop` (not available on Windows); don't depend on it.
  - Turn off the Windows "python" App Execution Alias so it doesn't open the Microsoft Store.

### TD-003 — Distribution & CI: PyPI (trusted publishing) + GitHub Actions
- **Date**: 2026-12-14
- **Environments**: local (the dev laptop) + CI. No staging or production servers in v1 (it's a downloaded tool, not a hosted service).
- **Options Considered**:
  - **PyPI + GitHub Actions**: standard, free, `uvx tinyrouter`; publishing with no stored passwords (trusted publishing).
  - **GitHub-only install**: no PyPI account; ugly install command; no proper versions.
  - **Standalone binaries (PyInstaller)**: no uv needed; large files, antivirus false alarms, heavy release work.
- **Rationale**: free, standard for Python CLI tools, and it gives users the one-command install R10 asks for.
- **Setup**:
  - GitHub repo under the builder's account (`gh` CLI already signed in, with `repo` and `workflow` scopes ✔).
  - CI workflow: on every push and pull request, run lint + tests on **windows-latest, macos-latest, ubuntu-latest** × Python **3.11 and 3.12**, using `astral-sh/setup-uv`.
  - Release workflow: publishing a GitHub Release builds with `uv build` and publishes to PyPI through trusted publishing (no API token stored).
  - Versioning: SemVer, starting at `0.1.0`.
  - RouterBench does **not** run in CI (needs a GPU and models); it runs locally and its results are committed.
- **Key Tradeoffs Accepted**: needs a PyPI account; the PyPI name `tinyrouter` must be checked (fallback: `tinyrouter-mcp` or similar).
- **Dependencies**: implements the "CI tests on all three OSes" requirement from TD-002; Dependabot (see the plan's Maintenance section) runs on the same repo.

### TD-004 — Opt-in Stats: build and preview locally in v1, sending deferred
- **Date**: 2026-12-14
- **Options Considered**:
  - **Build now, send later**: payload + allow-list + local preview in v1; no upload endpoint yet.
  - **Cloudflare Worker (free tier)**: we own the data; JavaScript; another account and service to maintain.
  - **PostHog**: ready-made dashboards; a third party receives events and IP addresses, which hurts trust with privacy-minded local-LLM users.
- **Rationale**: stats only matter once there are users. The privacy-critical parts (field allow-list, CP9, the `tinyrouter stats --preview` command) are built and tested from day one; the transport is a small later addition.
- **v1 scope**: aggregate counters in memory; a payload builder with a strict field allow-list; a `stats --preview` CLI command that prints the exact payload; the config flag `stats.enabled` (default `false`) and `stats.endpoint` (empty = nothing sent).
- **Key Tradeoffs Accepted**: no real-world usage data from early adopters; R11's "send" path stays a no-op until an endpoint exists.
- **Dependencies**: when the hosted router (paid product) is built, choose one backend for both (Cloudflare Worker is the leading candidate).

### TD-005 — Presentation ("make it beautiful"): Rich terminal UI, dataviz-styled benchmark charts, launch video
- **Date**: 2026-12-14
- **Decision**: three things get polished visuals. The rest of the "UI/UX foundations" category stays skipped (no GUI).
  1. **Terminal output — [Rich](https://github.com/Textualize/rich)** (Python library):
     - Startup panel: version, backend URL + reachability check (✔/✖), **the base URL to paste into the app**, active config file path.
     - Live request log (when `--verbose` is on): one tidy row per request showing tools in → tools out, chosen categories, routing time in ms, and whether backup search was used.
     - `tinyrouter route --dry-run`: a table of picked tools with scores and categories (R12.3).
     - `tinyrouter stats --preview`: the exact stats payload, pretty-printed (TD-004).
     - Clear, colored error messages with the fix ("Can't reach Ollama at http://localhost:11434 — is it running? Try `ollama serve`").
  2. **Benchmark charts — the `dataviz` skill** is loaded before writing any chart code. Static **SVG and PNG with matplotlib** (GitHub READMEs render images, not interactive charts), checked in both light and dark themes, plus a results table in Markdown.
  3. **Launch video and GIF — the `launch-video` and `reel-export` skills** at launch time: a short demo (an app with 200 tools → TinyRouter → right tool picked), a GIF for the README, and a vertical cut for social posts.
- **Accessibility baseline (terminal)**: honor `NO_COLOR` and `--no-color`; switch to plain text automatically when output isn't a terminal (pipes, log files); never rely on color alone (✔/✖ plus words); ASCII fallback for consoles without Unicode.
- **Rationale**: the target users live in terminals and READMEs. A clear startup panel lowers the setup barrier (A4), and good benchmark charts are the main launch argument (A3, A5).
- **Key Tradeoffs Accepted**: Rich adds one dependency (pure Python, cross-platform, well maintained). The video work happens at launch, not during the core build.
- **Dependencies**: R10.4 (print the base URL), R12 (routing explanations), R13.4 (results table), TD-004 (stats preview).

### TD-006 — AI Inference: local 8B models through Ollama for RouterBench (+ optional cheap API check)
- **Date**: 2026-12-14
- **Decision**:
  - TinyRouter itself uses **no model**; it forwards to whatever backend the user configures.
  - **RouterBench models**: **Qwen3 8B** and **Llama 3.1 8B**, 4-bit (Q4_K_M, ~5 GB each) through **Ollama** on the RTX 5060 (8 GB). Temperature 0, fixed seed, fixed context length (8,192) for reproducibility.
  - **Optional third check**: one cheap OpenAI-compatible API model (for example DeepSeek), run by hand for a few cents. Not part of CI.
  - Client: the same **httpx** OpenAI-compatible client TinyRouter uses (no vendor SDKs).
- **Options Considered**: local Ollama models (free, matches the target users); cloud APIs only (costs money, doesn't match the target users); LM Studio (good, but Ollama is more common and scriptable).
- **Rationale**: the benchmark has to reflect the target users (small local models); two model families protect against results that only hold for one model.
- **Key Tradeoffs Accepted**: an 8 GB GPU limits context and speed (runs take longer); no 14B+ results in v1.
- **Dependencies**: Ollama must be installed before the RouterBench phase (TD-002).

### TD-007 — AI Boundary Classification
- **Decision**: AI boundary classification for TinyRouter
- **Date**: 2026-12-14
- **Rationale**: Routing can be fully written as rules (category scoring, BM25, budgets, deny/always-on), so it stays deterministic: fast, testable (CP1–CP10) and reproducible (CP8). The only place model output drives TinyRouter is the backup search query. Executing tools stays with the app (filter mode).

**AI-OPERATIONAL components** (require gating):
| Component | Pre-validator | Schema enforcement | Post-audit |
|-----------|--------------|-------------------|------------|
| Backup search (`search_tools` query from the model) | Query is a non-empty string ≤ 500 chars; results are drawn only from the request's original, non-denied tools (CP1, CP3) | JSON schema: `{query: string}` only, `additionalProperties: false`; malformed calls are treated as "no results" | Max 2 rounds per request; each search is recorded in debug headers (`x-tinyrouter-search`) and the optional local log; the RouterBench metric "backup search rate" |

**AI-ADVISORY components** (human reviews):
| Component | Reviewer | Acceptable because |
|-----------|---------|-------------------|
| *(none in TinyRouter)* | — | Tool calls chosen by the model are returned to the **app**, which runs them and shows its own confirmation prompts (filter mode). |

**DETERMINISTIC components using externally-sourced constants:**
| Component | Constants source | Verified against |
|-----------|-----------------|-----------------|
| Context budget defaults (15%, 3–8 tools, 8,192 default context) | Our own defaults informed by research (19 vs 46 tools — HN/arXiv 2505.10570; Ollama default context guides) | To be confirmed by RouterBench results (R13); recorded in the benchmark report |
| Token estimates | tiktoken `o200k_base` encoding (approximate for local models) | Checked against Ollama's reported `prompt_eval_count` in RouterBench; safety margin adjusted from the measured error |
| Benchmark scoring | Exact match on expected tool name(s) | Deterministic; no LLM-as-judge |
| Category keywords and built-in MCP server map (`routing/categories.py`) | Our own lists, written from the public tool lists of popular MCP servers | To be checked by RouterBench (Phase 4): category hit rate per server; lists adjusted from misses |

**Default**: everything not listed above is DETERMINISTIC with no AI involvement.

> After the build, run `/ai-governance audit` to check the code matches these boundaries.

### TD-008 — Testing Framework: pytest + Hypothesis + in-memory fake backend; ruff + pyright
- **Date**: 2026-12-14
- **Options Considered**:
  - **pytest** vs unittest: pytest is the standard, with less boilerplate.
  - **Hypothesis** vs example-only tests: Hypothesis generates thousands of random tool lists, conversations and configs to check CP1–CP10.
  - **Fake backend as a Starlette test app over `httpx.ASGITransport`** vs respx vs real Ollama: in-memory, no network or GPU, supports streaming, runs in CI.
  - **ruff** vs black + flake8: one fast tool for linting and formatting.
  - **pyright** vs mypy: the same engine as VS Code's Pylance, so editor and CI agree.
- **Decision**: pytest, pytest-asyncio, Hypothesis, pytest-cov, ruff (lint + format), pyright (basic → strict on the routing core).
- **Rationale**: the property tests are the safety net for the "never break" rules; the in-memory backend keeps the proxy tests fast and CI-friendly.
- **Key Tradeoffs Accepted**: the fake backend can differ from real Ollama, LM Studio or API streaming formats, so Phase 9's manual smoke tests with real apps stay required.
- **Environment Notes**: everything is pure Python and runs the same on Windows, macOS and Linux; CI runs the full suite on all three (TD-003). RouterBench is excluded from CI (pytest marker `bench`, off by default).
- **Coverage target**: ≥ 90% line coverage on `tinyrouter.routing` (the core); no hard target elsewhere.
