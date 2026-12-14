# Ideation: Universal Router

## Meta
- Status: Ready for Kickoff
- Last Updated: 2026-12-14
- Sessions: 3
- Related: [ideation.md](ideation.md) (DeepRoute, the DeepSeek-website version of the same router idea)

## 1. Origin
- **Entry Type**: Solution (spun off from the DeepRoute ideation)
- **Initial Statement**: "Run ideation for Universal Router" — the category router from DeepRoute, turned into a standalone MCP server that sits in front of thousands of tools and passes the AI only the relevant ones, for any MCP client.
- **Refined Problem Statement**: Connecting an AI app to many MCP servers makes it worse, not better. Every tool definition fills the context window: about 77K tokens before work begins with 50+ tools, according to community benchmarks. Tool-selection accuracy also drops sharply (13.6% with every tool loaded vs 43.1% with retrieval, per RAG-MCP), and users report DeepSeek answering worse when MCP is switched on. Claude solves this with built-in tool search, but most other AI apps and models, especially cheap and local ones, have no fix. Users must either connect fewer tools or accept worse answers.

## 2. Jobs to be Done
- **Primary Job**: Connect as many tools as I want to my AI app without it getting slower, more expensive or more confused.
- **Related Jobs**:
  - Pick the right tool for a request without the user naming it.
  - Manage many MCP servers in one place (one config instead of one per app).
  - Keep small-context local models (Ollama, LM Studio) usable with tools.
  - Save tokens and money with paid APIs.
- **Current Alternatives**:
  - **Connecting fewer servers by hand:** free, but you lose capability and keep switching configs.
  - **Anthropic Tool Search / Claude Code lazy loading:** solves it well, but only for Claude.
  - **Composio's built-in search tools (COMPOSIO_SEARCH_TOOLS):** search within Composio's own catalog only, not your other servers.
  - **Docker MCP Gateway Smart Search:** find and add servers during a session; needs Docker.
  - **Open-source gateways (MCP Semantic Gateway, MCPlex):** proxies that return the top matching tools; young, developer-focused.
- **Switching Triggers**: Adding one more MCP server and the AI starts picking wrong tools. Hitting context or token limits. A local model breaking when tools are connected. A big API bill from tool definitions alone.

## 3. User Segments

### Segment 1: Power users of non-Claude AI apps
- **Context**: Use Cherry Studio, Cline, LM Studio, Open WebUI or similar with DeepSeek, Qwen, GPT or local models, with 5+ MCP servers connected.
- **Motivation**: "Connect everything once, and the AI just finds the right tool", like Claude's tool search but for any model.
- **Ability Barriers**: Must be one line to install (npx or uvx) and one config entry. Won't rewrite existing configs. Worried a router adds latency or hides the tool they need.
- **Potential Prompts**: The AI calling the wrong tool; the context limit hit on a local model; an MCP directory full of tempting servers.

### Segment 2: Developers building AI agents on cheap models
- **Context**: Build agents with DeepSeek's or other cheap APIs and need many tools without paying for huge prompts.
- **Motivation**: Lower token cost and better tool accuracy with no change to their agent code.
- **Ability Barriers**: Need proof (benchmarks), reliability, self-hosting, a clear license.
- **Potential Prompts**: Token bill review; an agent failing in tests because of a wrong tool choice.

## 4. Market Landscape

