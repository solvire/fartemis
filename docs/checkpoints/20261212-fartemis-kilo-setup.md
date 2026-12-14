# 20261212 - Fartemis resurrect + Kilo setup

Date: 2026-12-12 (wormhole).

## Context

Resurrecting the old job-hunting project "Fartemis" (`dtac_fartemis`), a Django
app with LinkedIn crawlers. The NAS holds the source at
`/media/master-store/Master_Documents/projects/dtac_fartemis/`.

## What was done

1. Read-only survey of `/media/master-store/Master_Documents/projects` to
   identify the job-hunting project. Fartemis was the clear winner: a full
   cookiecutter-django app whose `jobboards` app holds the LinkedIn Selenium
   crawlers (`linkedin_jobs`, `linkedin_geo_finder`, `linkedin_companies`,
   `find_linkedin_profiles`, `lookup_linkedin_profile*`, `research_employees`)
   and a Zyte scraper client (`clients.py`), plus a `FeedItem -> Job`
   pipeline. No other project on the NAS had comparable job-hunting code.
2. Synced the repo to `/home/solvire/Documents/projects/dtac_fartemis/`,
   mirroring the NAS layout (`dtac_fartemis/fartemis/` = repo,
   `dtac_fartemis/fartemis-20260923-2214.sql.gz` = DB dump). Excluded all
   `.env.*` (incl. `.env.live`) and the NAS-only extras (backups tarball,
   design, mp4, extra_source.zip). Source was not modified.
3. Ported the Kilo tooling from the `sandbox` project into the repo root:
   `kilo.json`, `tools/` (tavily + reddit MCP servers + `env.py`), `AGENTS.md`,
   `.vscode/settings.json`, `fartemis.code-workspace`, `.kilo/.gitignore`.
4. Built `.venv` (Python 3.14.4) for the MCP servers with `mcp` and
   `python-dotenv`. Pinned `mcp==1.27.0` after 2.x broke the server API
   (`Server.list_tools` removed).
5. Wrote `HANDOFF.md` and `AGENTS.md` for the project.

## Decisions

- Local folder name kept as `dtac_fartemis` (the NAS project name) with the
  repo nested at `fartemis/`, so re-syncs match path-for-path.
- MCP servers run from a self-contained repo `.venv` rather than referencing
  the sandbox venv.
- The Django app environment (`env/`, Python 3.12) is a separate, later build;
  `.vscode` points at `.venv` for now and should switch to `env/` for app work.

## Open items

See `HANDOFF.md` section 7: provide `.env`, build `env/`, restore/point at a
database, smoke-test the crawlers with `MOCK_DATA=true`.

## Not done / boundaries respected

- No file on the NAS was modified, moved, or deleted.
- No `.env` / `.env.*` was read, copied, or created.
- Nothing was committed to git.
