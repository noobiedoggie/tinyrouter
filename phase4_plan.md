# Phase 4a: RouterBench — data + harness

Phase 4 is split in two:
- **4a (this plan):** implementation_plan tasks 1–4: models, catalogs, prompts and the harness, ending with a smoke run.
- **4b (planned later):** tasks 5–8: optional external router, full runs, results table and charts, token-estimate check, and the go/no-go decision.

User decision: `all_tools` runs at **8,192** (what default users get) **and** at the **largest context that fits fully on the 8 GB GPU** (the best case for no routing). The go/no-go gate in 4b uses the best-case run.

## Summary

| # | Task | Requirements |
|---|------|-------------|
| 1 | Ollama + models + context profiles | R13.3, R13.4 (TD-006) |
| 2 | Tool catalogs from real MCP servers (~100, ~1,000) | R13.1, R13.4 |
| 3 | Prompt set (≥ 150) with expected tools | R13.1, R13.3 |
| 4 | Harness `bench/run.py` (all_tools, flat_bm25, two_step) + smoke run | R13.2, R13.3, R13.4, CP8 |

## Dependencies

- [ ] Phase 3 is merged: `main` == `6f575c3`, and CI is green on all 6 jobs (verified).
- [ ] **Ask the user before installing:** Ollama for Windows (via winget), then pulling `qwen3:8b` and `llama3.1:8b`, about 10 GB in total.
- [ ] About 15 GB of free disk space.
- [ ] Node.js/npx for running MCP servers' `tools/list`. Check it is installed. **Ask the user before fetching any npm or PyPI server package.**
- [ ] tiktoken encoding is cached locally (it downloads on first use, see the Phase 3 warning).
- [ ] No new Python dependencies in 4a. httpx is already a dependency; matplotlib waits for 4b.

---

## Tasks

### Task 1: Ollama + models + context profiles

**What:** Install Ollama, pull both models, and create fixed-context model aliases (8k and max) so every run gets the same context, seed and temperature through the OpenAI-compatible `/v1` API (TD-006).

**Files:**
- Create: `bench/models/qwen3-8b-8k.Modelfile`, `bench/models/llama3.1-8b-8k.Modelfile`.
  - Each has `FROM <model>`, `PARAMETER num_ctx 8192`, `PARAMETER temperature 0` and `PARAMETER seed 42`.
