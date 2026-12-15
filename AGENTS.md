# fartemis - Project Rules (job-hunting agent)

This is the CANONICAL, binding rule surface for the Fartemis project
(`dtac_fartemis/fartemis`, a Django app). Every rule here applies unchanged to
any work touching this repo. `HANDOFF.md` (repo root) is the box/project truth;
if a rule there conflicts with this file, `HANDOFF.md` wins (it is more
specific to the current state).

## Read order at session start

1. `HANDOFF.md` (repo root) - what Fartemis is, its current state, the Kilo
   tooling, credentials, and known issues. Read this first.
2. `AGENTS.md` (this file) - binding rules.
3. `docs/checkpoints/` - chronological decision/build trail (newest last).

## What this project is

Fartemis is a Django (cookiecutter-django) job-hunting platform. The job-search
machinery lives in the `fartemis/jobboards` app (LinkedIn crawlers, a Zyte
scraper client, profile lookups, a feed -> Job processing pipeline), with
supporting apps `companies`, `social` (Bluesky) and `llms`. See `README.md`
and `HANDOFF.md`.

## Absolute rules (do not violate)

- `.env` - READ-ONLY, OPERATOR-OWNED. NEVER write, edit, append, truncate, copy,
  or display any `.env` or `.env.*` file, by hand or via tools
  (Read/Edit/Write/Grep/bash/cat), anywhere in the tree. This includes
  `.env.live` (it exists on the NAS copy; do not open or copy it). Writes are
  the operator's alone; if one is missing or corrupted, STOP and notify the
  operator - never recreate or repair it. The ONLY sanctioned reader is
  `tools/env.py::load_env()`, which loads the repo-root `.env` into
  `os.environ` at process start; it is read-only and never writes. Application
  code then reads `os.environ`; nothing prints values. Agents still must not
  open, cat, grep, edit, or copy `.env` directly - call the loader to read.
- No destructive / schema / DB ops. No `migrate`, `flush`, `dbshell`,
  `runserver`, `makemigrations`, or `pytest` against any real database; no raw
  DROP/TRUNCATE/DELETE/ALTER. Reads and normal idempotent data sync/backfill
  are fine.
- NO FILE REMOVAL. NEVER run `rm`, `rm -rf`, `unlink`, `shred`, `dd`,
  `wipefs`, `mkfs`, or any destructive filesystem command. If a file or
  directory needs removing, list it for the operator and let them remove it.
- Git safety. NEVER commit, stage, amend, push, or rebase unless the operator
  EXPLICITLY asks. Leave the tree dirty by default. `origin` is
  `git@github.com:solvire/fartemis.git` (SSH) - do not fetch/push it without an
  explicit go.
- NO REMOTE OS ACCESS / NETWORK PROBING. Do not SSH, rsync/scp into, log on to,
  port-scan, or otherwise enumerate any host's operating system outside this
  firewall. This is NOT a ban on reading public web pages - see the next rule.
- WEB FETCHING VIA TAVILY IS ALLOWED. Search with the `tavily_search` tool,
  vet the returned URLs, then `tavily_extract` only those URLs (or URLs the
  operator hands over). Never construct or guess URLs to hit a host. Never send
  secrets, `.env` contents, key material, internal hostnames, or internal IPs
  in a query or fetch.
- NO PRIVATE-KEY USE OUTSIDE THE FIREWALL. NEVER use the operator's private SSH
  keys or agent to authenticate to any host outside this firewall.

## Live-crawler safety (LinkedIn / Zyte)

The crawler management commands log in to LinkedIn and scrape live pages
(`linkedin_jobs`, `linkedin_companies`, `linkedin_geo_finder`,
`find_linkedin_profiles`, `lookup_linkedin_profile`, `research_employees`).
They use real credentials, hit an external service, and are rate-sensitive.

- Treat any command that authenticates to or scrapes LinkedIn (or any external
  site) as a live action: confirm with the operator before running it, and keep
  volume low.
- Never hard-code or print credentials; they come from `os.environ` only.
- Prefer `MOCK_DATA=true` and the `_zyte`/mock paths for local development.

## Always ask before

- Any destructive filesystem op, or wiping/formatting a device.
- Schema/DB changes of any kind, including `makemigrations`/`migrate`.
- Starting/stopping/restarting any service or systemd unit.
- Committing or pushing git (only when explicitly asked).
- Writing or editing `.env`. This is operator-only: agents must never write or
  modify `.env` under any circumstance, approval or not. Reading via the
  sanctioned `tools/env.py::load_env()` is normal operation, not a change.
- Running the live crawlers against LinkedIn/Zyte (see above).
- Installing system packages beyond what is already present.

