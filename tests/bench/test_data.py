"""RouterBench datasets: catalogs from real servers and the prompt set (R13.1, R13.4)."""

import getpass
import json
import os
import re
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

from bench import build_catalogs
from tinyrouter.routing import TokenCounter, ToolIndex, parse_tools
from tinyrouter.routing.categories import CATEGORY_IDS

DATA = Path(__file__).parents[2] / "bench" / "data"
ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}


@cache
def _load(name: str) -> dict[str, Any]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _names(catalog: str) -> list[str]:
    return [t["function"]["name"] for t in _load(catalog)["tools"]]


def test_catalogs_are_valid_openai_tools() -> None:
    for catalog, low, high in (("catalog_100.json", 90, 110), ("catalog_1000.json", 950, 1050)):
        data = _load(catalog)
        assert isinstance(data["version"], int)
        names = _names(catalog)
        assert low <= len(names) <= high, (catalog, len(names))
        assert len(set(names)) == len(names), "tool names must be unique"
        for raw, tool in zip(data["tools"], parse_tools(data["tools"]), strict=True):
            assert tool.name and "__" in tool.name
            # Kept as published, even when a server's schema is incomplete (no "type").
            assert isinstance(raw["function"]["parameters"], dict), tool.name


def test_catalog_100_is_subset_of_1000() -> None:
    big = {t["function"]["name"]: t for t in _load("catalog_1000.json")["tools"]}
    for tool in _load("catalog_100.json")["tools"]:
        assert big[tool["function"]["name"]] == tool


def test_catalogs_cover_every_category() -> None:
    for catalog, minimum in (("catalog_1000.json", len(CATEGORY_IDS)), ("catalog_100.json", 8)):
        index = ToolIndex(parse_tools(_load(catalog)["tools"]), TokenCounter())
        covered = {c for cats in index.categories for c in cats}
        assert len(covered) >= minimum, (catalog, sorted(set(CATEGORY_IDS) - covered))


def test_every_server_has_permissive_license_and_source() -> None:
    sources = (DATA / "SOURCES.md").read_text(encoding="utf-8")
    for entry in _load("catalog_1000.json")["built_from"]:
        server = _load(f"servers/{entry['server']}.json")
        assert server["license"] in ALLOWED_LICENSES, server["server"]
        assert server["source_url"].startswith("https://github.com/")
        assert server["method"] in {"tools_list", "source"}
        assert server["version"]
        assert f"| {server['server']} |" in sources, f"{server['server']} missing in SOURCES.md"


def test_build_catalogs_is_deterministic() -> None:
    first = build_catalogs.build()
    assert first == build_catalogs.build()
    for name, content in first.items():
        assert (DATA / name).read_bytes() == content, f"{name} is stale: run bench.build_catalogs"


def _prompts() -> list[dict[str, Any]]:
    return _load("prompts.json")["prompts"]


def test_prompt_set_coverage() -> None:
    prompts = _prompts()
    assert len(prompts) >= 150
    ids = [p["id"] for p in prompts]
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids)
    per_category = Counter(p["category"] for p in prompts)
    for category in CATEGORY_IDS:
        if category != "other":
            assert per_category[category] >= 8, (category, per_category[category])
    kinds = Counter(p["kind"] for p in prompts)
    assert set(kinds) <= {"direct", "vague", "multi_turn"}
    assert kinds["vague"] >= 25 and kinds["multi_turn"] >= 25, kinds
    small = set(_names("catalog_100.json"))
    assert sum(any(e in small for e in p["expected"]) for p in prompts) >= 100


def test_expected_tools_exist_and_messages_are_valid() -> None:
    names = set(_names("catalog_1000.json"))
    for p in _prompts():
        assert p["expected"] and all(e in names for e in p["expected"]), p["id"]
        roles = [m["role"] for m in p["messages"]]
        assert roles[-1] == "user" and set(roles) <= {"system", "user", "assistant"}, p["id"]
        assert all(isinstance(m["content"], str) and m["content"].strip() for m in p["messages"])
        assert (len(roles) > 1) == (p["kind"] == "multi_turn"), p["id"]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def test_prompts_do_not_copy_descriptions() -> None:
    descriptions = {
        t["function"]["name"]: t["function"].get("description", "")
        for t in _load("catalog_1000.json")["tools"]
    }
    for p in _prompts():
        prompt = _words(" ".join(m["content"] for m in p["messages"]))
        grams = {tuple(prompt[i : i + 6]) for i in range(len(prompt) - 5)}
        for expected in p["expected"]:
            desc = _words(descriptions[expected])
            copied = grams & {tuple(desc[i : i + 6]) for i in range(len(desc) - 5)}
            assert not copied, (p["id"], expected, copied)


def test_no_personal_data_in_bench_data() -> None:
    # This machine's home folder and username; public example paths like /home/user are fine.
    home = str(Path.home())
    checks = [
        re.escape(home),
        re.escape(home.replace("\\", "\\\\")),
        re.escape(home.replace("\\", "/")),
    ]
    if not os.environ.get("CI"):  # CI's user is "runner", a real word in tool descriptions
        checks.append(rf"(?<![A-Za-z]){re.escape(getpass.getuser())}(?![A-Za-z])")
    pattern = re.compile("|".join(checks), re.I)
    for path in sorted(DATA.rglob("*")):
        if path.is_file():
            found = pattern.search(path.read_text(encoding="utf-8"))
            assert not found, f"{path.name}: {found.group(0) if found else ''}"
