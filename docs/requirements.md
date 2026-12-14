# Requirements: TinyRouter

## 1. Introduction

**What we're building:** TinyRouter is a small local proxy with an OpenAI-compatible API. It sits between an AI app (Open WebUI, Cherry Studio, Cline, Continue and so on) and a model backend (Ollama, LM Studio, the DeepSeek API, OpenRouter, vLLM). Apps that support MCP send **every** connected tool with each request. TinyRouter reads the conversation, picks the few tools that matter, and forwards only those, sized to fit the model's context window.

**Why:** small and local models fail when they're given too many tools. Llama 3.1 8B fails with 46 tools and succeeds with 19, and small models make up tool names that don't exist. Claude, OpenAI, Copilot and LiteLLM have built-in tool search; local-model users don't. MCP-server routers need an extra "search" step that small models handle badly. TinyRouter picks tools **before** the model runs. (See `ideation-universal-router.md`.)

**Project context:**
- Solo side project, a few hours a week, first public version in about 2–3 months.
- Free and open source; a **hosted cloud router** for agent builders may follow later as the paid product.
- Step 0 is **RouterBench**, a small benchmark that proves (or disproves) the routing approach before the full build.
- Runs on Windows, macOS and Linux.

**Out of scope for v1:** owner mode (TinyRouter connecting to MCP servers itself); the Anthropic API format; a hosted service; a GUI; learning from usage history.

## 2. Glossary

| Term | Meaning |
|------|---------|
| **App** | The chat or agent program the user talks to (Open WebUI, Cherry Studio, Cline and so on). It owns the MCP connections and runs tool calls. |
| **Backend** | The model server TinyRouter forwards to (Ollama, LM Studio, an OpenAI-compatible API). |
| **Tool** | One function definition in the request's `tools` array (usually from an MCP server). |
| **Filter mode** | TinyRouter's v1 mode: it only trims the `tools` array; the app still runs the tools. |
| **Category** | A group of related tools (for example Code, Files, Web, Git, Email, Calendar, 3D). The first step of routing. |
| **Two-step routing** | Pick the category or categories first, then rank tools inside them. |
| **Context budget** | The maximum share of the model's context window that tool definitions may use. |
| **Pass-through** | Forward the request unchanged (no trimming). |
| **Backup search** | A virtual `search_tools` tool that TinyRouter adds and answers itself, so the model can find a tool the router left out. |
| **Always-on tools** | Tools the user marks to always be forwarded. |
| **Deny list** | Tools or servers the user never wants forwarded. |
| **RouterBench** | The benchmark used to measure how well routers pick tools for small models. |

## 3. Requirements

### R1 — OpenAI-compatible proxy endpoint
**Traces to:** A4, A6
**User story:** As a local-model user, I want to point my app at TinyRouter by changing one base URL, so that I get better tool use without changing anything else.

1. THE System SHALL serve `POST /v1/chat/completions` and `GET /v1/models` in the OpenAI-compatible format.
2. THE System SHALL forward requests to one configured backend base URL, passing through the API key and model name unchanged.
3. THE System SHALL support streaming (`stream: true`) and non-streaming responses, keeping the backend's chunk order and content.
4. THE System SHALL forward requests that contain no `tools` without changing them.
5. THE System SHALL return backend errors to the app with the original status code and body.

### R2 — Tool-list filtering
**Traces to:** A1, A3
**User story:** As a local-model user with many MCP servers, I want each request to contain only the relevant tools, so that my small model picks the right one.

1. WHEN a request contains more tools than the pass-through threshold, THE System SHALL replace the `tools` array with the selected tools before forwarding.
2. THE System SHALL only forward tools that were in the original request, plus the backup search tool (R6).
3. THE System SHALL keep each forwarded tool's name and parameter schema exactly as they were.
4. THE System SHALL leave all other request fields (messages, temperature, tool_choice and so on) unchanged, except where `tool_choice` names a removed tool. In that case the named tool SHALL be forwarded too.

### R3 — Two-step routing
**Traces to:** A3, A5
**User story:** As a user, I want the router to understand what kind of task I'm asking for, so that it searches the right group of tools.

1. THE System SHALL assign every tool to one or more categories, using its name, description and server prefix.
2. THE System SHALL include a built-in category map for popular MCP servers (filesystem, git, GitHub, browser/Playwright, Blender and so on), which overrides automatic assignment.
3. FOR each request, THE System SHALL pick categories based on the latest user message plus a limited window of recent messages (default: the last 3 turns).
4. THE System SHALL rank tools within the chosen categories using BM25 keyword scoring (v1 baseline).
5. THE System SHALL produce the same selection for the same request and configuration (deterministic).

### R4 — Context-budget sizing
**Traces to:** A1, A6
**User story:** As a user of a model with a small context window, I want the tool list to always fit, so that my model doesn't break or forget my conversation.

1. THE System SHALL work out the model's context length from config, or from the backend if available (for example Ollama model info), with a default of 8,192 tokens.
2. THE System SHALL limit the forwarded tool definitions to a configurable share of the context (default 15%), within a minimum and maximum tool count (default 3 to 8).
3. WHEN the selected tools exceed the budget, THE System SHALL first shorten tool and parameter **descriptions**, then drop the lowest-ranked tools.
4. THE System SHALL never remove required parameters, parameter types or enum values when shortening.

### R5 — Widening when unsure
**Traces to:** A3
**User story:** As a user with a vague request, I want the router to cast a wider net instead of guessing wrong.

1. WHEN the top category's confidence is below a configurable threshold, THE System SHALL pick tools from the top 2 categories, still within the context budget (R4).
2. WHEN no category scores above a minimum, THE System SHALL rank across all tools (flat BM25) instead.

