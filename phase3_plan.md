# Phase 3: Two-Step Routing (categories + widening)

Goal: category → tool routing with widening when unsure (R3, R5), selectable by config: `strategy = "two_step" | "flat"`. Still the pure `tinyrouter.routing` package: no HTTP, files or global mutable state (R14). Everything is deterministic (TD-007).

## Summary

| # | Task | Requirements |
|---|------|-------------|
| 1 | Category set | R3.1 |
| 2 | Automatic category assignment (keywords + BM25 against category descriptions) | R3.1, R9.2 |
| 3 | Built-in category map for popular MCP servers | R3.2 |
| 4 | Routing query from the latest user message plus the last N turns | R3.3 |
| 5 | Category confidence, top-1 vs top-2 widening, flat fallback; `strategy` config | R3.4, R5.1, R5.2, R4.2 |
| 6 | Property tests (CP8 across categories, CP1–CP7 under both strategies) + table-driven realistic prompts | R3.5, CP1–CP5, CP7, CP8; TD-008 |

## Dependencies

- [ ] Phase 2 merged to `main` (`4064b26`, CI green on 6 jobs): `select_tools`, `ToolIndex`, `ToolIndexCache`, `RoutingConfig` (incl. `history_turns`), `tokenize`, budget fitting
- [ ] No new runtime dependencies (bm25s, tiktoken already installed)

---

## Tasks

### Task 1: Category set

**What:** Define the fixed, ordered set of 13 categories, each with an ID, a one-line description and a keyword list.

**Files:**
- Create: `src/tinyrouter/routing/categories.py` — `Category` (frozen dataclass: `id`, `description`, `keywords: tuple[str, ...]`); `CATEGORIES: tuple[Category, ...]` in this fixed order: `code`, `files`, `git`, `web`, `search`, `email`, `calendar`, `docs`, `chat`, `data`, `3d`, `system`, `other`; `CATEGORY_IDS` (tuple of ids)

**AC:**
- [ ] Exactly these 13 IDs, lowercase single words (naming_conventions.md "Category IDs"), in the order above; the order is the deterministic tie-break everywhere (R3.5)
- [ ] Every category except `other` has a description and ≥ 8 keywords; keywords are already in `tokenize()` form (lowercase, no stopwords), checked by a test
- [ ] Keywords and descriptions are our own wording; no copied third-party text
- [ ] Module holds only immutable data (tuples, frozensets, `MappingProxyType`); the R14.1 module-state test covers it

---

### Task 2: Automatic category assignment

**What:** Assign each tool one or two categories from its name, description and server prefix, by scoring the tool's text against the category documents with BM25. *(Changed after review: the documents are the keywords only; descriptions are documentation, because their everyday words such as "list" and "object" misassigned tools. Scores come from a precomputed per-keyword table, which gives the same result much faster.)*

**Files:**
- Modify: `src/tinyrouter/routing/categories.py` — `CategoryIndex` (BM25 over the 13 static category documents, built once per `ToolIndex`); `assign_categories(tool, category_index) -> tuple[str, ...]`
- Modify: `src/tinyrouter/routing/index.py` — `ToolIndex` computes and caches `categories: tuple[tuple[str, ...], ...]` (one entry per tool position) and the per-request category documents (see Task 5), so assignment runs once per distinct tool list (R9.2)

**AC:**
- [ ] Query for a tool = name tokens twice + server-prefix tokens + description tokens (same weighting idea as `tool_tokens`)
- [ ] Assigned = top-scoring category, plus the second when its score ≥ 0.5 × top; ties broken by `CATEGORIES` order; never more than 2 (R3.1)
- [ ] A tool with no positive score, and every malformed (unnamed) entry, gets `("other",)`
- [ ] Built-in server map (Task 3) overrides this step entirely when the prefix is known (R3.2)
- [ ] Assignment never raises (malformed input, empty strings, non-ASCII, lone surrogates) and is deterministic
- [ ] Spot checks pass: `read_file` → `files`; `create_pull_request` → `git` or `code`; `send_email` → `email`; `navigate_to_url` → `web`; `create_event` → `calendar`; `run_query` with "SQL" in the description → `data`

