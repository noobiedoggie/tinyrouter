import os

from hypothesis import settings

# Property tests: 100 examples locally, 200 in CI (GitHub Actions sets CI=true).
settings.register_profile("default", max_examples=100, deadline=None)
settings.register_profile("ci", max_examples=200, deadline=None)
settings.load_profile("ci" if os.environ.get("CI") else "default")
