# 2026-12-15 - Test coverage fan-out

## What

Fanned out eight parallel subagents to add functional test coverage across
the whole application, on top of the browser-testing standard committed in
`2785767`. Suite went from 81 to 529 collected tests.

## Infrastructure added first (coordinator)

- `conftest.py` (repo root): `collect_ignore` for the non-test modules that
  match `test_*.py` (the external-API management commands and `scripts/`),
  which previously made `make test` fail at collection.
- `config/settings/test.py`: `DJANGO_TEST_DB_NAME` env hook so parallel
  agents (and CI shards) each get an isolated test database.
- Shared factories: `fartemis/companies/tests/factories.py`,
  `fartemis/jobboards/tests/factories.py`,
  `fartemis/social/tests/factories.py`, plus `tests/test_factories.py`
  (smoke test that every factory creates a row).
- `__init__.py` for the new `tests/` packages.

## Fan-out (8 agents, one per domain)

| Domain | Files | Tests |
|---|---|---|
| jobboards data | test_models, test_mappers, test_serializers | 35 |
| jobboards clients | test_clients, test_feed_clients | 51 + 3 xfail |
| jobboards controllers/commands | test_controllers, test_commands | 27 + 2 skip + 3 xfail |
| companies data | test_models, test_mappers, test_graphs | 68 + 1 xfail |
| companies controllers/commands | test_controllers, test_commands | 53 |
| social | test_models (+3 skipped modules) | 25 + 3 skip |
| llms + inherits | test_clients, test_constants, inherits tests | 83 |
| users gaps + config + browser | test_mailcrypto/stalwart/auth_backends/context_processors/management/config_urls, browser test_landing/test_auth | 74 |

## Verification

- `env/bin/python -m pytest -q` -> 518 passed, 4 skipped, 7 xfailed.
- `env/bin/pip check` -> no broken requirements.

## Bugs found (app code left untouched, per rules)

- `jobboards/controllers.py` cannot import: `:15` imports `AnthropicClient`
  from `fartemis.llms.constants` (missing), `:20` imports `FeedClientFactory`
  from `fartemis.jobboards.clients` (missing). `test_controllers.py` skips.
- Bare imports break under pytest: `jobboards/models.py:30`,
  `jobboards/clients.py:10`, `jobboards/controllers.py:239,360`.
- `jobboards/clients.py:391` `ZyteClient.search_jobs` calls a LinkedIn-only
  helper; `JobSource.ZYTE` is missing but referenced at `:497,523,544,560`.
- `jobboards/management/commands/linkedin_jobs.py:257` passes
  `description=` to `FeedSource` (no field); `:218` passes `fetched_at=` to
  `FeedItem` (removed in migration 0003). Controllers are stale vs 0003.
- `companies/mappers.py:360` writes `linkedin_id=None` to a NOT NULL column;
  `companies/graphs.py:13` `GraphState` is not a `TypedDict` (graph cannot
  run); `companies/controllers.py:1724` calls a missing
  `_map_title_to_company_role`; `:113` `create_react_agent` missing `prompt`;
  `_deduplicate_employees` defined twice.

## Known issue: social tests gated on `atproto`

`fartemis.social.clients` imports the `atproto` SDK, which is absent from
`requirements/` and not installed. `atproto` needs `zstandard>=0.24`, but the
pinned `langsmith==0.3.42` (via `langchain<0.4`) needs `zstandard<0.24` - an
unsatisfiable conflict. The social client/controller/command tests are
written and pass once `atproto` is available; they skip until the dependency
is resolved (e.g. by bumping langchain/langsmith). `atproto` was installed
to confirm this, then removed to keep `pip check` clean.

## Left for the operator

- Scratch probe `tmp/agent5_probe.py` (gitignored) from the companies
  controller agent. No file removal performed; remove it if unwanted.
- Lint: the new test files carry style findings (PLR2004 magic values, E501,
  SLF001) consistent with the existing suite; the repo is not ruff-clean.
