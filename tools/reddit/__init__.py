"""Arctic Shift wrapper: historical Reddit posts, comments and threads.

Entry points:
    * Library: ``from tools.reddit import ArcticShiftClient``
    * CLI:     ``python -m tools.reddit posts --subreddit Supplements``
    * MCP:     ``tools/reddit/server.py`` (stdio), registered in ``kilo.json``
"""
from tools.reddit.client import (
    DEFAULT_BASE_URL,
    ArcticShiftClient,
    RedditError,
)

__all__ = ["ArcticShiftClient", "RedditError", "DEFAULT_BASE_URL"]
