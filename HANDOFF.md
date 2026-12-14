# HANDOFF - Fartemis (job-hunting agent) and how to work in this project

Written: 2026-12-12, on wormhole, while resurrecting the project.
This is the current-state summary and the first thing to read when you land in
this repo.

Read order on arrival:
1. `HANDOFF.md` (this file) - what Fartemis is, its state, the Kilo tooling,
   credentials, and known issues.
2. `AGENTS.md` - the CANONICAL, binding rule surface (auto-loaded).
3. `docs/checkpoints/` - chronological decision/build trail (newest last).

If this file and a checkpoint disagree, trust the NEWER checkpoint. This file
is the rolled-up current state.

---

## 0. TL;DR

- **Fartemis** is a Django (cookiecutter-django) job-hunting platform. The
  job-search machinery is the `fartemis/jobboards` app: LinkedIn crawlers
  (Selenium), a Zyte scraper client, LinkedIn profile lookups, and a
  feed -> Job processing pipeline. Supporting apps: `companies`, `social`
  (Bluesky), `llms`.
- This local copy was synced from the NAS on 2026-12-12:
  source `/media/master-store/Master_Documents/projects/dtac_fartemis/`
  -> local `/home/solvire/Documents/projects/dtac_fartemis/`. Layout mirrors
  the NAS so a re-sync is a straight path-for-path match:
  - `dtac_fartemis/fartemis/`          - this git repo.
  - `dtac_fartemis/fartemis-20260923-2214.sql.gz` - a Postgres dump (NOT
    restored; it is just a file sitting next to the repo).
- The repo is a real git repo: branch `master`, HEAD `ec67630`, origin
  `git@github.com:solvire/fartemis.git` (SSH). Nothing was committed here.
- The Kilo tooling from the `sandbox` project was ported in: `kilo.json`,
  `tools/` (tavily + reddit MCP servers), `AGENTS.md`, `.vscode/settings.json`,
  `fartemis.code-workspace`, and a local `.venv` to run the MCP servers.
- **Done since**: app env `env/` built (Django 6.0.11), `.env` provided by the
  operator, local DB is the **host Postgres cluster** (db `fartemis`, prod data
  loaded), and the app is **live at dtac.io** via ArgoCD GitOps. See section 7.

---

## 1. What the app does (job-hunting machinery)

All under `fartemis/jobboards/`:

Management commands (`fartemis/jobboards/management/commands/`):
- `linkedin_jobs.py` - the main crawler. Selenium: logs in to LinkedIn,
  paginates job search, scrolls, extracts title/company/location, then opens
  each job page and stores the description HTML as a `FeedItem`. Usage:
  `./manage.py linkedin_jobs --keywords "Python Engineer" --location "Raleigh, NC" --levels=4,5 --limit=10 --verbose`
- `linkedin_geo_finder.py` - scrapes LinkedIn to resolve a location to its
  `geoId` (used with `--geo-id`).
- `linkedin_companies.py` - company-oriented crawl.
- `linkedin_jobs_depricated.py` - older variant, kept for reference.
- `find_linkedin_profiles.py`, `lookup_linkedin_profile.py`,
  `lookup_linkedin_profile_zyte.py`, `research_employees.py` - people lookups.
- `process_feed_items.py` - turns raw `FeedItem` rows into `Job` records.
- `test_linkedin_api.py` - API smoke test.

Supporting modules:
- `clients.py` - `LinkedInClient`, `ZyteClient`, `JobBoardClientFactory`.
  Zyte is the anti-bot scraping path (`https://api.zyte.com/v1/extract`).
- `feed_clients.py`, `mappers.py`, `controllers.py`, `models.py`,
  `constants.py`.

Related apps:
- `fartemis/companies/` - company profiles; command
  `management/commands/research_career_page.py`.
- `fartemis/social/` - Bluesky (`management/commands/test_bluesky.py`).
- `fartemis/llms/` - LLM helpers.
- `scripts/` - `zyte_linkedin_user_search.py`, `test_linkedin_jobs.py`,
  `langchain_company_research*.py`, `nlp_case_study/`.

---

## 2. The Kilo tooling in this repo (what was ported)

