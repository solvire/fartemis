"""Command-line interface for the Tavily wrapper.

Usage:
    python -m tools.tavily search "postgres 18 release notes" --max-results 5
    python -m tools.tavily extract https://example.com --depth basic
    python -m tools.tavily check
Add ``--json`` to any subcommand for the raw API payload.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Sequence

if __package__ in (None, ""):  # run as a plain script: put the repo root on sys.path
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.env import load_env
from tools.tavily.client import (
    EXTRACT_DEPTHS,
    SEARCH_DEPTHS,
    TOPICS,
    TavilyClient,
    TavilyError,
)

_DEFAULT_SNIPPET_CHARS = 400
_DEFAULT_CONTENT_CHARS = 2000


def _truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + " ..."


def _print_search(payload: dict[str, Any], snippet_chars: int) -> None:
    results = payload.get("results") or []
    print(f"Query: {payload.get('query', '')}  ({len(results)} results)")
    answer = payload.get("answer")
    if answer:
        print(f"Answer: {answer}\n")
    if not results:
        print("No results.")
        return
    for index, item in enumerate(results, 1):
        title = item.get("title") or "(untitled)"
        print(f"{index}. {title}")
        print(f"   {item.get('url', '')}")
        content = _truncate(item.get("content") or "", snippet_chars)
        if content:
            print(f"   {content}")
        extras = []
        if item.get("score") is not None:
            extras.append(f"score={item['score']:.3f}")
        if item.get("published_date"):
            extras.append(f"published={item['published_date']}")
        if extras:
            print(f"   [{'  '.join(extras)}]")
        print()


def _print_extract(payload: dict[str, Any], content_chars: int) -> None:
    results = payload.get("results") or []
    failed = payload.get("failed_results") or []
    print(f"Extracted {len(results)} URL(s); {len(failed)} failed.")
    for item in results:
        print(f"\n=== {item.get('url', '')} ===")
        print(_truncate(item.get("raw_content") or item.get("content") or "", content_chars))
    for item in failed:
        print(f"\n!! {item.get('url', '')}: {item.get('error', 'failed')}")


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, default=str))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.tavily",
        description="Tavily web search/extract without a headless browser.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    search = sub.add_parser("search", help="run a web search")
    search.add_argument("query", help="search query")
    search.add_argument("--max-results", type=int, default=5)
    search.add_argument("--depth", choices=SEARCH_DEPTHS, default="basic")
    search.add_argument("--topic", choices=TOPICS, default="general")
    search.add_argument("--answer", action="store_true", help="include a synthesized answer")
    search.add_argument("--raw-content", action="store_true", help="include full page text")
    search.add_argument("--include-domains", help="comma-separated domain allowlist")
    search.add_argument("--exclude-domains", help="comma-separated domain denylist")
    search.add_argument("--days", type=int, help="recency window in days (news topic)")
    search.add_argument("--time-range", help="e.g. d, w, m, y")
    search.add_argument("--snippet-chars", type=int, default=_DEFAULT_SNIPPET_CHARS)
    search.add_argument("--json", action="store_true", help="print raw API payload")

    extract = sub.add_parser("extract", help="extract readable text from URLs")
    extract.add_argument("urls", nargs="+", help="one or more URLs")
    extract.add_argument("--depth", choices=EXTRACT_DEPTHS, default="basic")
    extract.add_argument("--content-chars", type=int, default=_DEFAULT_CONTENT_CHARS)
    extract.add_argument("--json", action="store_true", help="print raw API payload")

    check = sub.add_parser("check", help="verify the API key works")
    check.add_argument("--json", action="store_true", help="print raw API payload")

    return parser


def _run_search(args: argparse.Namespace, client: TavilyClient) -> int:
    payload = client.search(
        args.query,
        max_results=args.max_results,
        search_depth=args.depth,
        topic=args.topic,
        include_answer=args.answer,
        include_raw_content=args.raw_content,
        include_domains=args.include_domains,
        exclude_domains=args.exclude_domains,
        days=args.days,
        time_range=args.time_range,
    )
    if args.json:
        _emit(payload, True)
    else:
        _print_search(payload, args.snippet_chars)
    return 0


def _run_extract(args: argparse.Namespace, client: TavilyClient) -> int:
    payload = client.extract(args.urls, extract_depth=args.depth)
    if args.json:
        _emit(payload, True)
    else:
        _print_extract(payload, args.content_chars)
    return 0


def _run_check(args: argparse.Namespace, client: TavilyClient) -> int:
    payload = client.search("tavily api", max_results=1)
    if args.json:
        _emit(payload, True)
    else:
        print("Tavily API key works; search returned "
              f"{len(payload.get('results') or [])} result(s).")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    load_env()
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        client = TavilyClient.from_env()
        if args.command == "search":
            return _run_search(args, client)
        if args.command == "extract":
            return _run_extract(args, client)
        return _run_check(args, client)
    except TavilyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
