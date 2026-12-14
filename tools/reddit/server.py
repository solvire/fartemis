"""MCP stdio server exposing the Arctic Shift archive as agent tools.

Registered in ``kilo.json`` so Kilo agents get ``reddit_search_posts``,
``reddit_search_comments``, ``reddit_get_post`` and ``reddit_get_thread``
natively (Model Context Protocol, JSON-RPC 2.0 over stdio). Read-only, no key.

Run directly:  python tools/reddit/server.py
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

from tools.reddit.client import SORTS, ArcticShiftClient, RedditError

logger = logging.getLogger("reddit.mcp")

SERVER_NAME = "reddit"
SERVER_VERSION = "0.1.0"

_POSTS_TOOL = types.Tool(
    name="search_posts",
    description=(
        "Search historical Reddit posts via the Arctic Shift archive (read-only, "
        "no key). Keyword search (query/title/selftext) requires a subreddit or "
        "author scope. Use the returned id with get_thread to read the full "
        "discussion. Data is public Reddit content; do not republish wholesale."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "subreddit": {"type": "string", "description": "Subreddit name without r/."},
            "author": {"type": "string", "description": "Reddit username without u/."},
            "query": {"type": "string", "description": "Keyword over title+selftext (scoped)."},
            "title": {"type": "string", "description": "Keyword in title (scoped)."},
            "selftext": {"type": "string", "description": "Keyword in selftext (scoped)."},
            "url": {"type": "string", "description": "Match the post URL."},
            "after": {"type": "string", "description": "Unix seconds or date; lower bound."},
            "before": {"type": "string", "description": "Unix seconds or date; upper bound."},
            "sort": {"type": "string", "enum": list(SORTS)},
            "limit": {"type": "integer", "description": "1-100. Default 25."},
            "fields": {"type": "string", "description": "Comma-separated fields to return."},
        },
    },
)

_COMMENTS_TOOL = types.Tool(
    name="search_comments",
    description=(
        "Search historical Reddit comments via the Arctic Shift archive "
        "(read-only, no key). Keyword search (body) requires a subreddit or "
        "author scope. Useful for mining exact customer language from a topic."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "subreddit": {"type": "string", "description": "Subreddit name without r/."},
            "author": {"type": "string", "description": "Reddit username without u/."},
            "body": {"type": "string", "description": "Keyword over comment body (scoped)."},
            "link_id": {"type": "string", "description": "Restrict to one post id."},
            "parent_id": {"type": "string"},
            "after": {"type": "string", "description": "Unix seconds or date; lower bound."},
            "before": {"type": "string", "description": "Unix seconds or date; upper bound."},
            "sort": {"type": "string", "enum": list(SORTS)},
            "limit": {"type": "integer", "description": "1-100. Default 25."},
            "fields": {"type": "string", "description": "Comma-separated fields to return."},
        },
    },
)

_POST_TOOL = types.Tool(
    name="get_post",
    description=(
        "Fetch one historical Reddit post by its id (e.g. 1ukd3wt) from the "
        "Arctic Shift archive. Recovers posts that live reddit blocks or has "
        "removed."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "post_id": {"type": "string", "description": "Reddit post id."},
            "fields": {"type": "string"},
        },
        "required": ["post_id"],
    },
)

_THREAD_TOOL = types.Tool(
    name="get_thread",
    description=(
        "Fetch the full comment tree for a Reddit post by link_id (the post id) "
        "from the Arctic Shift archive. Use to read a whole discussion end to end."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "link_id": {"type": "string", "description": "The post id."},
            "limit": {"type": "integer", "description": "Max comments. Default 100."},
            "fields": {"type": "string"},
        },
        "required": ["link_id"],
    },
)

_TOOLS = [_POSTS_TOOL, _COMMENTS_TOOL, _POST_TOOL, _THREAD_TOOL]

server = Server(SERVER_NAME)


@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return list(_TOOLS)


def _dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    client = ArcticShiftClient.from_env()
    if name == "search_posts":
        return client.search_posts(
            subreddit=args.get("subreddit"), author=args.get("author"),
            query=args.get("query"), title=args.get("title"),
            selftext=args.get("selftext"), url=args.get("url"),
            after=args.get("after"), before=args.get("before"),
            sort=args.get("sort"), limit=args.get("limit"),
            fields=args.get("fields"),
        )
    if name == "search_comments":
        return client.search_comments(
            subreddit=args.get("subreddit"), author=args.get("author"),
            body=args.get("body"), link_id=args.get("link_id"),
            parent_id=args.get("parent_id"), after=args.get("after"),
            before=args.get("before"), sort=args.get("sort"),
            limit=args.get("limit"), fields=args.get("fields"),
        )
    if name == "get_post":
        return client.get_post(args.get("post_id", ""), fields=args.get("fields"))
    if name == "get_thread":
        return client.get_thread(
            args.get("link_id", ""), limit=args.get("limit"), fields=args.get("fields")
        )
    raise RedditError(f"unknown tool: {name!r}")


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
    args = arguments or {}
    try:
        payload = await asyncio.to_thread(_dispatch, name, args)
        text = json.dumps(payload, default=str)
    except RedditError as exc:
        logger.warning("tool %s failed: %s", name, exc)
        text = json.dumps({"error": str(exc), "type": "RedditError"})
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
