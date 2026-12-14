"""Command-line interface for the Arctic Shift (historical Reddit) wrapper.

Usage:
    python -m tools.reddit posts --subreddit Supplements --limit 10
    python -m tools.reddit posts --subreddit Supplements --query parasite
    python -m tools.reddit comments --subreddit Supplements --body bloating
    python -m tools.reddit post 1ukd3wt
    python -m tools.reddit thread 1ukd3wt --max-comments 50
    python -m tools.reddit subreddits --subreddit Supplements
    python -m tools.reddit check
Add ``--json`` to any subcommand for the raw API payload.

No API key is needed. Keyword search (--query/--title/--body) requires a
--subreddit or --author scope.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from typing import Any, Sequence

if __package__ in (None, ""):  # run as a plain script: put the repo root on sys.path
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.reddit.client import SORTS, ArcticShiftClient, RedditError

_DEFAULT_SNIPPET_CHARS = 300
_DEFAULT_MAX_COMMENTS = 100


def _truncate(text: str, limit: int) -> str:
    text = (text or "").strip().replace("\n", " ")
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit].rstrip() + " ..."


def _when(ts: Any) -> str:
    try:
        return _dt.datetime.fromtimestamp(int(ts), _dt.UTC).isoformat()
    except (TypeError, ValueError, OSError):
        return "?"


def _permalink(item: dict[str, Any]) -> str:
    link = item.get("permalink")
    if link:
        return f"https://www.reddit.com{link}"
    return f"https://www.reddit.com/comments/{item.get('link_id', '').split('_')[-1]}/"


def _print_posts(payload: dict[str, Any], snippet_chars: int) -> None:
    rows = payload.get("data") or []
    print(f"{len(rows)} post(s)")
    for item in rows:
        print(f"\n- r/{item.get('subreddit')}  u/{item.get('author')}  "
              f"score={item.get('score')}  {_when(item.get('created_utc'))}")
        print(f"  id={item.get('id')}  {_permalink(item)}")
        print(f"  {item.get('title') or '(no title)'}")
        preview = _truncate(item.get("selftext") or "", snippet_chars)
        if preview:
            print(f"  {preview}")


def _print_comments(payload: dict[str, Any], snippet_chars: int) -> None:
    rows = payload.get("data") or []
    print(f"{len(rows)} comment(s)")
    for item in rows:
        print(f"\n- u/{item.get('author')}  r/{item.get('subreddit')}  "
              f"score={item.get('score')}  {_when(item.get('created_utc'))}")
        print(f"  id={item.get('id')}  {_permalink(item)}")
        print(f"  {_truncate(item.get('body') or '', snippet_chars)}")


def _walk_tree(nodes: Sequence[dict[str, Any]], out: list[dict[str, Any]],
               depth: int = 0) -> None:
    for node in nodes:
        if node.get("kind") != "t1":
            continue
        data = node.get("data") or {}
        data["_depth"] = depth
        out.append(data)
        replies = data.get("replies")
        if isinstance(replies, dict):
            _walk_tree(replies.get("data", {}).get("children", []), out, depth + 1)


def _print_thread(payload: dict[str, Any], snippet_chars: int, max_comments: int) -> None:
    flat: list[dict[str, Any]] = []
    _walk_tree(payload.get("data") or [], flat)
    shown = flat if max_comments <= 0 else flat[:max_comments]
    print(f"{len(flat)} comment(s) in tree; showing {len(shown)}")
    for item in shown:
        indent = "  " * int(item.get("_depth", 0))
        print(f"\n{indent}- u/{item.get('author')}  score={item.get('score')}  "
              f"{_when(item.get('created_utc'))}")
        print(f"{indent}  {_truncate(item.get('body') or '', snippet_chars)}")


def _print_subreddits(payload: dict[str, Any]) -> None:
    rows = payload.get("data") or []
    print(f"{len(rows)} subreddit(s)")
    for item in rows:
        meta = item.get("_meta") or {}
        print(f"\n- r/{item.get('display_name') or item.get('display_name_prefixed')}")
        print(f"  subscribers={item.get('subscribers')}  "
              f"posts={meta.get('num_posts')}  comments={meta.get('num_comments')}")
        desc = _truncate(item.get("public_description") or item.get("title") or "", 200)
        if desc:
            print(f"  {desc}")


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, default=str))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.reddit",
        description="Query the Arctic Shift historical Reddit archive (no key).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    posts = sub.add_parser("posts", help="search posts")
    posts.add_argument("--subreddit")
    posts.add_argument("--author")
    posts.add_argument("--query", help="keyword over title+selftext (needs scope)")
    posts.add_argument("--title")
    posts.add_argument("--selftext")
    posts.add_argument("--url")
    posts.add_argument("--after", help="unix seconds or date")
    posts.add_argument("--before", help="unix seconds or date")
    posts.add_argument("--sort", choices=SORTS)
    posts.add_argument("--limit", default=25)
    posts.add_argument("--fields", help="comma-separated fields to return")
    posts.add_argument("--snippet-chars", type=int, default=_DEFAULT_SNIPPET_CHARS)
    posts.add_argument("--json", action="store_true")

    comments = sub.add_parser("comments", help="search comments")
    comments.add_argument("--subreddit")
    comments.add_argument("--author")
    comments.add_argument("--body", help="keyword over comment body (needs scope)")
    comments.add_argument("--link-id", help="restrict to one post id")
    comments.add_argument("--parent-id")
    comments.add_argument("--after", help="unix seconds or date")
    comments.add_argument("--before", help="unix seconds or date")
    comments.add_argument("--sort", choices=SORTS)
    comments.add_argument("--limit", default=25)
    comments.add_argument("--fields", help="comma-separated fields to return")
    comments.add_argument("--snippet-chars", type=int, default=_DEFAULT_SNIPPET_CHARS)
    comments.add_argument("--json", action="store_true")

    post = sub.add_parser("post", help="fetch one post by id")
    post.add_argument("id", help="reddit post id, e.g. 1ukd3wt")
    post.add_argument("--fields")
    post.add_argument("--json", action="store_true")

    thread = sub.add_parser("thread", help="fetch a post's full comment tree")
    thread.add_argument("link_id", help="the post id, e.g. 1ukd3wt")
    thread.add_argument("--limit", default=100)
    thread.add_argument("--max-comments", type=int, default=_DEFAULT_MAX_COMMENTS)
    thread.add_argument("--fields")
    thread.add_argument("--snippet-chars", type=int, default=_DEFAULT_SNIPPET_CHARS)
    thread.add_argument("--json", action="store_true")

    subs = sub.add_parser("subreddits", help="subreddit metadata")
    subs.add_argument("--subreddit")
    subs.add_argument("--query")
    subs.add_argument("--limit", default=25)
    subs.add_argument("--fields")
    subs.add_argument("--json", action="store_true")

    check = sub.add_parser("check", help="verify the archive API is reachable")
    check.add_argument("--json", action="store_true")

    return parser


def _run(args: argparse.Namespace, client: ArcticShiftClient) -> int:
    if args.command == "posts":
        payload = client.search_posts(
            subreddit=args.subreddit, author=args.author, query=args.query,
            title=args.title, selftext=args.selftext, url=args.url,
            after=args.after, before=args.before, sort=args.sort,
            limit=args.limit, fields=args.fields,
        )
        _emit(payload, args.json)
        if not args.json:
            _print_posts(payload, args.snippet_chars)
    elif args.command == "comments":
        payload = client.search_comments(
            subreddit=args.subreddit, author=args.author, body=args.body,
            link_id=args.link_id, parent_id=args.parent_id,
            after=args.after, before=args.before, sort=args.sort,
            limit=args.limit, fields=args.fields,
        )
        _emit(payload, args.json)
        if not args.json:
            _print_comments(payload, args.snippet_chars)
    elif args.command == "post":
        payload = client.get_post(args.id, fields=args.fields)
        _emit(payload, args.json)
        if not args.json:
            _print_posts(payload, _DEFAULT_SNIPPET_CHARS)
    elif args.command == "thread":
        payload = client.get_thread(args.link_id, limit=args.limit, fields=args.fields)
        _emit(payload, args.json)
        if not args.json:
            _print_thread(payload, args.snippet_chars, args.max_comments)
    elif args.command == "subreddits":
        payload = client.search_subreddits(
            subreddit=args.subreddit, query=args.query,
            limit=args.limit, fields=args.fields,
        )
        _emit(payload, args.json)
        if not args.json:
            _print_subreddits(payload)
    else:  # check
        payload = client.search_subreddits(subreddit="reddit", limit=1)
        _emit(payload, args.json)
        if not args.json:
            found = payload.get("data") or []
            print(f"Arctic Shift reachable; lookup returned {len(found)} subreddit(s).")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return _run(args, ArcticShiftClient.from_env())
    except RedditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
