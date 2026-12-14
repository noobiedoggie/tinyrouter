# Implementation Plan: TinyRouter

## Overview

TinyRouter is a local, OpenAI-compatible proxy in **filter mode**: it trims each request's `tools` array to the few tools that matter (category → BM25 → context budget), adds a backup `search_tools` it answers itself, and forwards to any OpenAI-compatible backend (Ollama, LM Studio, DeepSeek, OpenRouter). Python 3.12, Starlette, httpx, Rich; tests with pytest + Hypothesis; shipped through PyPI (`uvx tinyrouter`).

**Approach**: build the **routing core first** as a pure module, then **prove it with RouterBench (go/no-go checkpoint)** *before* writing the proxy. Only if two-step routing beats "all tools" by ≥ 20 points does the build continue. Pace: a few hours a week, ~2–3 months to v0.1.0.

Inputs: [requirements.md](requirements.md) (R1–R14), [design.md](design.md) (CP1–CP10, flows), [technology_decisions.md](technology_decisions.md) (TD-001–TD-008), [naming_conventions.md](naming_conventions.md).

## Phase 0: Technology Stack Decisions ✅
Complete; see [technology_decisions.md](technology_decisions.md).

---

## Phase 1: Project Scaffolding & CI
**Goal**: an empty but correctly configured project that installs, lints, type-checks and tests on Windows, macOS and Linux.
**Tasks**:
1. `uv python install 3.12`; `uv init --package tinyrouter` with the `src/tinyrouter/` layout.
2. Add dependencies (starlette, uvicorn, httpx, bm25s, tiktoken, rich, platformdirs) and dev dependencies (pytest, pytest-asyncio, pytest-cov, hypothesis, ruff, pyright).
3. Configure ruff, pyright and pytest in `pyproject.toml` (the `bench` marker is off by default).
4. Add `.gitattributes` (`* text=auto eol=lf`), `.gitignore`, `LICENSE` (choose MIT or Apache-2.0), and a stub `README.md`.
5. CLI entry point `tinyrouter` with `--version` (prints through Rich).
6. Create the GitHub repo with `gh`; push.
7. CI workflow: ruff, pyright, pytest on windows/macos/ubuntu × Python 3.11/3.12 using `astral-sh/setup-uv`.
8. `.github/dependabot.yml` + the auto-merge workflow (see Maintenance).
**Deliverable**: green CI on all three OSes; `uv run tinyrouter --version` works locally.

## Phase 2: Routing Core v0 (flat BM25 + budget + rules)
**Goal**: a pure `tinyrouter.routing` module that, given (request tools, messages, config), returns the selected tools plus an explanation.
**Tasks**:
1. Tool model and index: parse OpenAI `tools` entries; build a BM25 index from name + description + parameter names; cache by a hash of the tool definitions (R9.2).
2. Token estimator (tiktoken `o200k_base`) and context budget (R4.1–R4.2).
3. Description shortening that never touches names, parameters, types, required fields or enums (R4.3–R4.4).
4. Deny list and always-on rules with wildcards and server prefixes (R7).
5. Pass-through rule for small tool lists (R8.1) and the `routing.enabled` switch (R8.2).
6. Flat BM25 selection over the latest user message (two-step routing comes in Phase 3).
7. Unit tests + **Hypothesis property tests for CP1, CP2, CP3, CP4, CP5, CP7, CP8**.
**Deliverable**: `select_tools(request, config) -> Selection` with ≥ 90% coverage and passing property tests.

## Phase 3: Two-Step Routing (categories + widening)
**Goal**: category → tool routing with widening when unsure, as designed in R3/R5.
**Tasks**:
1. Category set (Code, Files, Git, Web, Search, Email, Calendar, Docs, Chat, Data, 3D, System, Other).
2. Automatic category assignment from tool name, description and server prefix (keyword lists + BM25 against category descriptions).
3. Built-in category map for popular MCP servers (filesystem, git, GitHub, Playwright/browser, Blender, fetch, memory, Slack, Gmail and so on), overriding automatic assignment.
4. Routing query from the latest user message plus the last N turns (default 3).
5. Category confidence, top-1 vs top-2 widening, flat fallback (R5).
6. Extend property tests (CP8 determinism across categories) and add table-driven tests with realistic prompts.
**Deliverable**: two-step routing selectable by config (`strategy = "two_step" | "flat"`), both fully tested.

