# Phase 2: Routing Core v0 (flat BM25 + budget + rules)

Goal: a pure `tinyrouter.routing` package that, given (request tools, messages, config), returns the tools to forward plus an explanation. No HTTP, no files, no global mutable state (R14). Two-step routing comes in Phase 3; the `search_tools` *definition* is added here (CP5), its *handling* in Phase 6.

## Summary

| # | Task | Requirements |
|---|------|-------------|
| 1 | Data models, errors, and tool index with cache | R2.2, R2.3, R9.2, R14.1, R14.2 |
| 2 | Token estimator and context budget | R4.1, R4.2 |
| 3 | Description shortening | R4.3, R4.4 |
| 4 | Deny list and always-on rules | R7.1, R7.2, R7.3 |
| 5 | Pass-through rule and routing switch | R8.1, R8.2, R1.4 |
| 6 | `select_tools`: flat BM25 selection, `tool_choice`, `search_tools` | R2.1–R2.4, R3.4, R3.5, R4.2, R4.3, R6.1 |
| 7 | Property tests CP1, CP2, CP3, CP4, CP5, CP7, CP8 + coverage | CP1–CP5, CP7, CP8; TD-008 |

## Dependencies

- [ ] Phase 1 merged to `main` (commit `12692a7`) and the CI run on it green
- [ ] Runtime deps present: `bm25s~=0.3.17`, `tiktoken~=0.14.0` (✔ in `uv.lock`)
- [ ] First tiktoken use downloads the `o200k_base` encoding (~4 MB) once and caches it; CI and offline runs need network on first use. Tests must not depend on it being pre-cached (use a session fixture that loads it once)

---

## Tasks

### Task 1: Data models, errors, and tool index with cache

**What:** Typed models for tools, config and selection; the TinyRouter error hierarchy; a BM25 `ToolIndex` built from tool name, description and parameter names, cached by content hash in an explicit cache object.

**Files:**
- Create: `src/tinyrouter/errors.py` — `TinyRouterError(message, hint)`, `DeniedToolError`, `ConfigError` (naming_conventions.md § Error State)
- Create: `src/tinyrouter/routing/__init__.py` — public API: `select_tools`, `RoutingConfig`, `Selection`, `ToolIndexCache`
- Create: `src/tinyrouter/routing/models.py` — `Tool` (frozen dataclass: `name`, `description`, `parameters` (dict), `raw` (the original dict, never mutated), `position` (index in request)); `RoutingConfig` (frozen dataclass, defaults: `routing_enabled=True`, `context_length=8192`, `budget_share=0.15`, `min_tools=3`, `max_tools=8`, `always_on=()`, `deny=()`, `history_turns=3`); `Selection` (frozen: `tools` (list of dicts to forward), `trimmed: bool`, `explanation` (dict: strategy, candidates, chosen names, dropped count, shortened count, tokens))
- Create: `src/tinyrouter/routing/tokenize.py` — `tokenize(text) -> list[str]`: split snake_case, camelCase, `__`, `.`, `-`, `/`; lowercase; drop a small English stopword set; keep digits
- Create: `src/tinyrouter/routing/index.py` — `parse_tools(raw_tools) -> list[Tool]` (accepts OpenAI `{"type":"function","function":{...}}` entries; anything malformed is kept as an opaque tool with empty text, never raises); `ToolIndex` (BM25 over tokenized name + description + parameter names; per-tool token counts precomputed; `scores(query_tokens) -> list[float]`); `ToolIndexCache` (LRU, max 32 entries, keyed by SHA-256 of canonical JSON of the tool list)

**AC:**
- [ ] `parse_tools` never raises on malformed entries (missing `function`, non-dict parameters, missing name); malformed entries are kept with `raw` intact (design §6 "Malformed tool definition")
- [ ] `Tool.raw` is the exact original object (identity or deep-equal); nothing in `routing` mutates input dicts (R2.3)
- [ ] Same tool list → same cache key → the same `ToolIndex` instance; a one-character change to any description → a different key (R9.2)
- [ ] No module-level mutable state in `tinyrouter.routing`; the cache is an object passed in by the caller (R14.1, R14.2)
- [ ] `pyright` strict passes on `src/tinyrouter/routing/`

---

### Task 2: Token estimator and context budget

**What:** Estimate tokens of each tool definition with tiktoken `o200k_base` and compute the per-request tool budget.

**Files:**
- Create: `src/tinyrouter/routing/budget.py` — `TokenCounter` (wraps a lazily loaded `o200k_base` encoding; `count_tool(raw) -> int` counts canonical compact JSON of the tool); `tool_budget(config) -> int = floor(context_length * budget_share * (1 - SAFETY_MARGIN))` with `SAFETY_MARGIN = 0.10` (TD-007: token estimates are approximate for local models)