- Create: `bench/models/qwen3-8b-max.Modelfile`, `bench/models/llama3.1-8b-max.Modelfile`, using the `num_ctx` found below.
- Create: `bench/README.md`. It covers:
  - the install and pull commands
  - the server settings (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`)
  - the `ollama create` commands
  - the max-context results
  - how to run the harness

**AC:**
- [ ] `ollama list` shows `qwen3:8b` and `llama3.1:8b` (Q4_K_M), and the 4 aliases. Model digests are recorded in `bench/README.md` (R13.4).
- [ ] Max context is found per model:
  - Try steps of 16,384, 24,576, 32,768 and 40,960, and 65,536 / 131,072 for Llama.
  - The largest value where `ollama ps` shows **100% GPU** with a full context of tools loaded is chosen.
  - Each tried value and its result is recorded in `bench/README.md`.
- [ ] Qwen3 thinking is switched off in the same way for every strategy. The method is recorded in the README and in each run header.
- [ ] One manual `/v1/chat/completions` call with one tool returns a `tool_calls` entry and `usage.prompt_tokens` for each alias.

---

### Task 2: Tool catalogs from real MCP servers

**What:** Collect real tool definitions from permissively licensed MCP servers and build `catalog_100.json` and `catalog_1000.json` from them in a repeatable way.

**Files:**
- Create: `bench/data/servers/<server>.json`, one file per server. Each holds:
  - `server`, `source_url`, `license`
  - `version` or the commit it was taken from
  - `method`: `tools_list` (the running server's `tools/list` output) or `source` (copied from its code or README at that commit)
  - `tools`: the OpenAI function format
- Create: `bench/build_catalogs.py`. It is deterministic. Its steps:
  1. Load the server files.
  2. Name each tool `<server>__<tool>`, like real clients do, so names stay unique.
  3. Write `bench/data/catalog_1000.json`.
  4. Write `bench/data/catalog_100.json`, a fixed subset of the 1,000 catalog.
  - Each catalog has `version`, `built_from` (the server list) and `tools`.
- Create: `bench/data/SOURCES.md`, a table of server, source URL, license, version or commit, method and tool count.

**AC:**
- [ ] Only MIT, Apache-2.0, BSD or ISC servers. Each server's license is recorded and checked against its repo.
- [ ] `catalog_1000.json` has 950–1,050 tools from real servers, with **no made-up tools**.
  - If fewer real tools can be found, stop and ask the user. Don't pad the catalog.
- [ ] Tool definitions keep their real names, descriptions and parameter schemas. Only the `<server>__` prefix is added.
- [ ] The catalog covers every routing category (code through 3d, plus system and other). It also includes servers that are **not** in `SERVER_CATEGORIES`, so unknown servers are tested too.
- [ ] `catalog_100.json` is a subset of `catalog_1000.json`, spread over at least 8 categories.
- [ ] Running `build_catalogs.py` twice produces byte-identical files (R13.4).
- [ ] No personal data in any data file: no local username, no `C:\Users` paths, no emails other than those in published tool text.

---

### Task 3: Prompt set

**What:** Write the prompts in our own wording, each with the tool name or names that count as a correct call.

**Files:**
- Create: `bench/data/prompts.json`. Each entry has `version` and `prompts`:
  - `id`, `category`, `kind` (`direct` | `vague` | `multi_turn`)
  - `messages`: OpenAI chat messages. Multi-turn entries hold earlier user and assistant text turns; the last message is from the user.
  - `expected`: a list of acceptable tool names. Any one of them counts as correct.

**AC:**
- [ ] At least 150 prompts. Every `expected` name exists in `catalog_1000.json`.
- [ ] At least 100 prompts have all their expected tools inside `catalog_100.json`.
- [ ] Every routing category except `other` has at least 8 prompts.
- [ ] At least 25 `vague` prompts, which describe the goal without naming the tool's words.
- [ ] At least 25 `multi_turn` prompts, including follow-ups like "do the same for tomorrow".
- [ ] Prompts are not copied from tool descriptions. A test checks that no prompt shares a run of 6 or more words with its expected tool's description.
- [ ] Unique ids. The file is pretty-printed and sorted by id, so diffs stay small.

---

### Task 4: Harness + smoke run

**What:** Add `bench/run.py`. It runs prompts against a catalog with one strategy and one model alias, scores each call, and appends one JSONL row per prompt.

**Files:**
- Create: `bench/__init__.py`, `bench/run.py`.
  - **Loading and validation:** load and validate the catalogs and prompts, and compute each data file's sha256.
  - **Strategies:**
    - `all_tools`: every catalog tool, unchanged.
    - `flat_bm25` and `two_step`: `select_tools` with `RoutingConfig(strategy=..., context_length=<alias num_ctx>)`, one `ToolIndexCache` per catalog, timed with `perf_counter`.
  - **Model calls:** httpx POST to `/v1/chat/completions` with `temperature=0`, `seed=42` and a `max_tokens` cap.
  - **Backup search:** if the model calls `search_tools`, rank the catalog's tools against its query with `select_tools`, then send the request again with the found tools. At most 2 rounds, matching R6 and the Phase 6 plan.
  - **Scoring:** `correct` means the first tool call that isn't `search_tools` names a tool in `expected`. `invalid_name` means a call names a tool that wasn't sent that round. A run with no tool call counts as not correct.
  - **Output:** a JSONL row per prompt with:
    - model, alias, num_ctx, catalog, strategy, prompt_id
    - called, correct, invalid_name, no_call, backup_rounds, tools_sent
    - prompt_tokens (round 1, plus the total), estimated_tokens (TinyRouter's `TokenCounter` estimate for round 1)
    - truncated (prompt_tokens ≥ num_ctx − 64)
    - routing_ms, latency_ms, categories, error
  - **Header row:**
    - tinyrouter version and git sha, model digest, the data files' sha256
    - seed, temperature, thinking setting and the declared server settings
  - **Resume:** skip prompts already written for the same (alias, catalog, strategy).
  - **Command line:** `--model-alias --catalog {100,1000} --strategy --out --limit --base-url`.
  - Default output path: `bench/results/<date>_<model>.jsonl`. With `--smoke`, it writes to `bench/results/smoke/` instead.
- Create: `tests/bench/__init__.py`, `tests/bench/test_run.py`, `tests/bench/test_data.py`, `tests/bench/test_routerbench.py`.
- Modify: `pyproject.toml`. Add `pythonpath = ["."]` to the pytest settings and `"bench"` to pyright's `include`.
- Modify: `.gitignore`. Add `bench/results/smoke/`.

**AC:**
- [ ] All 3 strategies run end to end on both catalogs. `all_tools` sends every tool. The routed strategies send what `select_tools` returns, plus `search_tools` when tools were trimmed (R13.2).
- [ ] Every metric from R13.3 is recorded per row:
  - correct-tool rate inputs, invalid tool-name rate, prompt tokens from `usage.prompt_tokens` (the same as Ollama's `prompt_eval_count`)
  - routing time and total delay, and whether backup search was used
- [ ] When a prompt is truncated by the context (`truncated`), it is flagged and still scored. It is never dropped.
- [ ] HTTP errors and timeouts (300 s) are written as rows with `error` set. The run continues, and the final summary prints the error count. Nothing is swallowed silently.
- [ ] The same inputs give the same `tools_sent` for routed strategies (CP8). A test runs a strategy twice and compares.
- [ ] The header and rows contain no message text beyond prompt ids, no local paths and no usernames.
- [ ] Tests that don't need Ollama run in CI (not marked `bench`). They use `httpx.MockTransport` as a fake backend. Coverage:
  - scoring
  - backup-search rounds, including the 2-round cap
  - invalid-name detection
  - error rows
  - resume
- [ ] **Smoke run:** 10 prompts × 3 strategies × both catalogs on `qwen3-8b-8k`, plus `all_tools` on `qwen3-8b-max`, finish with 0 error rows. The summary is shown to the user, and nothing is committed from `smoke/`.
- [ ] `uv run pytest`, `ruff check`, `ruff format --check` and `pyright` are clean, and coverage stays ≥ 99% for `tinyrouter`.

---

## Tests

| Test | File | Verifies |
|------|------|---------|
| test_catalogs_are_valid_openai_tools | `tests/bench/test_data.py` | parse with `parse_tools`, unique names, size ranges |
| test_catalog_100_is_subset_of_1000 | `tests/bench/test_data.py` | subset rule |
| test_every_server_has_permissive_license_and_source | `tests/bench/test_data.py` | each `servers/*.json` license is in the allow-list and listed in SOURCES.md |
| test_build_catalogs_is_deterministic | `tests/bench/test_data.py` | rebuild gives byte-identical output |
| test_prompt_set_coverage | `tests/bench/test_data.py` | ≥ 150 prompts, ≥ 8 per category, ≥ 25 vague, ≥ 25 multi-turn, ≥ 100 valid on catalog_100 |
| test_expected_tools_exist | `tests/bench/test_data.py` | every expected name is in catalog_1000 |
| test_prompts_do_not_copy_descriptions | `tests/bench/test_data.py` | no shared run of 6+ words |
| test_no_personal_data_in_bench_data | `tests/bench/test_data.py` | no username, `C:\Users` or local paths |
| test_score_correct_invalid_no_call | `tests/bench/test_run.py` | scoring rules |
| test_backup_search_answers_and_caps_rounds | `tests/bench/test_run.py` | `search_tools` loop, at most 2 rounds |
| test_all_tools_sends_full_catalog | `tests/bench/test_run.py` | baseline strategy |
| test_routed_strategy_is_deterministic | `tests/bench/test_run.py` | CP8 for the harness |
| test_http_error_becomes_error_row | `tests/bench/test_run.py` | no silent failures |
| test_truncation_flag | `tests/bench/test_run.py` | `truncated` set near num_ctx |
| test_resume_skips_done_prompts | `tests/bench/test_run.py` | resume |
| test_header_has_versions_and_no_personal_data | `tests/bench/test_run.py` | R13.4 and privacy |
| test_bench_two_step_vs_all_tools | `tests/bench/test_routerbench.py` | `@pytest.mark.bench`: live smoke against Ollama, skipped if it can't be reached |
