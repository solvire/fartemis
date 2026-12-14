"""Tavily wrapper: search and extract without a headless browser.

Entry points:
    * Library: ``from tools.tavily import TavilyClient``
    * CLI:     ``python -m tools.tavily search "query"``
    * MCP:     ``tools/tavily/server.py`` (stdio), registered in ``kilo.json``
"""
from tools.tavily.client import (
    DEFAULT_BASE_URL,
    TavilyClient,
    TavilyError,
    api_key,
)

__all__ = ["TavilyClient", "TavilyError", "api_key", "DEFAULT_BASE_URL"]