## Phase 4: RouterBench & Go/No-Go Checkpoint ⛔
**Goal**: measure the routing strategies on ~8B local models and decide whether to continue (R13).
**Tasks**:
1. Install Ollama; pull `qwen3:8b` and `llama3.1:8b` (Q4_K_M); set context 8,192.
2. Build tool catalogs (~100 and ~1,000 tools) from real MCP servers' published tool lists, saved as versioned JSON in `bench/data/`.
3. Write the prompt set (≥ 150 prompts) with expected tool name(s), covering every category, vague prompts and multi-turn prompts.
4. Harness (`bench/run.py`, pytest marker `bench`): strategies `all_tools`, `flat_bm25`, `two_step`; temperature 0 and a fixed seed; records correct-tool rate, invalid-tool-name rate, prompt tokens (from Ollama `prompt_eval_count`), routing time.
5. Optional: add one existing router (MCP Semantic Gateway) as a comparison strategy if it can run offline.
6. Results: a Markdown table + raw JSONL; **load the `dataviz` skill**, then render the charts (SVG/PNG, light and dark) with matplotlib.
7. Check the token-estimate error against `prompt_eval_count`; adjust the budget's safety margin (TD-007).
8. **Go/no-go checkpoint (R13.5)**: `two_step` vs `all_tools` on the 1,000-tool catalog, ≥ +20 points correct-tool rate on both models.
   - **Pass** → continue to Phase 5.
   - **Fail** → stop; analyze misses; redesign routing (for example embeddings or better categories); rerun before any proxy work.
**Deliverable**: `bench/RESULTS.md` with tables and charts, and a written go/no-go decision.

