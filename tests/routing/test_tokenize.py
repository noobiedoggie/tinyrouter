"""Tokenizer used for BM25 over tool text and prompts. Supports R3.4."""

from tinyrouter.routing.tokenize import tokenize


def test_splits_snake_camel_and_server_prefix() -> None:
    assert tokenize("github__createIssue") == ["github", "create", "issue"]
    assert tokenize("read_file") == ["read", "file"]
    assert tokenize("HTTPRequest-send.v2/later") == ["http", "request", "send", "v2", "later"]


def test_lowercases_and_drops_stopwords() -> None:
    assert tokenize("Read THE file and send it to me") == ["read", "file", "send"]


def test_keeps_non_ascii_words_whole() -> None:
    assert tokenize("créer un fichier") == ["créer", "un", "fichier"]


def test_empty_and_symbol_only_text() -> None:
    assert tokenize("") == []
    assert tokenize("  --__..  ") == []


def test_acronym_plurals_stay_whole() -> None:
    assert tokenize("Fetch URLs and APIs over HTTPRequest") == [
        "fetch", "urls", "apis", "over", "http", "request",
    ]  # fmt: skip


def test_digit_then_capital_stays_whole() -> None:
    assert tokenize("make a 3D model, then v2Request") == [
        "make",
        "3d",
        "model",
        "v2",
        "request",
    ]