## Session discipline

- NO FILE REMOVAL (see Absolute rules). List files for the operator.
- Temp files go in `./tmp/` (repo-local), never `/tmp/`.
- Docs are ASCII only. NO non-ASCII characters, anywhere (not just docs).
  Verify any file you write with `grep -nP '[^\x00-\x7F]' <file>`.
  Mermaid for diagrams, never ASCII art.
- Everything is to be non-AI: no AI-flavored prose, emoji, or AI-assistant
  voice. Write plainly, like a human engineer's notes.
- Session checkpoint before ending non-trivial work:
  `docs/checkpoints/<YYYYMMDD>-<slug>.md` (append; never overwrite).
- Imports at module top unless a documented bootstrap/circular reason.
- Internal-tooling-first: use operations/MCP/CLI, not one-off scripts.
- Prefer the `workdir` parameter over `cd <dir> && <cmd>`; do not background
  with `&` (use the background_process tool).
- Do not use the shell for file operations (use Read/Edit/Write/Glob/Grep).

## Testing discipline (applies to ALL agents)

Everything written must have test coverage. This is a hard gate, not a
nice-to-have: no new module, function, management command, crawler, parser,
pipeline step, template, or JS behavior lands without a test that exercises
it. "It works on my machine" is not coverage. If you cannot test a change,
say so and stop - do not ship it untested.

- Functional tests against a real PostgreSQL, not just unit tests. The test
  surface is the operations layer: management commands, the feed -> Job
  pipeline, crawler parsing, profile lookups. Create real rows, call the
  code, assert on state. The database is the throwaway one Django builds
  from `config.settings.test` (the `--ds` in `pyproject.toml`); never the
  dev or live database.
- Mocks are only for external HTTP transports (Zyte, LinkedIn, Bluesky, LLM
  providers). Never mock the logic under test. Prefer `MOCK_DATA=true` and
  the `_zyte`/mock paths.
- Browser/UI tests are first-class. Drive the real UX headless (Playwright
  Chromium) the way an operator does, and assert on what the operator sees
  (real classes/roles), not internal state - a broken UI fails a test, not
  an operator's patience. The standard lives in `docs/browser-testing.md`:
  `live_server` + `transactional_db`, one fresh page per test, our own
  console/page errors fail the test. Browser tests SKIP when Chromium is
  absent so the plain suite stays green. Run them with `make test-browser`.
- Red-green-refactor: write the test first (skip it), implement, unskip, run
  the full suite. New test domains go in `tests/<domain>/`; shared fixtures
  live in `tests/framework/`.
- Update `tests/TEST_MANIFEST.md` whenever tests change.
- Run: `make test` (pytest, parallel via pytest-xdist; `PYTEST_WORKERS=0`
  forces a serial run) or `env/bin/python -m pytest -v --tb=short`.
  Single domain: `env/bin/python -m pytest fartemis/jobboards/tests -v`.
- A change is not done until the suite is green. Report the exact command
  you ran and its result.

## Agent tooling (this repo)

This repo carries the same Kilo tooling as the `sandbox` project:

- `kilo.json` - registers the `tavily` and `reddit` MCP servers and the
  permission rules above.
- `tools/` - the MCP servers and their shared `.env` bootstrap:
  - `tools/env.py` - the single sanctioned `.env` reader.
  - `tools/tavily/` - `tavily_search`, `tavily_extract` (web research).
  - `tools/reddit/` - `reddit_search_posts`, `reddit_search_comments`,
    `reddit_get_post`, `reddit_get_thread` (historical Reddit via Arctic Shift).
- `.venv/` - the Python environment that runs the MCP servers (see HANDOFF).

## Tavily web research

Agents do web research with the `tavily_search` / `tavily_extract` tools (MCP
server `tavily`), not a headless browser. The API key `TAVILY_API_KEY` is read
from `os.environ`; the server bootstraps the repo-root `.env` first via
`tools.env.load_env()`. Inspect loaded key names with
`python -m tools.env show`. If a call reports the key missing, confirm it is
set in `.env`; do not read or display `.env` directly.

- Workflow: search with `tavily_search`, vet the URLs, then `tavily_extract`
  only the vetted ones.
- Never send secrets, `.env` contents, key material, internal hostnames, or
  internal IPs to Tavily.

## Reddit archive tool

Agents read historical Reddit through the `reddit` MCP server (Arctic Shift
archive), not reddit.com directly. No credentials; read-only. Keyword search is
scoped (needs a subreddit or author). Keep provenance (id + permalink +
created_utc) and do not republish third-party content wholesale. Respect the
archive: ~1-2 req/s.
