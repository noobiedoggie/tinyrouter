"""RouterBench harness against a fake OpenAI-compatible backend (no Ollama needed).

Implements tests for R13.2, R13.3, R13.4 and CP8 at the harness level.
"""

import getpass
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from bench.run import MAX_SEARCH_ROUNDS, Runner, Settings, run_prompts
from tests.routing.catalog import catalog

Handler = Callable[[dict[str, Any]], httpx.Response]
TOOLS = catalog()
ISSUE_TOOL = "github__create_issue"


def _prompt(
    pid: str = "p1", text: str = "open a bug report on the repo", expected: str = ISSUE_TOOL
):
    return {
        "id": pid,
        "category": "git",
        "kind": "direct",
        "messages": [{"role": "user", "content": text}],
        "expected": [expected],
    }


def _reply(*names: str, args: str = "{}", prompt_tokens: int = 500) -> httpx.Response:
    calls = [
        {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": args}}
        for i, n in enumerate(names)
    ]
    message: dict[str, Any] = {"role": "assistant", "content": "" if calls else "Sure."}
    if calls:
        message["tool_calls"] = calls
    return httpx.Response(
        200,
        json={
            "choices": [{"index": 0, "message": message}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 9},
        },
    )


class FakeBackend:
    """Records each request body and answers from a script of handlers."""

    def __init__(self, *script: Handler) -> None:
        self.script = list(script)
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        handler = self.script[min(len(self.requests), len(self.script)) - 1]
        return handler(body)

    def sent_names(self, n: int) -> list[str]:
        return [t["function"]["name"] for t in self.requests[n]["tools"]]


def _runner(backend: FakeBackend, strategy: str = "two_step", num_ctx: int = 8192) -> Runner:
    settings = Settings(alias="fake-8k", num_ctx=num_ctx, catalog="100", strategy=strategy)
    client = httpx.Client(transport=httpx.MockTransport(backend), base_url="http://fake")
    return Runner(settings, TOOLS, client)


def test_score_correct_invalid_no_call() -> None:
    ok = _runner(FakeBackend(lambda _: _reply(ISSUE_TOOL))).run_prompt(_prompt())
    assert ok["correct"] is True
    assert ok["first_call"] == ISSUE_TOOL
    assert not ok["invalid_name"] and not ok["no_call"]

    made_up = _runner(FakeBackend(lambda _: _reply("github__open_bug"))).run_prompt(_prompt())
    assert made_up["correct"] is False
    assert made_up["invalid_name"] is True

    text = _runner(FakeBackend(lambda _: _reply())).run_prompt(_prompt())
    assert text["no_call"] is True
    assert text["correct"] is False


def test_all_tools_sends_full_catalog() -> None:
    backend = FakeBackend(lambda _: _reply(ISSUE_TOOL))
    row = _runner(backend, strategy="all_tools").run_prompt(_prompt())
    assert sorted(backend.sent_names(0)) == sorted(t["function"]["name"] for t in TOOLS)
    assert row["tools_sent"] == len(TOOLS)
    assert row["routing_ms"] == 0.0
    body = backend.requests[0]
    assert body["temperature"] == 0
    assert body["seed"] == 42
    assert body["model"] == "fake-8k"


def test_routed_strategy_sends_selection_and_search_tool() -> None:
    backend = FakeBackend(lambda _: _reply(ISSUE_TOOL))
    row = _runner(backend).run_prompt(_prompt())
    names = backend.sent_names(0)
    assert "search_tools" in names
    assert ISSUE_TOOL in names
    assert len(names) < len(TOOLS)
    assert row["tools_sent"] == len(names)
    assert row["categories"]


def test_routed_strategy_is_deterministic() -> None:
    sent: list[list[str]] = []
    for _ in range(2):
        for strategy in ("two_step", "flat_bm25"):
            backend = FakeBackend(lambda _: _reply(ISSUE_TOOL))
            _runner(backend, strategy=strategy).run_prompt(_prompt())
            sent.append(backend.sent_names(0))
    assert sent[0] == sent[2]
    assert sent[1] == sent[3]


def test_backup_search_answers_and_caps_rounds() -> None:
    # The router hides the Slack tool for a git prompt; the model searches, then calls it.
    prompt = _prompt(text="open a bug report on the repo", expected="slack__post_message")
    search = json.dumps({"query": "post a message to a slack channel"})
    backend = FakeBackend(
        lambda _: _reply("search_tools", args=search),
        lambda _: _reply("slack__post_message"),
    )
    row = _runner(backend).run_prompt(prompt)
    assert "slack__post_message" not in backend.sent_names(0)
    assert "slack__post_message" in backend.sent_names(1)
    assert [m["role"] for m in backend.requests[1]["messages"]][-2:] == ["assistant", "tool"]
    assert row["backup_rounds"] == 1
    assert row["correct"] is True
    assert row["prompt_tokens_total"] == 1000

    # A model that only ever searches: capped, and the last round offers no search tool.
    stuck = FakeBackend(lambda _: _reply("search_tools", args=search))
    row = _runner(stuck).run_prompt(prompt)
    assert len(stuck.requests) == MAX_SEARCH_ROUNDS + 1
    assert "search_tools" not in stuck.sent_names(MAX_SEARCH_ROUNDS)
    assert row["backup_rounds"] == MAX_SEARCH_ROUNDS
    assert row["no_call"] is True
    assert row["invalid_name"] is True  # it called a tool it was no longer offered


def test_bad_search_arguments_end_the_search() -> None:
    backend = FakeBackend(lambda _: _reply("search_tools", args="not json"))
    row = _runner(backend).run_prompt(_prompt())
    assert len(backend.requests) == 1
    assert row["no_call"] is True
    assert row["error"] is None


def test_http_error_becomes_error_row() -> None:
    row = _runner(FakeBackend(lambda _: httpx.Response(500, text="boom"))).run_prompt(_prompt())
    assert row["error"] and "500" in row["error"]
    assert row["correct"] is False

    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    settings = Settings(alias="fake-8k", num_ctx=8192, catalog="100", strategy="two_step")
    client = httpx.Client(transport=httpx.MockTransport(refuse), base_url="http://fake")
    row = Runner(settings, TOOLS, client).run_prompt(_prompt())
    assert row["error"] and "ConnectError" in row["error"]

    malformed = FakeBackend(lambda _: httpx.Response(200, json={"choices": []}))
    assert _runner(malformed).run_prompt(_prompt())["error"]


def test_truncation_flag() -> None:
    full = _runner(FakeBackend(lambda _: _reply(ISSUE_TOOL, prompt_tokens=8190)))
    assert full.run_prompt(_prompt())["truncated"] is True
    roomy = _runner(FakeBackend(lambda _: _reply(ISSUE_TOOL, prompt_tokens=3000)))
    row = roomy.run_prompt(_prompt())
    assert row["truncated"] is False
    assert row["prompt_tokens"] == 3000
    assert row["estimated_tokens"] > 0


def _header() -> dict[str, Any]:
    return {"type": "header", "data_sha256": {"catalog_100.json": "abc"}}


def test_resume_skips_done_prompts(tmp_path: Path) -> None:
    out = tmp_path / "run.jsonl"
    prompts = [_prompt("p1"), _prompt("p2"), _prompt("p3")]
    backend = FakeBackend(lambda _: _reply(ISSUE_TOOL))
    summary = run_prompts(_runner(backend), prompts, out, _header())
    assert summary["done"] == 3
    assert len(backend.requests) == 3

    again = FakeBackend(lambda _: _reply(ISSUE_TOOL))
    summary = run_prompts(_runner(again), prompts, out, _header())
    assert again.requests == []
    assert summary["skipped"] == 3

    # Error rows are retried on resume.
    out2 = tmp_path / "errors.jsonl"
    run_prompts(_runner(FakeBackend(lambda _: httpx.Response(503))), prompts[:1], out2, _header())
    retry = FakeBackend(lambda _: _reply(ISSUE_TOOL))
    summary = run_prompts(_runner(retry), prompts[:1], out2, _header())
    assert len(retry.requests) == 1
    assert summary["errors"] == 0

    # Resuming with different data is refused.
    other = {"type": "header", "data_sha256": {"catalog_100.json": "changed"}}
    with pytest.raises(ValueError, match="different"):
        run_prompts(_runner(FakeBackend(lambda _: _reply())), prompts, out, other)


def test_header_has_versions_and_no_personal_data(tmp_path: Path) -> None:
    from bench.run import build_header

    data = tmp_path / "catalog_100.json"
    data.write_text("{}", encoding="utf-8")
    settings = Settings(alias="fake-8k", num_ctx=8192, catalog="100", strategy="two_step")
    header = build_header(settings, [data], model_digest="sha256:123")
    for key in (
        "tinyrouter_version",
        "git_sha",
        "model_digest",
        "data_sha256",
        "seed",
        "temperature",
        "reasoning_effort",
        "num_ctx",
        "strategy",
        "started_at",
    ):
        assert key in header
    out = tmp_path / "run.jsonl"
    run_prompts(_runner(FakeBackend(lambda _: _reply(ISSUE_TOOL))), [_prompt()], out, header)
    text = out.read_text(encoding="utf-8")
    assert "open a bug report" not in text  # no message text in results
    assert str(tmp_path) not in text and "C:\\\\Users" not in text
    assert getpass.getuser() not in text


def test_prompts_for_keeps_prompts_with_any_expected_tool() -> None:
    from bench.run import prompts_for

    both = {**_prompt("a"), "expected": [ISSUE_TOOL, "gitlab__create_issue"]}
    absent = {**_prompt("b"), "expected": ["gitlab__create_issue"]}
    assert [p["id"] for p in prompts_for(TOOLS, [both, absent])] == ["a"]


def test_truncation_flag_when_ollama_halves_an_overflowing_prompt() -> None:
    # Seen live: 30k tokens of tools at num_ctx 8192 came back as prompt_tokens 4098.
    backend = FakeBackend(lambda _: _reply(ISSUE_TOOL, prompt_tokens=514))  # about half of 1024
    row = _runner(backend, strategy="all_tools", num_ctx=1024).run_prompt(_prompt())
    assert row["estimated_tokens"] > 1024
    assert row["truncated"] is True


def test_one_results_file_holds_both_catalogs(tmp_path: Path) -> None:
    out = tmp_path / "run.jsonl"
    small = {"type": "header", "data_sha256": {"catalog_100.json": "a", "prompts.json": "p"}}
    big = {"type": "header", "data_sha256": {"catalog_1000.json": "b", "prompts.json": "p"}}
    run_prompts(_runner(FakeBackend(lambda _: _reply(ISSUE_TOOL))), [_prompt()], out, small)
    summary = run_prompts(_runner(FakeBackend(lambda _: _reply(ISSUE_TOOL))), [], out, big)
    assert summary["done"] == 0
    changed = {"type": "header", "data_sha256": {"catalog_1000.json": "b", "prompts.json": "q"}}
    with pytest.raises(ValueError, match="different"):
        run_prompts(_runner(FakeBackend(lambda _: _reply())), [], out, changed)


def test_tool_order_is_shuffled_per_prompt_and_reproducible() -> None:
    def sent(strategy: str, prompt: dict[str, Any]) -> list[str]:
        backend = FakeBackend(lambda _: _reply(ISSUE_TOOL))
        _runner(backend, strategy=strategy).run_prompt(prompt)
        return backend.sent_names(0)

    catalog_order = [t["function"]["name"] for t in TOOLS]
    first = sent("all_tools", _prompt("p1"))
    assert first != catalog_order  # no alphabet (or catalog) order bias
    assert first == sent("all_tools", _prompt("p1"))  # same prompt, same order
    assert first != sent("all_tools", _prompt("p2"))  # each prompt its own order


def test_malformed_model_output_is_scored_not_an_error() -> None:
    def no_function(_: dict[str, Any]) -> httpx.Response:
        message = {"role": "assistant", "content": None, "tool_calls": [{"id": "x"}]}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": {}})

    row = _runner(FakeBackend(no_function)).run_prompt(_prompt())
    assert row["error"] is None
    assert row["invalid_name"] is True and row["no_call"] is True

    def no_usage(_: dict[str, Any]) -> httpx.Response:
        calls = [{"id": "c", "function": {"name": ISSUE_TOOL, "arguments": "{}"}}]
        message = {"role": "assistant", "content": None, "tool_calls": calls}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    row = _runner(FakeBackend(no_usage)).run_prompt(_prompt())
    assert row["error"] is None
    assert row["correct"] is True
    assert row["prompt_tokens"] is None


def test_an_expected_tool_that_was_not_offered_is_not_correct() -> None:
    backend = FakeBackend(lambda _: _reply("slack__post_message"))
    row = _runner(backend).run_prompt(_prompt(expected="slack__post_message"))
    assert "slack__post_message" not in backend.sent_names(0)
    assert row["invalid_name"] is True
    assert row["correct"] is False


def test_backup_search_adds_only_new_tools_and_echoes_string_arguments() -> None:
    query = {"query": "open a bug report on the repo"}  # matches tools already offered
    backend = FakeBackend(
        lambda _: _reply("search_tools", args=json.dumps(query)),
        lambda _: _reply(ISSUE_TOOL),
    )
    _runner(backend).run_prompt(_prompt())
    first, second = backend.sent_names(0), backend.sent_names(1)
    assert len(second) == len(set(second))
    found = backend.requests[1]["messages"][-1]["content"]
    assert not any(name in found for name in first if name != "search_tools")

    def dict_args(_: dict[str, Any]) -> httpx.Response:
        call = {"id": "c", "function": {"name": "search_tools", "arguments": query}}
        message = {"role": "assistant", "content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": {}})

    echo = FakeBackend(dict_args, lambda _: _reply(ISSUE_TOOL))
    _runner(echo).run_prompt(_prompt())
    sent_call = echo.requests[1]["messages"][-2]["tool_calls"][0]
    assert isinstance(sent_call["function"]["arguments"], str)