## Phase 5: Proxy Core (non-streaming)
**Goal**: a working OpenAI-compatible proxy that applies the routing core to non-streaming requests.
**Tasks**:
1. Starlette app: `GET /v1/models` (pass-through), `POST /v1/chat/completions`.
2. httpx async client to the backend: forward headers (including `Authorization`), body and status; pass errors through (R1.5).
3. Apply `select_tools`; handle `tool_choice` naming a removed tool (R2.4) or a denied tool (R7.3 → 400).
4. Fail open: if routing raises or takes > 200 ms, forward the deny-filtered original tools and set `x-tinyrouter-fallback` (design §6).
5. In-memory fake backend (Starlette over `httpx.ASGITransport`) for tests; **property test CP10** (fields other than tools unchanged).
6. **Early compatibility check**: confirm which target apps send native OpenAI `tools` (Open WebUI, Cherry Studio, Continue, LM Studio clients) vs. tools written into the prompt text (where filter mode can't help). Record it in the README.
**Deliverable**: `uv run tinyrouter serve` proxies non-streaming requests with routing; tests pass on CI.

## Phase 6: Streaming + Backup Search
**Goal**: full streaming support and the internal `search_tools` loop (R6, CP6).
**Tasks**:
1. SSE streaming pass-through: forward content chunks immediately (R9.3).
2. Buffer tool-call deltas until the tool name is known; if it's `search_tools`, hold it back; otherwise stream it on.
3. Backup search flow: validate the arguments (schema `{query: string}`, ≤ 500 chars), rank the original non-denied tools, send the request to the backend again with the found tools, at most 2 rounds (TD-007).
4. Same flow for non-streaming responses.
5. Debug headers: `x-tinyrouter-categories`, `x-tinyrouter-tools`, `x-tinyrouter-search` (R12.1).
6. Tests: streaming with and without tool calls, a search round trip, the round limit, malformed search arguments; **property test CP6**.
**Deliverable**: streaming works end to end against the fake backend; `search_tools` never reaches the app.

## Phase 7: CLI, Config & Rich Terminal UI
**Goal**: the polished command-line experience from TD-005 and the setup experience from R10.
**Tasks**:
1. TOML config (`tomllib`) in the `platformdirs` config folder + `--config` override; validation that names the bad setting and line.
2. Context length detection from Ollama (`/api/show`) with config override and the 8,192 default (R4.1).
3. `tinyrouter serve`: Rich startup panel (version, backend ✔/✖ with a fix hint, **base URL to paste**, config path).
4. `--verbose` live request log (tools in → out, categories, ms, search used).
5. `tinyrouter route --dry-run`: a table of picked tools, scores and categories for a sample prompt and tool file (R12.3).
6. Optional local routing log (off by default) in the platformdirs data folder (R12.2).
7. Accessibility: `NO_COLOR`, `--no-color`, plain output when not a terminal, ASCII fallback.
**Deliverable**: `uvx`-style install → `tinyrouter serve` → paste URL works; the terminal looks clean on Windows Terminal, macOS and Linux.

## Phase 8: Opt-in Stats (preview only)
**Goal**: privacy-safe stats ready for later sending (TD-004, R11).
**Tasks**:
1. In-memory aggregate counters (requests, tool-count buckets, category counts, search rate, latency percentiles, version).
2. Payload builder with a strict field allow-list; anything outside the list drops the payload.
3. `tinyrouter stats --preview` (Rich pretty print); `stats.enabled` default false; empty `stats.endpoint` = nothing sent.
4. `PRIVACY.md` listing every field.
5. **Property test CP9** (generate random conversations with secrets; assert none appear in payloads).
**Deliverable**: `stats --preview` shows exactly what would be sent; nothing leaves the PC.

## Phase 9: Real-App Testing & Performance
**Goal**: prove it works with real apps and meets R9.
**Tasks**:
1. Smoke tests on Windows with Ollama + **Open WebUI** and + **Cherry Studio**, each with many MCP servers connected; note any format differences and fix them.
2. Performance test: routing overhead p95 ≤ 50 ms for 1,000 tools (cached index) on the laptop; record the numbers.
3. Check on A2: confirm none of Ollama, LM Studio or Open WebUI have shipped built-in tool search; if one has, note it in positioning.
4. `/ai-governance audit` against TD-007.
**Deliverable**: a compatibility table in the README; performance numbers; audit passed.

## Phase 10: Release & Launch
**Goal**: v0.1.0 on PyPI with a convincing launch.
**Tasks**:
1. Check the PyPI name (fallback `tinyrouter-mcp`); create the PyPI account; set up trusted publishing.
2. Release workflow (`uv build` → PyPI on GitHub Release).
3. README: what and why, 30-second setup, compatibility table, **RouterBench charts**, privacy summary, config reference.
4. **Launch video + GIF** with the `launch-video` and `reel-export` skills (an app with 200 tools → TinyRouter → right tool).
5. Tag `v0.1.0`; post to r/LocalLLaMA, r/ollama and Hacker News (Show HN) with benchmark numbers.
**Deliverable**: `uvx tinyrouter` works for anyone; the launch post is live.

---

## Phase Dependencies

```
P1 Scaffolding
 └─► P2 Routing core v0
      └─► P3 Two-step routing
           └─► P4 RouterBench ⛔ go/no-go
                ├─(fail)─► back to P3 (redesign routing)
                └─(pass)─► P5 Proxy core
                            └─► P6 Streaming + backup search
                                 └─► P7 CLI, config, Rich UI
                                      ├─► P8 Stats preview   (can run in parallel with P9 task 2)
                                      └─► P9 Real apps + performance
                                           └─► P10 Release & launch
```

## Risk Areas & Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Two-step routing doesn't beat "all tools" by 20 points (A3) | Medium | High | Checkpoint in P4 **before** the proxy is built; fallbacks: embeddings (small local model), better category map, larger top-k. |
| Some apps write tools into the prompt text instead of the native `tools` field (filter mode can't help) | Medium | High | Early check in P5 task 6; target apps with native tool calling; document compatibility; owner mode stays a P2 idea. |
| Streaming tool-call formats differ (Ollama vs OpenAI vs others) | High | Medium | Buffer only tool-call deltas; test against real backends in P9; keep the fake backend matched to recorded real streams. |
| Token estimates off for local models, so the budget overflows | Medium | Medium | Measure against `prompt_eval_count` in P4; adjust the safety margin. |
| 8 GB VRAM makes benchmark runs slow | High | Low | Run overnight; cache results; keep the prompt set ≈150–300. |
| Ollama, LM Studio or Open WebUI ship their own tool search (A2) | Medium | High | Check in P9; position TinyRouter as backend-agnostic, benchmarked and configurable; the hosted router for agent builders becomes the main bet. |
| PyPI name taken | Medium | Low | Fallback name decided in P10. |
| Solo time is limited, so the project drifts | Medium | Medium | Small phases, each producing something testable; the P4 checkpoint prevents wasted proxy work. |

## Success Criteria

- [ ] CI green on Windows, macOS and Linux (Python 3.11 + 3.12).
- [ ] All CP1–CP10 property tests pass; ≥ 90% coverage on `tinyrouter.routing`.
- [ ] RouterBench: `two_step` ≥ +20 points correct-tool rate over `all_tools` on the 1,000-tool catalog, on Qwen3 8B and Llama 3.1 8B (R13.5).
- [ ] Routing overhead p95 ≤ 50 ms for 1,000 tools (R9.1).
- [ ] Works with Open WebUI and Cherry Studio + Ollama on Windows, streaming included.
- [ ] `uvx tinyrouter` installs and runs with defaults; the startup panel shows the base URL (R10).
- [ ] Nothing leaves the machine by default; `stats --preview` matches `PRIVACY.md` (R11).
- [ ] `/ai-governance audit` matches TD-007.
- [ ] v0.1.0 on PyPI; README with charts; launch video and GIF published.
- [ ] 3-month goal: ~500 GitHub stars and the first requests for a hosted version (tracked, not a release requirement).

## Maintenance

### Dependency Updates

**Dependabot configuration** — create `.github/dependabot.yml` during Phase 1 (scaffolding):
- Schedule: `monthly` (not daily or weekly, which keeps the noise down for a solo project)
- Ecosystems: `uv` (Python dependencies) and `github-actions`
- Group all dependencies into a single PR per ecosystem
- Set `open-pull-requests-limit: 5`

**Auto-merge workflow** — create `.github/workflows/dependabot-auto-merge.yml`:
- Auto-merge patch and minor version bumps when CI passes (squash merge)
- Major version bumps need manual review
- Uses `dependabot/fetch-metadata` to detect the update type

**Pinning strategy**:
- Compatible-release pins where possible (`~=3.2` style in `pyproject.toml`); `uv.lock` holds the exact resolved versions
- Exact pins only for tools whose behavior changes break the build (ruff, pyright)

### Quarterly Maintenance Cycle

Pick one day per quarter to:
1. Merge any outstanding grouped Dependabot PR
2. Check runtime end-of-life dates (Python); upgrade if within 6 months of end of life
3. Review announcements from PyPI, GitHub Actions and the Ollama and OpenAI API formats (tool-calling or streaming changes)
4. Run the full test suite (plus a short RouterBench smoke run) and publish a patch release if needed

**Exception**: critical or high security advisories get action within 1 week.

### What Doesn't Need Regular Updates

- Infrastructure platforms (PyPI, GitHub): no action unless a breaking change is announced
- Runtime versions: once a year, or when end of life approaches
- Dev tooling (ruff, pyright): only when it blocks something