---

### Task 3: Built-in category map for popular MCP servers

**What:** Parse a tool's server prefix and map well-known MCP servers straight to their categories, overriding automatic assignment.

**Files:**
- Modify: `src/tinyrouter/routing/categories.py` — `server_prefix(name) -> str | None`; `SERVER_CATEGORIES: Mapping[str, tuple[str, ...]]` (`MappingProxyType`)
- Modify: `docs/technology_decisions.md` — add a row to TD-007 "DETERMINISTIC components using externally-sourced constants": category keywords + server map, own lists, verified against RouterBench (Phase 4)

**AC:**
- [ ] `server_prefix`: the part before the first `__`, after dropping a leading `mcp__` (`mcp__github__create_issue` → `github`, `filesystem__read_file` → `filesystem`); `None` when there is no `__` (single `_` is too ambiguous to guess)
- [ ] Prefix normalised before lookup: lowercase, trimmed, `-`/`_` treated alike, and the words `mcp`/`server` removed from the ends (`mcp-server-git`, `git_mcp`, `Git` → `git`; `sql-server` → `sql`); a prefix that ends in a known server name also matches (`claude-ai-gmail` → gmail, `plugin-github-github` → github)
- [ ] Map covers at least: filesystem→files; git→git; github, gitlab→git+code; playwright, puppeteer, browser, fetch→web; brave-search, tavily, exa→search; gmail→email; google-calendar, calendar→calendar; notion, gdrive, google-drive→docs; slack, discord→chat; postgres, sqlite, supabase, memory→data; blender→3d; shell, terminal, desktop-commander, time→system
- [ ] Every mapped value uses valid `CATEGORY_IDS` (test); unknown prefixes fall back to Task 2
- [ ] A known prefix wins even when the description suggests another category (R3.2)

---

### Task 4: Routing query from the latest user message plus recent turns

**What:** Build the category-routing query from the latest user message plus up to `history_turns` earlier user messages.

**Files:**
- Create: `src/tinyrouter/routing/query.py` — move `latest_user_text` here from `select.py`; add `routing_query(messages, history_turns) -> list[str]`
- Modify: `src/tinyrouter/routing/select.py` — import `latest_user_text` from `query.py`
- Modify: `tests/routing/test_select.py` — update the `latest_user_text` import

**AC:**
- [ ] A "turn" is one earlier user message; assistant, system and tool messages are skipped (their text is mostly tool output and prompts, which mislead category scoring)
- [ ] Query tokens = latest user message tokens twice + tokens of up to `history_turns` previous user messages once; `history_turns=0` → latest message only (R3.3). *(Changed after review: categories are scored from the latest message and from the conversation separately; if the conversation points to a category the latest message lacks, both are used (top-2). So a long earlier message can't hide a clear new request, and a stray keyword in a follow-up ("do it for tomorrow too") can't hide the earlier task. Tools with equal scores alternate between the two chosen categories. Filler words ("too", "one", "other", "now"…) became stopwords, and "3D" now tokenizes to `3d`.)*
- [ ] String content and `{"type": "text"}` parts both count; other parts and malformed messages are ignored; never raises
- [ ] Tool ranking inside the chosen categories still uses the latest user message only (it says what to do *now*); flat strategy behaviour is unchanged from Phase 2

---

### Task 5: Category confidence, widening, flat fallback; `strategy` config

**What:** Score categories against the routing query, pick top 1 or top 2 (or fall back to flat) and rank tools from the chosen categories first, behind a new `strategy` setting.

