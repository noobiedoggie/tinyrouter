"""Tokenizer for BM25 over tool text and prompts. Supports R3.4."""

import re

# Split on anything that isn't a letter or digit (Unicode-aware), including "_".
_SEPARATORS = re.compile(r"[\W_]+")
# camelCase and acronym boundaries: "createIssue" -> create/Issue, "HTTPRequest" -> HTTP/Request.
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "do", "for", "from",
        "i", "in", "is", "it", "its", "me", "my", "of", "on", "or", "please", "so", "that",
        "the", "this", "to", "was", "we", "what", "with", "would", "you", "your",
    }
)  # fmt: skip


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for chunk in _SEPARATORS.split(text):
        for part in _CAMEL_BOUNDARY.split(chunk):
            word = part.lower()
            if word and word not in STOPWORDS:
                tokens.append(word)
    return tokens