Ported from `/home/solvire/Documents/projects/sandbox` on 2026-12-12 so Kilo
Code has the same tools and instruction sets here:

| Path | What it is |
|---|---|
| `AGENTS.md` | Binding rule surface (auto-loaded). |
| `kilo.json` | Registers the `tavily` + `reddit` MCP servers and permissions. |
| `tools/env.py` | The single sanctioned `.env` reader (`load_env`). |
| `tools/tavily/` | `tavily_search`, `tavily_extract` MCP tools + CLI. |
| `tools/reddit/` | `reddit_*` MCP tools (Arctic Shift) + CLI. |
| `.venv/` | Python 3.14 env that runs the MCP servers. |
| `.vscode/settings.json` | Points the interpreter at `${workspaceFolder}/.venv`. |
| `fartemis.code-workspace` | VS Code workspace for this repo. |
| `.kilo/.gitignore` | Kilo local-state ignores. |

### The MCP servers

`kilo.json` runs both servers with this repo's `.venv`:
- tavily: `.venv/bin/python tools/tavily/server.py`
- reddit: `.venv/bin/python tools/reddit/server.py`

Both are stdlib-HTTP + the `mcp` package. The `.venv` was created with system
Python 3.14.4 and has:
- `mcp==1.27.0` (PINNED - see gotcha below)
- `python-dotenv`

`TAVILY_API_KEY` is read from `os.environ`; the server calls
`tools.env.load_env()` first, which loads the repo-root `.env`. There is no
`.env` in this local copy yet (see section 7), so `tavily_search` will report
the key missing until the operator provides one. The reddit tools need no key.

Check the tooling:
```
.venv/bin/python -c "import tools.tavily.server, tools.reddit.server; print('ok')"
.venv/bin/python -m tools.env show            # key NAMES in .env + set/unset
.venv/bin/python -m tools.tavily check        # after a key exists
```

---

## 3. Running the app (environment to build)

The Django app is NOT yet runnable here; its environment does not exist.

- Python: `.python-version` says **3.12**; `pyproject.toml` targets py312;
  the old `README.md` says python3.11. Use **3.12**.
- App env: the README convention is a venv named `env/` (already in
  `.gitignore`). Build it and install `requirements/local.txt`.
- Settings: `config/settings/` (`base.py`, `local.py`, `production.py`,
  `test.py`). `manage.py` loads `.env` via django-environ and appends
  `fartemis/` to `sys.path`.
- Database: the **host Postgres cluster** (the same instance that serves
  `insignia` / `kidecon`), db `fartemis`, owner `fartemis`. Production data was
  pulled into it (see `docs/checkpoints/`). `.env` `DATABASE_URL` points at
  `127.0.0.1:5432`. The dump `dtac_fartemis/fartemis-20260923-2214.sql.gz` is a
  stale schema-only copy and is not used.
- Config the app expects in `.env` (from `config/settings/base.py`): see
  section 4.

### VS Code interpreter note
`.vscode/settings.json` currently points at `.venv` (the Kilo tooling env).
Once the Django `env/` is built, switch the workspace interpreter to
`env/bin/python` for app work; `.venv` is only for the MCP servers.

---

## 4. Credentials and integrations (from `config/settings/base.py`)

These are read from the environment / `.env` (all default to None). The
operator owns `.env`; agents never touch it.

- LinkedIn (crawler login + API): `LINKEDIN_USERNAME`, `LINKEDIN_PASSWORD`,
  `LINKEDIN_CLIENT_KEY`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_API_BASE_URL`.
- Zyte: `ZYTE_API_KEY`.
- Tavily: `TAVILY_API_KEY`.
- LLMs: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`,
  `CLAUDE_MODEL*`, `DEEPSEEK_MODEL*`.
- LangSmith/LangChain: `LANGSMITH_*`, `LANGCHAIN_*`.
- Bluesky: `BLUESKY_USERNAME`, `BLUESKY_PASSWORD`, `BLUESKY_BASE_URL`.
- GitHub: `GITHUB_ACCESS_TOKEN`, `GITHUB_REPO_OWNER`, `GITHUB_REPO_NAME`.
- Email: `EMAIL_HOST*`, `EMAIL_DEFAULT_FROM`.
- Misc: `MOCK_DATA` (bool, defaults False - use `MOCK_DATA=true` for local
  development), `REDIS_URL`, `SENTRY_DSN`, `DJANGO_SETTINGS_MODULE`.