def test_resume_refuses_changed_run_settings(tmp_path: Path) -> None:
    out = tmp_path / "run.jsonl"
    base = {
        "type": "header",
        "model_alias": "fake-8k",
        "catalog": "100",
        "strategy": "two_step",
        "num_ctx": 8192,
        "model_digest": "d1",
        "reasoning_effort": "none",
        "tinyrouter_version": "1",
        "data_sha256": {},
    }
    run_prompts(_runner(FakeBackend(lambda _: _reply(ISSUE_TOOL))), [_prompt()], out, base)
    for key, value in (("num_ctx", 4096), ("model_digest", "d2")):
        with pytest.raises(ValueError, match="settings"):
            run_prompts(_runner(FakeBackend(lambda _: _reply())), [], out, {**base, key: value})
    other_strategy = {**base, "strategy": "flat_bm25", "num_ctx": 4096}
    run_prompts(_runner(FakeBackend(lambda _: _reply())), [], out, other_strategy)


def test_header_records_server_settings_and_dirty_tree(tmp_path: Path) -> None:
    from bench.run import build_header

    settings = Settings(alias="fake-8k", num_ctx=8192, catalog="100", strategy="two_step")
    header = build_header(settings, [], model_digest="sha256:1")
    assert header["server_settings"]["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert "git_dirty" in header


def test_search_that_finds_nothing_says_so_and_missing_usage_is_not_zero() -> None:
    search = json.dumps({"query": "anything"})

    def no_usage(_: dict[str, Any]) -> httpx.Response:
        call = {"id": "c", "function": {"name": "search_tools", "arguments": search}}
        message = {"role": "assistant", "content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    backend = FakeBackend(no_usage, lambda _: _reply(ISSUE_TOOL))
    runner = _runner(backend)
    runner._search = lambda query, offered: []  # type: ignore[method-assign]
    row = runner.run_prompt(_prompt())
    assert backend.requests[1]["messages"][-1]["content"] == "No new tools found."
    assert row["prompt_tokens_total"] is None
