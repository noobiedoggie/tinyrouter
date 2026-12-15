import pytest

from tinyrouter.routing.budget import TokenCounter
from tinyrouter.routing.index import ToolIndexCache


@pytest.fixture(scope="session")
def counter() -> TokenCounter:
    # Loading the o200k_base encoding takes ~1-3 s (first run downloads it), so share one.
    return TokenCounter()


@pytest.fixture
def cache() -> ToolIndexCache:
    return ToolIndexCache()