The NAS copy has a `.env.live` - it was deliberately NOT copied here and must
not be opened or copied (AGENTS.md).

---

## 5. Known issues / gotchas

1. **mcp version trap.** `pip install mcp` today pulls 2.x, whose API removed
   `Server.list_tools()` etc., which the ported `tools/*/server.py` use. The
   `.venv` is pinned to `mcp==1.27.0` (matching sandbox). Do NOT upgrade `mcp`
   without porting the servers. Symptom of a bad upgrade:
   `AttributeError: 'Server' object has no attribute 'list_tools'`.
2. **DB dump is a file, not a database.** `fartemis-20260923-2214.sql.gz`
   (16 KB) is the gzipped SQL; it is not restored and not running anywhere.
3. **No `.env` locally.** The operator must provide one before the app or
   `tavily_search` work. Never create or repair `.env` as an agent.
4. **Selenium selectors are best-effort.** `linkedin_jobs.py` marks several
   selectors "NEEDS VERIFICATION" (`section.jobs-description`,
   `a.job-details-skill-button`). LinkedIn markup drifts; expect to fix these
   when crawling resumes.
5. **Live crawlers hit external services with real creds.** Rate-sensitive and
   account-risky. Confirm before running; prefer `MOCK_DATA=true` locally.
6. **git remote is GitHub over SSH.** Do not fetch/push without an explicit go
   (outside-firewall key rule, AGENTS.md).
7. **NAS is read-only for us.** The sync was a copy FROM the NAS; nothing on
   the NAS was modified, moved, or deleted. `.env.live` was excluded.
8. **`.env` must never bake into the image.** `config/wsgi.py` does
   `env.read_env(..., overwrite=True)`, so a `.env` in the build context
   clobbers `DJANGO_SETTINGS_MODULE` and every secret with local values. This
   broke the `0.1.2` deploy (loaded local settings -> `debug_toolbar` missing ->
   crash-loop). `.dockerignore` excludes `.env*` and `env/`; do not remove those
   lines. See `deploy/README.md`.

---

## 6. Provenance

| Item | Source | Notes |
|---|---|---|
| Repo + `.git` | rsync from NAS `dtac_fartemis/fartemis/` | 705 files, history intact |
| DB dump | copied from NAS `dtac_fartemis/` | `fartemis-20260923-2214.sql.gz` |
| `tools/`, `AGENTS.md`, `kilo.json`, `.vscode`, workspace | ported from `sandbox` | adapted for this repo |
| `.venv` | built here (Python 3.14.4) | `mcp==1.27.0`, `python-dotenv` |

Excluded from the sync on purpose: all `.env.*` (incl. `.env.live`), plus the
NAS-only extras `backups/` (an 85 MB tarball), `design/`, `extra_source.zip`,
`loom_video_ai_strategy.mp4`. Copy them only if you need them.

---

## 7. Remaining setup checklist

1. [x] **`.env`** provided by the operator (local dev, `config.settings.local`).
2. [x] **App env** `env/` built: Django 6.0.11, psycopg[c] 3.2.13.
3. [x] **Database**: host Postgres cluster, db `fartemis`, prod data loaded.
4. [x] **VS Code interpreter** set to `env/bin/python`.
5. [ ] **Smoke-test the crawlers** with `MOCK_DATA=true`, then a low-volume
       real run (operator-approved).
6. [ ] Confirm `tavily_search` / `reddit_*` MCP tools load in Kilo for this
       repo.
7. [x] **Deploy**: live at `dtac.io` via ArgoCD GitOps (`deploy/README.md`).

Each item is its own step; do not start one without operator approval.

---

## 8. Docs index

- `AGENTS.md` - rules (canonical).
- `HANDOFF.md` (this file) - current state + read-first guide.
- `docs/checkpoints/` - build/decision trail. First entry:
  `20261212-fartemis-kilo-setup.md`.
- `docs/` - the app's own Sphinx docs (`docs/business/`, `docs/design/`,
  `docs/research/`).
- `README.md` - the original cookiecutter-django + project readme.