**AC:**
- [ ] `tool_budget(RoutingConfig())` = `floor(8192 * 0.15 * 0.9)` = 1105 (R4.1 default, R4.2)
- [ ] Token counts per tool are computed once per `ToolIndex` and reused across requests (R9.2)
- [ ] `RoutingConfig` rejects invalid values at construction (`budget_share` not in (0, 1], `min_tools < 1`, `max_tools < min_tools`, `context_length < 256`) with `ConfigError` naming the field

---

### Task 3: Description shortening

**What:** Shrink a tool's token cost by shortening only description strings, never names or schema structure.

**Files:**
- Create: `src/tinyrouter/routing/shorten.py` — `shorten_tool(raw, level) -> dict` returning a **new** dict: level 1 = tool description cut to its first sentence (max 160 chars) and parameter descriptions to max 80 chars; level 2 = tool description max 80 chars, parameter descriptions removed. Applies recursively to nested `properties` / `items` description fields only

**AC:**
- [ ] Output differs from input only in `description` string values (R4.3); `name`, `type`, `required`, `enum`, `properties` keys, `items`, `default`, `format` and every non-description field are identical (R4.4, CP2)
- [ ] Input dict is not mutated
- [ ] Shortening never increases the token count
- [ ] Cut text ends cleanly (no split mid-word where avoidable; a trailing `…` marks cuts)

---

### Task 4: Deny list and always-on rules

**What:** Wildcard matching of tool names for the deny list and always-on list.

**Files:**
- Create: `src/tinyrouter/routing/rules.py` — `matches(name, patterns) -> bool` using case-sensitive `fnmatch.fnmatchcase` (so `github__*` covers server prefixes); `apply_deny(tools, config) -> list[Tool]`; `is_always_on(tool, config) -> bool`

**AC:**
- [ ] A denied tool is never in the output, even if it also matches always-on (deny wins) (R7.2, CP3)
- [ ] `tool_choice` naming a denied tool raises `DeniedToolError` with a hint naming the deny pattern (R7.3); the proxy maps it to HTTP 400 in Phase 5
- [ ] Always-on tools present in the request (and not denied) are always selected and count toward the budget (R7.1)
- [ ] Matching is case-sensitive and supports `*`, `?` and `[...]`

---

### Task 5: Pass-through rule and routing switch

**What:** Leave requests unchanged when routing can't help.

**Files:**
- Modify: `src/tinyrouter/routing/select.py` (created in Task 6; implement this as its first stage)

**AC:**
- [ ] No tools / empty tools → `Selection(tools=[], trimmed=False)`, and the caller forwards the request as-is (R1.4)
- [ ] `routing_enabled=False` → deny-filtered original tools in original order, `trimmed=False`, no `search_tools` (R8.2)
- [ ] When all deny-filtered tools fit the budget **and** count ≤ `max_tools` → those tools unchanged, original order, no `search_tools`, `trimmed=False` (R8.1, CP4)

---

### Task 6: `select_tools`: flat BM25 selection, `tool_choice`, `search_tools`

**What:** The orchestrator: deny → pass-through check → query from the latest user message → BM25 rank → always-on + `tool_choice` + ranked tools up to `max_tools` → fit budget (shorten, then drop lowest-ranked) → add `search_tools`.

**Files:**
- Create: `src/tinyrouter/routing/select.py` — `select_tools(raw_tools, messages, config, cache, counter, tool_choice=None) -> Selection`
- Create: `src/tinyrouter/routing/virtual.py` — `SEARCH_TOOL` definition: name `search_tools`, one required string parameter `query`, `additionalProperties: false` (TD-007 schema)

**AC:**
- [ ] Query text = text of the **latest user message** (string content or concatenated `text` parts of list content); no user message → rank by original order (R3.4 baseline; history window comes in Phase 3)
- [ ] Ranking is deterministic: equal scores keep the original request order (R3.5, CP8)
- [ ] `tool_choice` naming a tool removed by ranking → that tool is still forwarded (R2.4); `tool_choice` `"auto"`, `"none"`, `"required"` or absent → no effect
- [ ] Selected tools are forwarded in **original request order**, not rank order (fewer surprises for apps and caches)
- [ ] Budget fitting: shorten level 1, then level 2, then drop the lowest-ranked non-pinned tools until total tokens (including `search_tools`) ≤ budget; always-on and `tool_choice` tools are pinned and never dropped; if pinned tools alone exceed the budget, forward pinned + `search_tools` and set `explanation["over_budget"]=True` (design §6, CP7)
- [ ] Never more than `max_tools` real tools unless pinned tools alone exceed it; at least `min_tools` when that many are available and fit
- [ ] `search_tools` is added whenever any tool was removed (`trimmed=True`) (R6.1, CP5), and never when nothing was removed
- [ ] If an app already sends a tool named `search_tools`, the app's tool wins and the virtual one is not added; `explanation["search_tool_conflict"]=True` (prevents name collisions; Phase 6 then skips internal handling)

