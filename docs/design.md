# Design: TinyRouter

## 1. Overview

**Problem:** apps that support MCP send every connected tool with each model request. Small and local models (around 8B) can't cope: accuracy drops sharply past ~20 tools, they make up tool names, and tool definitions fill small context windows. MCP-server routers need an extra search step that small models handle badly.

**Approach:** TinyRouter is an OpenAI-compatible proxy in **filter mode**. The app keeps its MCP servers and still runs every tool call. TinyRouter only rewrites the request's `tools` array: it picks categories, ranks tools with BM25, fits them to a context budget, and adds a backup `search_tools` tool that it answers itself. Step 0 is **RouterBench**, which proves the approach on ~8B models before the full build.

```
 App (Open WebUI / Cherry Studio / Cline)      owns MCP servers, runs tools
        │  POST /v1/chat/completions  (messages + ALL tools)
        ▼
 TinyRouter ── routing core: categorize → rank (BM25) → fit budget → + search_tools
        │  same request, tools trimmed to 3–8
        ▼
 Backend (Ollama / LM Studio / DeepSeek API / OpenRouter)
```

## 2. Key Design Principles

1. **Do no harm.** If routing can't help (few tools, no tools, routing off), forward the request unchanged. A request should never be worse with TinyRouter than without it.
2. **Never trap the model.** Whenever tools are removed, the model can still reach them through backup search. Wrong picks cost time, never the task.
3. **Change nothing but the tool list.** Tool names and parameter schemas stay exactly the same; only descriptions may be shortened. The app sees normal backend responses.
4. **Nothing leaves the PC unless the user says so.** Stats are opt-in and never include content.
5. **Measure before building.** RouterBench numbers decide whether to continue past the prototype. Routing is deterministic so results can be reproduced.

## 3. Technology Approach

*To be decided by `/tech-stack`.* Questions it must answer: Python (uvx) vs TypeScript (npx); HTTP server and streaming library; BM25 implementation; token counting for budget sizing; how tests and the benchmark harness run; packaging for Windows, macOS and Linux.

## 4. Correctness Properties

| ID | Property | Validates |
|----|----------|-----------|
| CP1 | For any request, every forwarded tool is either in the original request's `tools` or is the virtual `search_tools`. | R2.2, R6.1 |
| CP2 | For any forwarded tool, its `name` and `parameters` (required fields, types, enums) are identical to the original; only `description` text may differ. | R2.3, R4.4 |
| CP3 | For any request, no denied tool is ever forwarded: not by ranking, always-on, `tool_choice` or backup search. | R7.2, R7.3 |
| CP4 | For any request without `tools`, or whose tools fit the budget and maximum count, the forwarded `tools` equal the original and `search_tools` is absent. | R1.4, R8.1 |
| CP5 | For any request where tools were removed, `search_tools` is present in the forwarded request. | R6.1 |
| CP6 | For any response returned to the app, no tool call names `search_tools`. | R6.2, R6.4 |
| CP7 | For any request, the forwarded tool definitions fit within the context budget, unless the always-on tools alone exceed it (then only always-on tools plus `search_tools` are sent). | R4.2, R7.1 |
| CP8 | For any two identical (request, config) pairs, the routing core returns identical selections. | R3.5, R13.4 |
| CP9 | For any stats payload, no field contains message text, tool names, descriptions, arguments, results or keys. | R11.3 |
| CP10 | For any request, fields other than `tools` (and `tool_choice` handling per R2.4 and R7.3) are forwarded unchanged. | R2.4 |

## 5. Business Logic Flows

### Flow: Route a chat request
Trigger: the app sends `POST /v1/chat/completions`.
Preconditions: TinyRouter is running and the backend URL is configured.

1. If `tools` is missing or empty, or routing is off: forward unchanged and stream back. **End.**
2. Remove denied tools from the list.
   - If `tool_choice` names a denied tool: return a 400 error explaining that the tool is denied. **End.**
3. Look up or build the tool index for this exact tool list (cache key = hash of the tool definitions).
4. Work out the context budget (model context length × budget share).
5. If all remaining tools fit the budget and the maximum count: forward with the deny-filtered list, without `search_tools`. **End.**
6. Build the routing query from the latest user message plus recent turns.
7. Score categories.
   - If top confidence ≥ threshold: use the top category.
   - If it's below the threshold: use the top 2 categories.
   - If none reach the minimum: rank all tools (flat).