**Files:**
- Create: `src/tinyrouter/routing/two_step.py` — `CategoryChoice` (frozen: `categories: tuple[str, ...]`, `confidence: float`, `mode: "top1" | "top2" | "flat"`); `choose_categories(query_tokens, tool_index, config) -> CategoryChoice`
- Modify: `src/tinyrouter/routing/index.py` — per tool list, a BM25 index over 13 *request* category documents = static category document + `tool_tokens` of every tool assigned to that category (cached with the `ToolIndex`)
- Modify: `src/tinyrouter/routing/models.py` — `RoutingConfig`: `strategy: str = "two_step"` (`"two_step"` | `"flat"`), `category_threshold: float = 0.6` (in [0.5, 1]), `category_min_score: float = 0.0` (≥ 0); type and range checks raise `ConfigError` naming the field, with a hint
- Modify: `src/tinyrouter/routing/select.py` — when `strategy == "two_step"`, order candidates: tools in the chosen categories (BM25 order), then all remaining tools (BM25 order) as fill; budget fitting, pinning and `search_tools` logic unchanged

**AC:**
- [ ] Confidence = top / (top + second) over category scores (1.0 when second is 0); a category with no rankable tools in the request (none assigned, or all denied, unnamed or pinned) scores 0
- [ ] confidence ≥ `category_threshold` → top category only (`mode="top1"`); below → top 2 (`mode="top2"`) (R5.1)
- [ ] top score ≤ `category_min_score` (e.g. a query with no matching words) → `mode="flat"`: rank across all tools exactly like `strategy="flat"` (R5.2)
- [ ] Candidates from chosen categories always come before the rest; if they fill fewer than the free slots, the rest are filled from the flat ranking of the other tools ("when unsure, send more"), still within budget (R4.2, R5.1). If the result has fewer than `min_tools` real tools and the flat order fits more, the flat order is used (`explanation["min_tools_fallback"]=True`)
- [ ] Ranking within the chosen categories is BM25 on the latest user message from the shared `ToolIndex` (R3.4); ties keep request order (R3.5)
- [ ] `strategy="flat"` gives the Phase 2 result (all Phase 2 example tests pass with `strategy="flat"`). One deliberate difference: the tokenizer now keeps acronym plurals whole ("URLs" → `urls`, was `ur` + `ls`)
- [ ] Explanation adds: `strategy` (`"two_step"` / `"flat_bm25"`), `categories` (chosen ids), `category_confidence` (rounded to 3 places), `category_mode`; pass-through and disabled paths are unchanged
- [ ] Pass-through (CP4), deny (CP3), pinned tools, `tool_choice`, `search_tools` (CP5) and budget (CP7) behave the same under both strategies
- [ ] Warm two-step `select_tools` on 1,000 realistic tools: median < 50 ms on the dev laptop (R9.1), measured by a `bench`-marked test and recorded in the execute log (not in CI)

---

### Task 6: Property tests and table-driven realistic prompts

**What:** Run all routing properties under both strategies, add a two-step determinism property, and add a table of realistic prompts over a realistic multi-server catalog.

**Files:**
- Modify: `tests/routing/strategies.py` — `configs()` draws `strategy`, `category_threshold`, `category_min_score`, `history_turns`; tool names include `mcp__<server>__…` and mapped server prefixes; conversations include several user turns
- Modify: `tests/routing/test_properties.py` — CP8 across categories; category-assignment properties
- Create: `tests/routing/catalog.py` — realistic catalog (~80 tools across ≥ 12 servers: filesystem, git, github, playwright, fetch, brave-search, gmail, google-calendar, notion, slack, postgres, memory, blender, shell, plus unprefixed tools), our own descriptions
- Create: `tests/routing/test_two_step.py` — unit + table-driven tests
- Create: `tests/routing/test_categories.py` — category set, assignment, server map, prefix parsing
- Create: `tests/routing/test_query.py` — routing query