### Direct Competitors
| Competitor | What They Do | Strengths | Weaknesses | Pricing |
|------------|--------------|-----------|------------|---------|
| [MCP Semantic Gateway](https://pypi.org/project/mcp-semantic-gateway/0.1.2/) | Proxy: the agent states its task, then the tool list returns the top-k tools from a local vector index (MiniLM embeddings). | Very close to the idea; runs locally. | v0.1 and experimental; the agent has to call a special context tool first; flat search only. | Free (open source) |
| [MCPlex](https://github.com/ModernOps888/mcplex) | Rust gateway with a semantic router and a meta-tool pattern. | Fast; avoids dumping every tool into context. | Young; aimed at developers; no benchmarks found. | Free (open source) |
| [Easy MCP Proxy](https://pypi.org/project/easy-mcp-proxy/) | Filtered or combined "tool views" plus a search mode. | Flexible. | Experimental; mostly manual setup. | Free |
| [Docker MCP Gateway Smart Search](https://www.docker.com/blog/dynamic-mcps-stop-hardcoding-your-agents-world/) | `mcp-find` / `mcp-add`: the agent finds and adds catalog servers during a session. | Big brand; big catalog. | Needs Docker; finds servers, not the best tool for each prompt. | Free with Docker |
| [MetaMCP](https://github.com/metatool-ai/metamcp) / [mcp-proxy](https://docsearch.algolia.com/mcp/docs/repo/tbxark/mcp-proxy) / [mcp-funnel](https://socket.dev/npm/package/mcp-funnel) / combine-mcp | Combine many servers into one, with **manual** tool filtering (namespaces, wildcards). | Mature-ish; popular as all-in-one setups. | You choose tools by hand; nothing automatic for each prompt. | Free (open source) |

### Indirect Competitors
| Solution | How it's used for this job | Gap it leaves |
|----------|---------------------------|---------------|
| [Anthropic Tool Search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool) / Claude Code | Built-in deferred tool loading (regex and BM25). | Claude only. |
| [OpenAI tool search](https://developers.openai.com/api/docs/guides/tools-tool-search) | Hosted tool search over deferred tools, MCP supported. | OpenAI API only. |
| [GitHub Copilot CLI tool search](https://docs.github.com/en/copilot/concepts/agents/copilot-cli/tool-search), [LiteLLM MCP tool search](https://docs.litellm.ai/docs/mcp_tool_search) | Built into those tools or proxies. | Tied to that product; LiteLLM is developer-oriented. |
| Cursor's tool cap and manual disabling | Cursor reportedly sends only the first ~40 tools; users switch tools off by hand ([forum](https://forum.cursor.com/t/tools-limited-to-40-total/67976)). | Manual. Cursor later added "Dynamic Context Discovery"; current limit unclear. |
| Composio / Zapier search tools | Search within their own catalog. | Don't cover your other servers. |
| Enterprise gateways ([Obot](https://obot.ai/blog/obot-ai-secures-35m-seed-to-build-enterprise-mcp-gateway/), [Runlayer](https://techcrunch.com/2025/11/17/mcp-ai-agent-security-startup-runlayer-launches-with-8-unicorns-11m-from-khoslas-keith-rabois-and-felicis)) | Security, access and audit for companies. | Aimed at enterprises and security, not tool choice for individuals. |

### Market Signals
- **The big players have shipped tool search:** Anthropic, OpenAI, GitHub Copilot CLI and LiteLLM all have it now. For Claude and GPT users the problem is largely **solved**; what remains is everyone else (local models, smaller apps, cheap APIs).
- **Local models suffer badly:** Llama 3.1 8B fails a benchmark with 46 tools but succeeds with 19 ([HN](https://hn.svelte.dev/item/45002048)); small models make up tool names when given too many ([Speakeasy](https://www.speakeasy.com/mcp/tool-design/less-is-more.md)); a Claude Code issue reports 200+ tool definitions overwhelming qwen3:8b ([GitHub](https://github.com/anthropics/claude-code/issues/25857)).
- **Tool retrieval is hard and unsolved:** the best model on the ToolRet benchmark (43k tools) scores only nDCG@10 33.8 ([arXiv 2503.01763](https://arxiv.org/abs/2503.01763)). Hierarchical (category → tool) routing exists in research (AnyTool, 16k APIs), but there's no standard benchmark for it.
- **Money is going to enterprise MCP gateways:** Obot $35M seed (2025), Runlayer $11M seed (2025), Manufact $6.3M (Feb 2026). These focus on security and management, not individual users.

### Opportunity Gaps
- **Local and small-model users:** big apps have tool search; Ollama and LM Studio users don't, and they're hit hardest (19 tools OK, 46 fail). A router aimed at **small context windows** is clearly underserved.
- **Automatic, not manual:** the popular all-in-one servers (MetaMCP, mcp-funnel) make you pick tools by hand; the automatic ones are v0.1 experiments.
- **Proven quality:** no gateway publishes a benchmark. A router that **shows its accuracy** (for example on ToolRet or HumanMCP) would stand out to developers.
- **Works with any app:** use the meta-tool pattern (a `search_tools` tool plus a `call_tool` tool), which every MCP client supports, rather than relying on clients refreshing their tool lists.

## 5. Assumptions Log

| ID | Assumption | Category | Importance | Confidence | Evidence | Validation Strategy |
|----|------------|----------|------------|------------|----------|---------------------|
| A1 | Tool overload is still a real problem for users **outside** Claude and OpenAI | Problem | High | High | Local model reports (19 vs 46 tools; qwen3:8b with 200+ tools); Cursor's cap; DeepSeek with MCP reports | Monitor: watch whether Cherry Studio, LM Studio, Cline and Ollama add their own tool search |
| A2 | Big apps will keep adding built-in tool search, so the market shrinks to local models, small apps and cheap APIs | Market | High | High | Anthropic, OpenAI, Copilot CLI, LiteLLM already have it | Choose the target users on purpose: local and small-model users first |
| A3 | Two-step routing (category → tool) is more accurate than plain search | Solution | High | Low | AnyTool supports hierarchy for 16k APIs; Dynamic ReAct says plain search returns sets that are too big or miss tools; no direct comparison found | Build a quick test on ToolRet/HumanMCP: flat vs two-step, measuring top-5 accuracy |
| A4 | Local-model users will add one MCP server (npx or uvx) and move their other servers behind it | User | High | Low | Aggregators like MetaMCP are popular, so people already accept a "one server in front" setup | Post a prototype in r/LocalLLaMA and r/ollama; count installs and issues |
| A5 | We can clearly beat MCP Semantic Gateway, MCPlex and Easy MCP Proxy | Market | High | Low | All are young and none publish benchmarks; differences in quality are unknown | Run all of them on the same benchmark |
| A6 | The meta-tool pattern (search_tools + call_tool) works with every MCP client and small models can use it | Solution | High | Medium | Same pattern as Claude's Tool Search and Composio; unproven for 7–8B models that already struggle with multi-step tool calls | Test with qwen3:8b and Llama 3.1 8B in Ollama + Cherry Studio |
| A7 | Routing adds little delay (<200 ms with a small local embedding model) | Solution | Medium | Medium | MCP Semantic Gateway uses MiniLM locally | Measure in the prototype |
| A8 | It can be sustainable as a free open-source project, with paid features later (hosted version, team configs) | Market | Medium | Low | Funding is going to enterprise gateways, not tools for individuals | Decide during kickoff; start open source |

### Priority Matrix
- **Test First** (High Importance, Low Confidence): A3, A4, A5
- **Monitor** (High Importance, Medium/High Confidence): A1, A2, A6
- **Validate Later** (lower priority): A7, A8

## 6. Solution Hypotheses

### Key insight from prior-art research
An **MCP server never sees the user's prompt**, only the tool calls the model chooses to make. So a router built as an MCP server can only work by making the model call a `search_tools` tool first: an **extra step**, which is exactly what small models are bad at. OpenClaw even keeps tools directly visible for local Ollama models by default, and warns that extra discovery steps can cancel out the savings. A router that sits **between the app and the model** (an OpenAI-compatible proxy) *does* see the prompt, so it can pick tools *before* the model runs, with no extra step.

### SCAMPER notes
- **Substitute:** replace "the model searches for tools" with "the router picks tools before the model runs" (→ H1).
- **Eliminate:** cut the extra discovery step; cut wordy tool descriptions (compress them to fit 4K–8K contexts).
- **Adapt:** borrow BM25 keyword search (it roughly matched an 8B embedding model at picking tools — TDS) and usage-based learning (Tool2Vec, DTDR).
- **Reverse:** benchmark first, build second (→ H3), so the router launches with proof.
- **Combine:** the proxy (H1) plus the meta-tool server (H2) as a backup when the first pick misses.

### Hypothesis 1: "TinyRouter" — a tool-picking proxy for local and small models (Recommended)
- **Description**: A small local server with an OpenAI-compatible endpoint that you put between your app (Open WebUI, Cherry Studio, Continue, Cline and so on) and your model (Ollama, LM Studio or any API). It connects to all your MCP servers. For each message it:
  1. picks a **category** (Code, Files, Web, Apps, 3D and so on),
  2. ranks tools inside that category with **BM25 first** (embeddings optional),
  3. sends the model only the **top 3–8 tools**, with shortened descriptions sized to fit the model's context, plus a `search_tools` backup tool in case the pick was wrong,
  4. runs the tool calls against the real MCP servers.

  Setup: change one base URL, and existing MCP configs (Claude Desktop, Cursor, Cherry Studio format) are imported automatically.
- **Key Differentiator**: picks tools **before** the model runs (no extra step for small models), sized to the context window, two-step routing, with **published accuracy numbers**. The competing gateways are MCP servers that need the extra step, or manual filters.
- **Target Segment**: Segment 1 (local and small-model power users), then Segment 2 (agent builders on cheap APIs).
- **Validates Assumptions**: A3, A4, A5, A6, A7
- **Key Risks**: apps must let users change the base URL (most do, but not all); streaming and tool-call formats differ between providers; a wrong pick means the model never sees the right tool (hence the backup tool); Ollama or LM Studio could build this in.
- **Prior Art**: LiteLLM is a proxy but uses the meta-tool pattern (`mcp_tool_search` / `mcp_tool_call`). Instruction-Tool Retrieval reports up to 95% fewer tokens per step and a 32% gain in routing accuracy with per-step retrieval. BM25 roughly matched an 8B embedding model at picking tools.

### Hypothesis 2: "RouterMCP" — a meta-tool MCP server
- **Description**: One MCP server that sits in front of all your other servers and exposes just `search_tools(query)` and `call_tool(name, args)`, with two-step category → tool ranking inside.
- **Key Differentiator**: works with **every** MCP app (no base URL change needed); category → tool ranking inside.
- **Target Segment**: users of MCP apps that don't allow a custom endpoint, and bigger models.
- **Validates Assumptions**: A3, A5, A6
- **Key Risks**: the extra step hurts small models (the main target); the pattern is now **standard and common** (recommended in MCP's client best practices; built into LiteLLM, OpenClaw, Spring AI, Hermes Agent), so it's hard to stand out.
- **Prior Art**: MCP client best practices (progressive discovery), LiteLLM, OpenClaw, Spring AI Tool Search, MCP Semantic Gateway, MCPlex.

### Hypothesis 3: "RouterBench" — an open benchmark for small-model tool routing
- **Description**: An open benchmark and leaderboard: real MCP tool catalogs (100 → 1,000 tools) × small models (Qwen 8B, Llama 8B, Gemma) × routers (none, BM25, embeddings, two-step, MCP Semantic Gateway, MCPlex, Easy MCP Proxy). Measures right-tool %, tokens and delay.
- **Key Differentiator**: nobody publishes router accuracy for small models; the benchmark makes the project the reference point.
- **Target Segment**: Segment 2 (developers), plus the local-LLM community.
- **Validates Assumptions**: A3, A5 directly
- **Key Risks**: a benchmark alone isn't a product; it may show that two-step routing doesn't help.
- **Prior Art**: ToolRet, HumanMCP, RAG-MCP's MCP stress test.

### Recommendation
**Pursue Hypothesis 1 (TinyRouter), with H3 as step 0 and H2 as its backup mode.**
- Picking tools before the model runs is the one design that fits the users who suffer most (small models fail with extra steps and with 46+ tools), and **no competitor found does it**.
- Step 0 (a small RouterBench) answers A3 and A5 in about a week: if two-step BM25 routing doesn't beat flat search, simplify before building more.
- The backup `search_tools` tool covers wrong picks and turns H2 into a feature, not a separate product.

Key risks to monitor: Ollama, LM Studio or Open WebUI building tool search in (A2); differences in tool-call formats between providers; wrong picks.
Critical assumptions to validate early: **A3** (two-step beats flat), **A5** (beats existing routers), **A4** (local users will change a base URL).

### Earlier seeds (kept for reference)
- Seed: categories from DeepRoute (Code, Files, Apps, Web, 3D) as the first routing layer, then search inside the category. Two-step routing may beat plain semantic search, which Dynamic ReAct found returns overloaded or incomplete tool sets.

## 7. Open Questions for /kickoff

### Requirements Questions
- [ ] Which apps are supported first (Open WebUI, Cherry Studio, Continue, Cline, LM Studio)? Which of them allow a custom base URL?
- [ ] Which model backends first: Ollama only, or any OpenAI-compatible API (DeepSeek, OpenRouter)?
- [ ] How many tools per request (fixed 5, or sized to the model's context length)?
- [ ] Which categories, and who assigns tools to them: automatic (from descriptions) or a hand-made map for popular servers?
- [ ] Should a few always-on tools be user-configurable (for example file read/write)?

### Technical Questions
- [ ] Language: Python (uvx, close to the ML tooling) or TypeScript (npx, close to the MCP SDKs)?
- [ ] Streaming and tool-call formats across Ollama, OpenAI-style APIs and others: how much translation is needed?
- [ ] Ranking: BM25 only at first, or a small local embedding model too? How should the routing decision use the last few messages, not just the latest one?
- [ ] How to shorten tool descriptions safely without losing required parameters?
- [ ] How to import existing MCP configs (Claude Desktop JSON, Cursor, Cherry Studio)?
- [ ] Benchmark design: which datasets (ToolRet, HumanMCP, our own MCP catalogs), which small models, which metrics?

### Business Questions
- [ ] Open-source license (MIT vs Apache-2.0)?
- [ ] Sustainability: donations, a paid hosted version, or team features later?
- [ ] Launch channels: r/LocalLLaMA, r/ollama, Hacker News (with benchmark results), the MCP Discord?

### User Research Gaps
- [ ] A4: will local users change their app's base URL to a proxy? (Ask in r/LocalLLaMA with a demo GIF.)
- [ ] How many MCP servers and tools do local-model users actually have connected?
- [ ] Which apps and models are most common among local-model users who use MCP?

## 8. Research Log
| Date | Topic | Source | Key Findings |
|------|-------|--------|--------------|
| 2026-12-14 | Tool overload evidence (from DeepRoute) | RAG-MCP arXiv 2505.03275; Cursor forum; Cherry Studio | Retrieval improves tool selection 3× and cuts prompt tokens >50%. DeepSeek reportedly gets worse with many MCP tools on. |
| 2026-12-14 | Existing MCP routers and gateways | arXiv 2603.20313, arXiv 2509.20386 (Dynamic ReAct), PyPI mcp-semantic-gateway, GitHub MCPlex, Docker blog | Several gateways already return only the top-k matching tools by meaning. Dynamic ReAct says plain semantic search returns overloaded or incomplete sets. No independent benchmark comparing gateways. |
| 2026-12-14 | Built-in tool search in AI apps | Anthropic docs and engineering blog, VentureBeat, LiteLLM docs | Claude's Tool Search Tool (regex and BM25, defer_loading) and Claude Code lazy loading cut tokens ~85% (community figures). Claude only. Cursor's support unknown. |
| 2026-12-14 | Aggregators and proxies | MetaMCP, tbxark mcp-proxy, mcp-funnel, combine-mcp, Easy MCP Proxy | Many combine servers into one with manual filtering; only Easy MCP Proxy has a search mode (experimental). |
| 2026-12-14 | Big apps adding tool search | OpenAI docs, GitHub Copilot docs, Cursor forum | OpenAI hosted tool search with MCP support; Copilot CLI tool search; Cursor's ~40-tool cap then "Dynamic Context Discovery" (current limit unclear). |
| 2026-12-14 | Two-step / hierarchical retrieval | AnyTool, ToolRet (arXiv 2503.01763), Tool2Vec, ToolScope | Hierarchy exists in research (AnyTool). Retrieval is hard: best ToolRet nDCG@10 33.8. No benchmark of category → tool routing. |
| 2026-12-14 | Local models with many tools | Claude Code issue #25857, HN, Speakeasy, Continue issue, Ollama guides | Llama 3.1 8B: 46 tools fail, 19 succeed. Small models make up tool names. Ollama's default 4096 context is too small for tool lists. |
| 2026-12-14 | Funding | SiliconANGLE, TechCrunch, Obot blog, Dealroom | Obot $35M, Runlayer $11M, Manufact $6.3M: money flows to enterprise gateways and security. |
| 2026-12-14 | Prior attempts: meta-tool pattern | MCP client best practices, LiteLLM, OpenClaw, Spring AI, Hermes Agent, DEV | search_tools/call_tool is now standard. OpenClaw: extra discovery steps can cancel out the savings, and it keeps tools directly visible for local Ollama. No published 8B results. |
| 2026-12-14 | Prior attempts: retrieval techniques | ITR (arXiv 2602.17046), Tool2Vec, DTDR, NTILC, ToolScope, TDS | Per-step retrieval: up to 95% fewer tokens, +32% routing accuracy. BM25 roughly matched an 8B embedding model. Usage-based and history-aware retrieval helps. |
