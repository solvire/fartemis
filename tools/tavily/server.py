"""MCP stdio server exposing the Tavily wrapper as agent tools.

Registered in ``kilo.json`` so Kilo agents get ``tavily_search`` and
``tavily_extract`` natively (Model Context Protocol, JSON-RPC 2.0 over stdio),
with no headless browser in the loop.

Run directly:  python tools/tavily/server.py
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):  # run as a plain script: put the repo root on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.env import load_env

import mcp.types as types
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server

from tools.tavily.client import (
    EXTRACT_DEPTHS,
    SEARCH_DEPTHS,
    TOPICS,
    TavilyClient,
    TavilyError,
)

logger = logging.getLogger("tavily.mcp")

SERVER_NAME = "tavily"
SERVER_VERSION = "0.1.0"

_SEARCH_TOOL = types.Tool(
    name="search",
    description=(
        "Search the public web with the Tavily API and return ranked results "
        "(title, URL, snippet, score). Use this instead of a headless browser to "
        "find pages; then fetch the ones you trust with the extract tool. Do not "
        "send secrets, internal hostnames, or internal IPs in the query."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The search query."},
            "max_results": {
                "type": "integer",
                "description": "How many results (1-20). Default 5.",
                "minimum": 1,
                "maximum": 20,
            },
            "search_depth": {"type": "string", "enum": list(SEARCH_DEPTHS)},
            "topic": {"type": "string", "enum": list(TOPICS)},
            "include_answer": {
                "type": "boolean",
                "description": "Include a short synthesized answer. Default false.",
            },
            "include_raw_content": {
                "type": "boolean",
                "description": "Include full page text for each result. Default false.",
            },
            "include_domains": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Restrict results to these domains.",
            },
            "exclude_domains": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Drop results from these domains.",
            },
        },
        "required": ["query"],
    },
)

_EXTRACT_TOOL = types.Tool(
    name="extract",
    description=(
        "Extract readable text from one or more URLs with the Tavily API. Use it "
        "to read pages returned by search without a headless browser. Only pass "
        "URLs from a search or ones the operator handed over; do not construct "
        "URLs to hit a host."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "urls": {
                "type": "array",
                "items": {"type": "string"},
                "description": "One or more absolute URLs to read.",
            },
            "extract_depth": {"type": "string", "enum": list(EXTRACT_DEPTHS)},
        },
        "required": ["urls"],
    },
)

_TOOLS = [_SEARCH_TOOL, _EXTRACT_TOOL]

server = Server(SERVER_NAME)


@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return list(_TOOLS)


def _search(arguments: dict[str, Any]) -> dict[str, Any]:
    client = TavilyClient.from_env()
    return client.search(
        arguments.get("query", ""),
        max_results=int(arguments.get("max_results", 5)),
        search_depth=arguments.get("search_depth", "basic"),
        topic=arguments.get("topic", "general"),
        include_answer=arguments.get("include_answer", False),
        include_raw_content=arguments.get("include_raw_content", False),
        include_domains=arguments.get("include_domains"),
        exclude_domains=arguments.get("exclude_domains"),
    )


def _extract(arguments: dict[str, Any]) -> dict[str, Any]:
    client = TavilyClient.from_env()
    return client.extract(
        arguments.get("urls") or [],
        extract_depth=arguments.get("extract_depth", "basic"),
    )


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
    args = arguments or {}
    try:
        if name == "search":
            payload = _search(args)
        elif name == "extract":
            payload = _extract(args)
        else:
            raise TavilyError(f"unknown tool: {name!r}")
        text = json.dumps(payload, default=str)
    except TavilyError as exc:
        logger.warning("tool %s failed: %s", name, exc)
        text = json.dumps({"error": str(exc), "type": "TavilyError"})
    except Exception as exc:  # noqa: BLE001 - never kill the server on a bad call
        logger.exception("tool %s raised", name)
        text = json.dumps({"error": str(exc), "type": type(exc).__name__})
    return [types.TextContent(type="text", text=text)]


async def _main() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name=SERVER_NAME,
                server_version=SERVER_VERSION,
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


def main() -> None:
    load_env()
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    asyncio.run(_main())


if __name__ == "__main__":
    main()