**AC:**
- [ ] CP1, CP2, CP3, CP4, CP5, CP7 property tests pass with configs drawing both strategies (200 examples in CI)
- [ ] CP8: identical (request, config) → identical selection *and* explanation under `two_step`, including fresh vs reused `ToolIndexCache`
- [ ] Property: every tool gets 1–2 valid category ids; `choose_categories` returns 1 category for `top1`, 2 for `top2` (or 1 when only one category has tools), 0 for `flat`
- [ ] Table of ≥ 20 realistic prompts (e.g. "open the README in my project folder", "commit my changes with a message", "what's on my calendar tomorrow", "add a cube and a camera in the scene") with the expected category and expected tool: the expected category is among the chosen ones and the expected tool is forwarded for ≥ 18 of 20 under `two_step`; the flat count is printed for comparison, not asserted (the real comparison is RouterBench, Phase 4)
- [ ] Multi-turn table case: the category comes from an earlier turn when the latest message is vague ("do the same for the other one")
- [ ] Routing coverage stays ≥ 90%; full suite < 60 s; ruff, format and pyright (strict on `routing/`) clean
- [ ] Mutation sanity (execute log only): breaking the server-map override, and forcing `mode="top1"` always, each make at least one test fail

---

## Tests

| Test | File | Verifies |
|------|------|---------|
| `test_r3_1_category_set_is_fixed_and_ordered` | `tests/routing/test_categories.py` | 13 ids, order, keywords in tokenize form |
| `test_r3_1_assigns_expected_categories` | `tests/routing/test_categories.py` | spot checks (read_file → files, …) |
| `test_r3_1_at_most_two_categories` | `tests/routing/test_categories.py` | second only when ≥ 0.5 × top |
| `test_r3_1_unmatched_and_malformed_tools_are_other` | `tests/routing/test_categories.py` | fallback to `other`, never raises |
| `test_r3_2_server_prefix_parsing` | `tests/routing/test_categories.py` | `mcp__`, `__`, no prefix → None |
| `test_r3_2_prefix_normalisation` | `tests/routing/test_categories.py` | `mcp-server-git`, `git_mcp`, `Git` → git |
| `test_r3_2_server_map_overrides_assignment` | `tests/routing/test_categories.py` | known prefix beats description |
| `test_r3_2_server_map_values_are_valid_ids` | `tests/routing/test_categories.py` | every mapped id exists |
| `test_r9_2_categories_cached_with_index` | `tests/routing/test_index.py` | assignment runs once per tool list |
| `test_r3_3_latest_message_weighted_twice` | `tests/routing/test_query.py` | query weighting |
| `test_r3_3_history_window_limits_turns` | `tests/routing/test_query.py` | `history_turns` 0 / 3 / more than available |
| `test_r3_3_skips_non_user_messages` | `tests/routing/test_query.py` | assistant/system/tool skipped |
| `test_r5_1_confident_query_uses_top_category` | `tests/routing/test_two_step.py` | `mode="top1"` |
| `test_r5_1_unsure_query_widens_to_two` | `tests/routing/test_two_step.py` | `mode="top2"` |
| `test_r5_2_no_match_falls_back_to_flat` | `tests/routing/test_two_step.py` | `mode="flat"` equals flat result |
| `test_r5_1_fill_from_other_tools_when_categories_small` | `tests/routing/test_two_step.py` | fill order, budget kept |
| `test_r3_4_ranking_inside_category_uses_latest_message` | `tests/routing/test_two_step.py` | BM25 on latest message |
| `test_flat_strategy_matches_phase_2` | `tests/routing/test_two_step.py` | `strategy="flat"` unchanged |
| `test_config_rejects_invalid_values` (new cases) | `tests/routing/test_budget.py` | `strategy`, `category_threshold`, `category_min_score` |
| `test_r3_3_multi_turn_category_from_history` | `tests/routing/test_two_step.py` | vague follow-up uses earlier turn |
| `test_r3_realistic_prompts_table` | `tests/routing/test_two_step.py` | ≥ 18/20 expected tool forwarded (two_step) |
| `test_cp8_two_step_is_deterministic` | `tests/routing/test_properties.py` | CP8 across categories |
| `test_cp1`…`test_cp7` (existing, both strategies) | `tests/routing/test_properties.py` | CP1–CP5, CP7 under two_step |
| `test_category_assignment_properties` | `tests/routing/test_properties.py` | 1–2 valid ids per tool |
| `test_bench_two_step_latency_1000_tools` (marker `bench`) | `tests/routing/test_two_step.py` | R9.1 median < 50 ms warm |
