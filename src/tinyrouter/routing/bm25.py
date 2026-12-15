"""A small BM25 wrapper over bm25s that never raises on empty input. Supports R3.4."""

import warnings
from collections.abc import Sequence
from typing import Any

import bm25s  # pyright: ignore[reportMissingTypeStubs]
import numpy as np


class Bm25:
    """BM25 over a fixed list of token lists. Scores line up with the documents' order."""

    def __init__(self, corpus: Sequence[Sequence[str]]) -> None:
        self.size = len(corpus)
        self._bm25: bm25s.BM25 | None = None
        if any(corpus):  # bm25s fails on an empty corpus or one with no tokens at all
            self._bm25 = bm25s.BM25()
            with warnings.catch_warnings(), np.errstate(divide="ignore", invalid="ignore"):
                warnings.simplefilter("ignore", RuntimeWarning)
                self._bm25.index([list(doc) for doc in corpus], show_progress=False)  # pyright: ignore[reportUnknownMemberType]

    def scores(self, query_tokens: Sequence[str]) -> list[float]:
        if self._bm25 is None or not query_tokens:
            return [0.0] * self.size
        raw_scores: Any = self._bm25.get_scores(list(query_tokens))  # pyright: ignore[reportUnknownMemberType]
        return [float(score) for score in raw_scores]