8. Rank tools in the chosen categories with BM25.
9. Selection = always-on tools + `tool_choice` tool (if any) + ranked tools, up to the maximum count.
10. Fit to budget: shorten descriptions, then drop the lowest-ranked tools until it fits.
11. Add `search_tools`. Forward the request.
12. Watch the response for a `search_tools` call → **Backup search flow**. Otherwise stream the response to the app unchanged.

Postconditions: the app received a normal backend response; CP1–CP7 hold.

### Flow: Backup search
Trigger: the backend response calls `search_tools(query)`.
Preconditions: tools were removed in step 11.

1. If the round limit is reached: forward the request with the top tools for the query, without `search_tools`, so the model must answer with what it has.
2. Rank all original (non-denied) tools against `query` using BM25.
3. Add the top results to the selection, fit to budget (dropping the lowest-ranked earlier picks if needed).
4. Send the request to the backend again with the updated tools (the `search_tools` exchange isn't added to the conversation the app sees).
5. Continue at **Route a chat request** step 12.

Postconditions: the app never sees `search_tools` (CP6).

### Flow: RouterBench run
Trigger: the builder runs the benchmark command.
Preconditions: datasets are present and the local models are pulled.

1. Load the prompt set (prompt → expected tool or tools) and tool catalogs (~100 and ~1,000 tools).
2. For each model × catalog × strategy (all tools, flat BM25, two-step, external routers): send each prompt at temperature 0.
3. Record: correct tool called, invalid tool name, prompt tokens, added delay, backup search used.
4. Write a results table and raw results file, tagged with versions.
5. Check the go/no-go gate: two-step vs all tools on the 1,000-tool catalog ≥ +20 points of correct-tool rate.

### Flow: Opt-in stats
Trigger: stats are switched on and the reporting interval has passed.

1. Aggregate counters only (requests, tool counts, categories chosen per bucket, backup search rate, latency percentiles, version).
2. Check the payload against the allow-list of fields (CP9); if any field is outside it, drop the payload.
3. Send. On failure, drop it silently (never retry with content, never block requests).

## 6. Error Handling Strategy

Philosophy: **fail open toward pass-through, fail closed on deny rules.** If routing breaks, the user still gets a working answer with the original tools; a denied tool is never sent.

| Error | System Response |
|-------|-----------------|
| Backend unreachable | Return 502 with a clear message ("TinyRouter can't reach backend at URL"), and log locally. |
| Backend error (4xx/5xx) | Pass the status and body through unchanged. |
| Routing core throws or times out (>200 ms) | Forward with the deny-filtered original tools (pass-through), add a debug header `x-tinyrouter-fallback`, log locally. |
| Malformed tool definition from the app | Skip that tool for ranking but keep it if it would otherwise be forwarded (pass-through); never crash. |
| `tool_choice` names a denied tool | Return 400 with an explanation. |
| Always-on tools alone exceed budget | Send always-on + `search_tools`, and warn once in the log. |
| Backup search round limit hit | Final request without `search_tools`; the model answers with what it has. |
| Unknown model context length | Use the default (8,192) and log once per model. |
| Stats send fails | Drop silently; never affects requests. |
| Bad config file | Refuse to start, with a message naming the bad setting and line. |

## 7. Testing Strategy

- **Unit tests** for the routing core: categorizing, BM25 ranking, budget fitting, description shortening, deny and always-on rules, widening thresholds.
- **Property-based tests** for CP1–CP10: generate random tool lists (0–2,000 tools, random schemas), random conversations and configs, and assert each property. Priority properties: CP2 (schemas untouched), CP3 (deny never leaks), CP6 (`search_tools` never reaches the app), CP8 (determinism), CP9 (stats contain no content).
- **Proxy integration tests** against a fake OpenAI-compatible backend: streaming and non-streaming, tool calls, backup search round trips, error pass-through, pass-through for small tool lists.
- **Real-app smoke tests** (manual, before release): Open WebUI and Cherry Studio with Ollama on Windows; CI runs the automated tests on Windows, macOS and Linux.
- **RouterBench** is both the acceptance test for R13.5 and the source of the published numbers.
