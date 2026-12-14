# Arctic Shift wrapper (historical Reddit)

Read-only access to historical Reddit posts, comments and threads through the
Arctic Shift archive API (ArthurHeitmann/arctic_shift, the Pushshift
successor). Three surfaces point at one client:

- **Library** (`client.py`): `from tools.reddit import ArcticShiftClient`.
- **CLI** (`python -m tools.reddit`): for shell use and debugging.
- **MCP server** (`server.py`): Kilo agents get `reddit_search_posts`,
  `reddit_search_comments`, `reddit_get_post`, `reddit_get_thread` natively.
  Registered in `kilo.json`.

Dependency-free HTTP (stdlib `urllib`). No API key, no OAuth, no `.env` read.

## Why this and not reddit.com

Reddit closed free programmatic access in late 2026: unauthenticated `.json`
returns 403 (deprecated 2026-05-28), new Data API apps stopped 2026-10-31, RSS
retired 2026-11-13. Arctic Shift mirrors Reddit's official API output into a
free, unauthenticated archive (near-live plus monthly bulk dumps). See
`docs/research/reddit-access.md` for the full write-up.

## Base URL and endpoints

Base: `https://arctic-shift.photon-reddit.com`

| Method (client) | Endpoint | Notes |
|---|---|---|
| `search_posts` | `/api/posts/search` | filters + scoped keyword search |
| `search_comments` | `/api/comments/search` | filters + scoped keyword search |
| `get_posts` / `get_post` | `/api/posts/ids` | exact lookups by id |
| `get_comments` | `/api/comments/ids` | exact lookups by id |
| `get_thread` | `/api/comments/tree` | full comment tree by `link_id` |
| `search_subreddits` | `/api/subreddits/search` | subreddit metadata |

Keyword filters (`query`/`title`/`selftext` for posts, `body` for comments)
**only work scoped to a subreddit or author**; the client raises early if you
forget the scope. `limit` is 1-100 (or `auto` for 100-1000) for the search
endpoints and `get_*` lookups cap at ~500 ids. `get_thread` is the exception:
`/api/comments/tree` supports up to ~25,000 comments, so `get_thread` clamps to
1-25000 and defaults to 100.

## Rate limits

No published number. Limiting is dynamic and load-based, so keep to ~1-2
requests/second and back off rather than trusting a fixed budget. The client
enforces a 0.5s minimum interval and retries 429 / 422 ("Timeout. Maybe slow
down a bit") up to twice, honoring the `X-RateLimit-Reset` header (capped at
3s). The per-request timeout is 15s, so the worst case stays under the 60s MCP
server timeout. The service has no uptime guarantee.

## CLI

```
python -m tools.reddit posts --subreddit Supplements --limit 10
python -m tools.reddit posts --subreddit Supplements --query parasite
python -m tools.reddit comments --subreddit Supplements --body bloating
python -m tools.reddit post 1ukd3wt
python -m tools.reddit thread 1ukd3wt --max-comments 50
python -m tools.reddit subreddits --subreddit Supplements
python -m tools.reddit check
```

Add `--json` to any subcommand for the raw API payload.

## Library

```python
from tools.reddit import ArcticShiftClient

client = ArcticShiftClient()
thread = client.get_thread("1ukd3wt")
hits = client.search_comments(subreddit="Supplements", body="bloating", limit=25)
posts = client.search_posts(subreddit="Supplements", query="leg cramps", limit=25)
```

All methods return the parsed JSON envelope (`{"data": [...]}` or
`{"data": null, "error": "..."}`). Failures raise `RedditError`.

## Rules

- Follow the sandbox `AGENTS.md`. This is read-only; use the returned post ids
  with `get_thread` to read full discussions rather than constructing reddit
  URLs to fetch.
- Data is public third-party Reddit content; keep provenance (id + permalink +
  created_utc) and do not republish wholesale.
- Never send secrets, internal hostnames, or internal IPs to the archive.

## Files

```
tools/reddit/
  __init__.py     package exports
  client.py       Arctic Shift client (stdlib urllib; no third-party HTTP dep)
  cli.py          argparse CLI
  __main__.py     `python -m tools.reddit`
  server.py       MCP stdio server (registered in kilo.json)
  README.md       this file
```
