# Tavily wrapper

Web search and page extraction through the Tavily API, so agents do not need a
headless browser to research the web. Two surfaces point at the same client:

- **MCP server** (`server.py`): Kilo agents get `tavily_search` and
  `tavily_extract` as native tools. Registered in `kilo.json`.
- **CLI** (`python -m tools.tavily`): for shell use and debugging.

## API key

The wrapper reads `TAVILY_API_KEY` from `os.environ`. Both surfaces call the
shared bootstrap `tools.env.load_env()` first, which copies the repo-root
`.env` into the environment (mirrors the insignia `setup_django` convention).
The client itself never reads `.env`; only `tools/env.py` does.

```
python -m tools.env show         # list key NAMES in .env + set/unset (no values)
python -m tools.tavily check     # confirms the key works
python -m tools.env run --allow-secrets -- python -m tools.tavily check   # load .env, then run a command
```

A real environment variable still wins over `.env` (`override=False`), so
per-run overrides like `TAVILY_API_KEY=... python -m tools.tavily check` work.

## CLI

```
python -m tools.tavily search "postgres 18 release notes" --max-results 5
python -m tools.tavily search "nvda earnings" --topic news --days 7 --answer
python -m tools.tavily extract https://example.com https://example.org
python -m tools.tavily check
```

Add `--json` to any subcommand for the raw API payload.

## MCP tools (what agents call)

- `tavily_search` - query: `query` (required), `max_results`, `search_depth`,
  `topic`, `include_answer`, `include_raw_content`, `include_domains`,
  `exclude_domains`. Returns ranked `results` with title/url/content/score.
- `tavily_extract` - query: `urls` (required list), `extract_depth`. Returns
  `results` with `raw_content` per URL.

## Library

```python
from tools.tavily import TavilyClient

client = TavilyClient.from_env()
hits = client.search("option skew next-day returns", max_results=5)
page = client.extract(["https://example.com"])
```

## Rules

- Follow the sandbox `AGENTS.md`: search first, vet the returned URLs, then
  extract only URLs that came from a search or that the operator provided. Do
  not construct or guess URLs to hit a host.
- Never put secrets, `.env` contents, key material, internal hostnames, or
  internal IPs into a query or URL sent to Tavily.

## Files

```
tools/tavily/
  __init__.py     package exports
  client.py       Tavily API client (stdlib urllib; no third-party HTTP dep)
  cli.py          argparse CLI
  __main__.py     `python -m tools.tavily`
  server.py       MCP stdio server (registered in kilo.json)
  README.md       this file
```