### R6 — Backup search tool
**Traces to:** A6, A3
**User story:** As a user, I want the model to be able to find a tool the router left out, so that a wrong pick doesn't block my task.

1. WHENEVER tools were removed from a request, THE System SHALL add a virtual `search_tools(query)` tool.
2. WHEN the model calls `search_tools`, THE System SHALL handle it internally: rank all of the request's original tools against the query, then send the request to the backend again with the found tools added. It SHALL NOT pass the `search_tools` call to the app.
3. THE System SHALL limit internal search rounds per request (default 2) to prevent loops.
4. Responses streamed to the app SHALL never contain `search_tools` calls.

### R7 — Always-on tools and deny list
**Traces to:** A4, A6
**User story:** As a user, I want control over which tools are always or never sent, so that I can fix routing mistakes and block tools I don't trust.

1. THE System SHALL forward always-on tools (matched by name or wildcard) whenever they appear in the request and aren't denied. They count toward the context budget.
2. THE System SHALL never forward denied tools (matched by name, wildcard or server prefix), even through backup search or `tool_choice`.
3. WHEN `tool_choice` names a denied tool, THE System SHALL return a clear error to the app instead of forwarding the request.

### R8 — Pass-through for small tool lists
**Traces to:** A7, A1
**User story:** As a user with only a few tools, I don't want the router to make anything worse.

1. WHEN all of the request's tools fit within the context budget and the maximum tool count, THE System SHALL forward the tools unchanged and add no backup search tool.
2. THE System SHALL let routing be switched off entirely through config (pure proxy mode) for debugging.

### R9 — Performance
**Traces to:** A7
**User story:** As a user, I don't want to feel the router.

1. THE System SHALL add at most 50 ms (p95) of routing overhead per request for up to 1,000 tools on a typical laptop, not counting backup search rounds.
2. THE System SHALL cache the tool index for an identical tool list across requests.
3. Streaming responses SHALL start forwarding the first backend chunk without waiting for the full response.

### R10 — Installation and configuration
**Traces to:** A4
**User story:** As a local-model user, I want to install and start it with one command.

1. THE System SHALL install and run with one command (`uvx tinyrouter` or `npx tinyrouter`, depending on the tech stack) on Windows, macOS and Linux.
2. THE System SHALL start with sensible defaults using only a backend URL (default `http://localhost:11434/v1`, Ollama).
3. THE System SHALL read optional settings from one config file (backend, port, budget, tool counts, always-on, deny list, stats opt-in).
4. THE System SHALL print the base URL to paste into the app, and a short check that the backend can be reached.

### R11 — Privacy and opt-in stats
**Traces to:** A4, A8
**User story:** As a privacy-minded local-model user, I want to be sure nothing about my chats leaves my PC unless I choose.

1. THE System SHALL send no data anywhere except to the configured backend, unless anonymous stats are switched on.
2. Anonymous stats SHALL be **off by default** and switched on only by an explicit config setting or a prompt the user accepts.
3. Stats payloads SHALL contain only aggregate numbers (for example tool count, categories chosen, tools forwarded, backup search used, latency, TinyRouter version). They SHALL NEVER contain message text, tool names, tool descriptions, tool arguments, tool results, API keys or IP-identifying data beyond what the transport needs.
4. THE System SHALL document exactly what is sent, and SHALL be able to print the next stats payload locally for inspection.

### R12 — Routing explanation and local log
**Traces to:** A3, A5
**User story:** As a user or developer, I want to see which tools were sent and why, so that I can trust and tune the router.

1. THE System SHALL optionally add debug headers to responses (chosen categories, number of tools forwarded and their names).
2. THE System SHALL offer an optional local routing log, off by default, written only to the user's machine.
3. THE System SHALL offer a CLI command that shows which tools would be picked for a sample prompt and tool list (dry run).

### R13 — RouterBench (step 0)
**Traces to:** A3, A5
**User story:** As the builder, I want to measure routing accuracy on small models before building more, so that I know the approach works and can publish numbers.

1. THE System SHALL include a benchmark harness that runs a set of prompts with known correct tools against catalogs of about 100 and 1,000 tools.
2. THE harness SHALL compare at least these strategies: all tools (no routing), flat BM25, two-step routing (TinyRouter), and at least one existing router where it can be run (for example MCP Semantic Gateway).
3. THE harness SHALL measure correct-tool rate (the right tool called), invalid tool-name rate, prompt tokens and added delay, on at least two ~8B local models.
4. THE harness SHALL produce a results table that can be reproduced (fixed seeds or temperature 0, versioned datasets).
5. THE project SHALL NOT move past the proxy prototype unless two-step routing beats "all tools" by at least 20 percentage points in correct-tool rate on the 1,000-tool catalog. If it doesn't, the routing approach is redesigned first.

### R14 — Ready for a hosted version later
**Traces to:** A8
**User story:** As the future business owner, I want the core to be reusable for a hosted router without rewriting it.

1. THE routing core SHALL be a separate module with no dependence on the local server, file system or global state, taking (request, config) and returning (selected tools, explanation).
2. THE System SHALL keep per-request state only for the duration of the request (no cross-user state in the routing core).

## 4. Assumption Coverage

| Assumption | Covered by |
|------------|------------|
| A1 Overload is real outside Claude and OpenAI | R2, R4, R8 |
| A2 Big apps build their own tool search | Risk monitored; R1 (any OpenAI-compatible app) limits exposure |
| A3 Two-step routing beats flat search | R3, R5, R6, R12, R13 |
| A4 Local users will adopt it (one base URL) | R1, R7, R10, R11 |
| A5 Beats existing routers | R3, R12, R13 |
| A6 Small models cope with the setup | R1, R4, R6, R7 |
| A7 Routing delay is small | R8, R9 |
| A8 Sustainable later (hosted) | R11, R14 |