---

### Task 7: Property tests + coverage

**What:** Hypothesis property tests for every correctness property this phase can affect, plus unit tests, and ≥ 90% coverage on `tinyrouter.routing`.

**Files:**
- Create: `tests/routing/__init__.py`
- Create: `tests/routing/strategies.py` — Hypothesis strategies: random tool lists (0–300 tools; names from realistic `server__verb_noun` patterns plus random strings; nested parameter schemas with enums, required, items; occasional malformed entries), random conversations (string and list content, with and without user messages), random configs (valid ranges), random deny and always-on patterns
- Create: `tests/routing/conftest.py` — session-scoped `TokenCounter` fixture; fresh `ToolIndexCache` per test
- Create: `tests/routing/test_properties.py` — CP1, CP2, CP3, CP4, CP5, CP7, CP8
- Create: `tests/routing/test_tokenize.py`, `test_index.py`, `test_budget.py`, `test_shorten.py`, `test_rules.py`, `test_select.py` — example-based unit tests
- Modify: `pyproject.toml` — Hypothesis profile `ci` (`max_examples=200`, `deadline=None`) loaded in `tests/conftest.py` when `CI` is set; default profile `max_examples=100`
- Create: `tests/conftest.py`

**AC:**
- [ ] All seven property tests pass at 200 examples each
- [ ] `uv run pytest --cov=tinyrouter.routing --cov-fail-under=90` passes (TD-008)
- [ ] Mutation sanity: temporarily breaking deny filtering (CP3) and schema preservation (CP2) each makes at least one property test fail (recorded in the execute log, not committed)
- [ ] CI stays green on Windows, macOS and Linux × 3.11/3.12; total test time < 60 s locally

---

## Tests

| Test | File | Verifies |
|------|------|---------|
| `test_cp1_forwarded_tools_come_from_request` | `tests/routing/test_properties.py` | every forwarded tool ∈ original tools ∪ {`search_tools`} (CP1, R2.2) |
| `test_cp2_names_and_schemas_unchanged` | `tests/routing/test_properties.py` | forwarded tools equal originals except `description` strings (CP2, R2.3, R4.4) |
| `test_cp3_denied_tool_never_forwarded` | `tests/routing/test_properties.py` | no denied name in output; denied `tool_choice` → `DeniedToolError` (CP3, R7.2, R7.3) |
| `test_cp4_small_tool_lists_pass_through` | `tests/routing/test_properties.py` | fitting lists are unchanged, no `search_tools` (CP4, R8.1) |
| `test_cp5_search_tools_present_when_trimmed` | `tests/routing/test_properties.py` | `trimmed` ⇔ `search_tools` present (CP5, R6.1) |
| `test_cp7_selection_fits_budget` | `tests/routing/test_properties.py` | total tokens ≤ budget unless `over_budget` (CP7, R4.2) |
| `test_cp8_selection_is_deterministic` | `tests/routing/test_properties.py` | identical inputs → identical output, also via fresh caches (CP8, R3.5) |
| `test_r2_4_tool_choice_tool_kept` | `tests/routing/test_select.py` | named `tool_choice` tool forwarded even if low-ranked (R2.4) |
| `test_r7_1_always_on_kept_and_counted` | `tests/routing/test_rules.py` | always-on tools selected and counted (R7.1) |
| `test_r8_2_routing_disabled_passes_through` | `tests/routing/test_select.py` | `routing_enabled=False` → original deny-filtered list (R8.2) |
| `test_r9_2_index_cached_by_content` | `tests/routing/test_index.py` | same tools → same index; changed tools → new index (R9.2) |
| `test_r4_3_shortening_only_touches_descriptions` | `tests/routing/test_shorten.py` | shortening levels 1/2 (R4.3, R4.4) |
| `test_r4_1_default_budget` | `tests/routing/test_budget.py` | default budget = 1105 tokens (R4.1, R4.2) |
| `test_malformed_tools_never_raise` | `tests/routing/test_index.py` | malformed entries kept, no exception (design §6) |
| `test_ranking_prefers_matching_tool` | `tests/routing/test_select.py` | "read the file config.yaml" ranks `filesystem__read_file` in the selection over unrelated tools (R3.4) |
