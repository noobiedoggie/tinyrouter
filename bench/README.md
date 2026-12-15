# RouterBench

Measures how well small local models pick the right tool when TinyRouter trims the tool list, compared with sending every tool (R13). Not part of the package and not run in CI (the `bench` pytest marker).

## Setup (Windows, NVIDIA 8 GB)

1. Install Ollama: `winget install --id Ollama.Ollama -e`. Tested with Ollama 0.40.22.
2. Pull the models:
   ```
   ollama pull qwen3:8b
   ollama pull llama3.1:8b
   ```

   | Model | Quantization | Digest |
   |---|---|---|
   | `qwen3:8b` | Q4_K_M | `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` |
   | `llama3.1:8b` | Q4_K_M | `46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e` |

3. Start a separate Ollama server for the benchmark. Its settings apply only to that server process, so the normal Ollama install is left alone (PowerShell):
   ```powershell
   $env:OLLAMA_HOST = "127.0.0.1:11435"; $env:OLLAMA_FLASH_ATTENTION = "1"
   $env:OLLAMA_KV_CACHE_TYPE = "q8_0"; $env:OLLAMA_NUM_PARALLEL = "1"; $env:OLLAMA_MAX_LOADED_MODELS = "1"
   ollama serve
   ```
4. Create the fixed-context aliases. Each one fixes `num_ctx`, temperature 0 and seed 42:
   ```powershell
   $env:OLLAMA_HOST = "127.0.0.1:11435"
   foreach ($a in "qwen3-8b-8k","qwen3-8b-max","llama3.1-8b-8k","llama3.1-8b-max") { ollama create $a -f "bench/models/$a.Modelfile" }
   ```

### Context sizes

- `-8k` aliases use 8,192, the default TinyRouter's budget assumes.
- `-max` aliases use the largest context where the whole model stays on the GPU. That means `size_vram == size` in `/api/ps`, measured with a prompt filling about 90% of the context. About 6.8 GiB of the 8 GiB was free, since the Windows desktop uses the rest.

| Model | 16,384 | 20,480 | 22,528 | 24,576 | Chosen max |
|---|---|---|---|---|---|
| Llama 3.1 8B | 100% GPU | 100% GPU | spills to CPU | spills to CPU | **20,480** |

| Model | 12,288 | 14,336 | 16,384 | Chosen max |
|---|---|---|---|---|
| Qwen3 8B | 100% GPU | 100% GPU | spills to CPU | **14,336** |

The max aliases leave only about 0.6 GiB of headroom. Close other GPU apps before a run, and check `ollama ps` shows `100% GPU`.

### Thinking

Qwen3 thinks by default. The harness sends `reasoning_effort: "none"` to every model and strategy, which switches thinking off through Ollama's `/v1` API (Llama ignores it). Each run header records the setting.

## Data

- `data/servers/<server>.json` holds each server's real tool list, with its source, license, version and how it was taken (`tools_list` = the running server's answer, `source` = copied from its repo). See `data/SOURCES.md`.
  - `python -m bench.collect_tools [server ...]` refreshes them by starting each pinned server over stdio.
  - Servers get dummy credentials only, and your own environment variables are not passed on.
- `python -m bench.build_catalogs` writes `data/catalog_1000.json` and `data/catalog_100.json` (a subset). Running it twice gives byte-identical files.
- `data/prompts.json` holds the prompts. `expected` lists every tool that counts as correct. A prompt runs on a catalog when at least one of its expected tools is in it.

## Running

```
uv run python -m bench.run --model-alias qwen3-8b-8k --catalog 1000 --strategy two_step
```

- `--base-url` defaults to the benchmark server, `http://127.0.0.1:11435`.
- Strategies:
  - `all_tools`: every tool, no routing
  - `flat_bm25`: TinyRouter with BM25 over all tools
  - `two_step`: TinyRouter's default, category first
- Results are appended to `results/<date>_<alias>.jsonl`: a header row (versions, data hashes, settings), then one row per prompt.
- **Resume:** run the same command again and it skips prompts that already finished without an error.
- `--smoke` writes to `results/smoke/`, which isn't committed. `--limit N` runs only the first N prompts.
- Backup search is answered by the harness, as the proxy will: at most 2 rounds, and the found tools are added to the request.
- **Scoring:**
  - Correct: the first tool call that isn't `search_tools` names an expected tool.
  - `invalid_name`: any call names a tool that wasn't offered in that round.
  - `truncated`: the request didn't fit the context, so Ollama cut it. It is still scored.
    - Ollama doesn't report the cut: with too much input it can keep only about half the context. For example, the 100-tool catalog (about 30k tokens) at `num_ctx` 8,192 came back as 4,098 prompt tokens.
    - So a row counts as truncated when `prompt_tokens` is near `num_ctx`, **or** when TinyRouter's own estimate (`estimated_tokens`) is over it.
- **Tool order:** each prompt gets its own fixed random order of the catalog (seed `42:<prompt id>`), the same for every strategy. When tools overflow the context, which ones Ollama keeps depends on their position, so a fixed A–Z order would favour servers late in the alphabet.
- **`routing_ms`** is measured with a warm index cache, as in a running proxy that sees the same tool list again. The first, untimed call builds the index.

Real tool definitions are large: about 440 tokens per tool on average, 30k tokens for `catalog_100` and 460k for `catalog_1000`. So `all_tools` never fits the contexts an 8 GB GPU can run.
