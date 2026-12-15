# 2026-12-14 - Browser testing standard (Playwright)

## What

Brought headless browser testing into the repo as a first-class standard,
modeled on the mallow platform's Playwright pipeline, and made it obvious
that we have a standard.

## The mallow pipeline (what we copied)

- `tests/browser/conftest.py` builds the stack per test: a throwaway
  PostgreSQL, the app served in-process on a free port with the external
  provider scripted (deterministic, no spend), and Playwright Chromium.
- Two fixtures: `ui_server` (server + provider transcript) and
  `browser_page` (one fresh page per test; console/page errors fail the
  test).
- `tests/framework/browser.py` holds the scripted provider replies.
- `Makefile: test-browser`; `pyproject` marker `browser:`; Playwright in dev
  deps; tests SKIP when Chromium is absent.
- `docs/browser-testing.md` is the written standard.

## What we built for fartemis (Django)

- `docs/browser-testing.md` - the standard: how to run, how it works, how to
  write a test, and the asset self-containment rule.
- `tests/browser/conftest.py` - `ui_server` (pytest-django `live_server` +
  `transactional_db`, so the server thread sees committed rows) and
  `browser_page` (Chromium, one page per test, same-origin console errors
  and page errors collected).
- `tests/browser/test_smoke.py` - two operator-style tests (home hero,
  contact page). Playwright import is guarded so the module still collects
  and skips when the package is absent.
- `tests/TEST_MANIFEST.md` - the running manifest (new).
- `Makefile` - `make test-browser` target + help line.
- `pyproject.toml` - `browser:` marker.
- `requirements/local.txt` - `playwright==1.65.3`.
- `AGENTS.md` - testing-discipline browser bullet now points at
  `docs/browser-testing.md`.

## Verification

- `env/bin/ruff check tests/browser` - clean.
- `env/bin/python -m pytest tests/browser -v` - 2 passed (Chromium 1255 was
  already cached; installed `playwright==1.65.3` into `env/`).
- Suite with the pre-existing collection errors ignored:
  `env/bin/python -m pytest -q --ignore=fartemis/jobboards/management/commands/test_linkedin_api.py --ignore=fartemis/social/management/commands/test_bluesky.py --ignore=scripts --ignore=tests/test_merge_production_dotenvs_in_dotenv.py`
  - 49 passed.

## Known issues (pre-existing, not touched)

- `make test` cannot collect: pytest's `test_*.py` pattern picks up
  management commands and scripts that hit the network at import
  (`fartemis/jobboards/management/commands/test_linkedin_api.py`,
  `fartemis/social/management/commands/test_bluesky.py`, `scripts/test_*.py`)
  and `tests/test_merge_production_dotenvs_in_dotenv.py` (missing module).
  Worth a `norecursedirs`/`collect_ignore` fix so the standard's green-suite
  gate holds.
- `base.html` loads htmx, Bootstrap, and Google Analytics from CDNs, and the
  contact page loads the Calendly widget. Browser tests ignore non-origin
  console errors until these are vendored under `fartemis/static/vendor/`.

## Parallelism (parity with mallow)

Mallow's suite is parallel: `make test` runs `pytest -n auto` (pytest-xdist)
with an xdist-safe per-worker database. Fartemis was serial. Added parity:

- `requirements/local.txt` - `pytest-xdist==3.8.0`.
- `Makefile` - `PYTEST_WORKERS ?= auto`; `make test` now runs
  `pytest -n $(PYTEST_WORKERS)` (`PYTEST_WORKERS=0` forces serial).
  `make test-browser` stays serial so a failing UI flow reads cleanly.
- pytest-django already suffixes each xdist worker's test database
  (`_gw0`, `_gw1`, ...), so the live server and `transactional_db` work
  per worker with no change.

Verified: `pytest tests/browser -n auto` - 2 passed (10 workers);
full real surface `-n auto` - 62 passed, matching the serial run (62).
