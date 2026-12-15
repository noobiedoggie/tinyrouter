"""Live RouterBench smoke test against a local Ollama (marker `bench`, never in CI)."""

import json
import os
from pathlib import Path

import httpx
import pytest

from bench.run import main

BASE_URL = os.environ.get("TINYROUTER_BENCH_URL", "http://127.0.0.1:11435")


@pytest.mark.bench
def test_bench_two_step_vs_all_tools(tmp_path: Path) -> None:
    try:
        httpx.get(f"{BASE_URL}/api/version", timeout=3).raise_for_status()
    except httpx.HTTPError:
        pytest.skip(f"no Ollama at {BASE_URL}")
    out = tmp_path / "smoke.jsonl"
    for strategy in ("all_tools", "two_step"):
        args = [
            "--base-url",
            BASE_URL,
            "--model-alias",
            "qwen3-8b-8k",
            "--catalog",
            "100",
            "--strategy",
            strategy,
            "--limit",
            "3",
            "--out",
            str(out),
        ]
        assert main(args) == 0
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    results = [r for r in rows if r["type"] == "row"]
    assert len(results) == 6
    assert all(r["error"] is None and r["prompt_tokens"] for r in results)
