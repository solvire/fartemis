# Fartemis Test Manifest

> Maintained by hand alongside the tests. Update this file whenever tests
> change - AGENTS.md requires it. Run with:
> `make test` (or `env/bin/python -m pytest -v --tb=short`).

## Coverage rule

Everything written must have test coverage. Functional tests run against a
real PostgreSQL (the throwaway database from `config.settings.test`), not
just unit tests. Mocks are only for external HTTP transports (Zyte,
LinkedIn, Bluesky, LLM providers), never for the logic under test.

## Layout

```
tests/
    browser/            # headless Chromium UI tests (needs chromium)
fartemis/<app>/tests/   # per-app functional tests
```

## Manifest

## tests/browser/test_smoke.py -- 2 tests

The landing UI renders for an operator through the real server and
templates, driven by headless Chromium.

| # | Test Name | Description |
|---|---|---|
| 1 | test_home_page_renders_the_hero | The home page serves and the hero heading is visible. |
| 2 | test_contact_page_renders | The contact page serves and its heading is visible. |
