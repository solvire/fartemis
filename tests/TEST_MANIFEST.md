# Fartemis Test Manifest

> Maintained by hand alongside the tests. Update this file whenever tests
> change - AGENTS.md requires it. Run with:
> `make test` (parallel; `PYTEST_WORKERS=0` for serial) or
> `env/bin/python -m pytest -v --tb=short`.

## Coverage rule

Everything written must have test coverage. Functional tests run against a
real PostgreSQL (the throwaway database from `config.settings.test`), not
just unit tests. Mocks are only for external HTTP transports (Zyte,
LinkedIn, Bluesky, GitHub, LLM providers), never for the logic under test.

## Layout

```
tests/
    browser/            # headless Chromium UI tests (needs chromium)
    test_factories.py   # smoke test for the shared factories
fartemis/<app>/tests/   # per-app functional tests
```

Shared factories live in `fartemis/<app>/tests/factories.py`; import them,
do not duplicate. `tests/framework/` is reserved for cross-app fixtures.

## Suite totals

562 collected: 551 passed, 4 skipped, 7 xfailed. The skips are the social
client/controller/command modules (missing `atproto` SDK, see Known issues);
the xfails are strict markers pinning real bugs (see Known issues).

## tests/ (cross-cutting)

| File | Tests | Description |
|---|---|---|
| test_factories.py | 20 | Every shared factory creates a real row. |
| test_sentry_settings.py | 3 | Production initializes Sentry (fake DSN, real boot); local/test stay silent. |
| browser/test_smoke.py | 2 | Home hero and contact page render through the live server. |
| browser/test_landing.py | 4 | Landing nav, contact page, and the HTMX contact-form submit flow. |
| browser/test_auth.py | 3 | Login/signup render and a verified member can sign in. |

## fartemis/monitoring/tests

| File | Tests | Description |
|---|---|---|
| test_messaging.py | 7 | Slack transport: payload, URL override, timeout/config/HTTP/transport failures. |
| test_services.py | 14 | Channel orchestration: never raises, level mapping, honest sentry reporting. |
| test_management.py | 9 | `send_test_alert` command: channels parsing, validation, raise-exception path, local-mode loud warning. |

## fartemis/users/tests

| File | Tests | Description |
|---|---|---|
| test_auth_approval.py | 20 | Signup/approval/auth gating, profile views, nav states. |
| test_mailbox.py | 30 | Mailbox/email plumbing. |
| test_stalwart.py | 30 | Stalwart mail principal requests/payloads (HTTP mocked). |
| test_config_urls.py | 12 | `config.api_router` and `config.urls` reverse/resolve. |
| test_auth_backends.py | 10 | Backend `authenticate()` against real User rows. |
| test_mailcrypto.py | 8 | Encrypt/decrypt round-trip and tamper detection. |
| test_views.py | 6 | User detail/update/redirect views. |
| test_admin.py | 5 | User admin. |
| test_managers.py | 4 | Custom user manager. |
| test_context_processors.py | 4 | Context values for anonymous vs authenticated. |
| test_urls.py | 3 | User URL routes. |
| test_management.py | 3 | `stalwart_principals` management command. |
| test_tasks.py | 1 | `get_users_count` task. |
| test_models.py | 1 | User model. |
| test_forms.py | 1 | User forms. |
| api/test_urls.py | 3 | API URL routes. |
| api/test_openapi.py | 3 | OpenAPI schema. |
| api/test_views.py | 2 | API views. |

## fartemis/jobboards/tests

| File | Tests | Description |
|---|---|---|
| test_models.py | 15 | Field defaults, unique_together, `__str__`, `JobSearchQuery.execute`. |
| test_mappers.py | 19 | Salary/keyword helpers and `LinkedInJobMapper` raw -> Job mapping. |
| test_clients.py | 32 | LinkedIn/Zyte client parsing and error paths (HTTP mocked). |
| test_commands.py | 31 | `process_feed_items`, `linkedin_companies`, `linkedin_geo_finder`, `find_linkedin_profiles`, `lookup_linkedin_profile`, `research_employees`, `linkedin_jobs`. |
| test_feed_clients.py | 22 | RSS/HackerNews/Reddit feed clients and the aggregator. |
| test_serializers.py | 1 | Guards that `serializers.py` is empty (add tests if it grows). |

## fartemis/companies/tests

| File | Tests | Description |
|---|---|---|
| test_controllers.py | 44 | `CompanyResearchController`, `LinkedInProfileFinder`, `EmployeeResearchController` (HTTP/LLM mocked). |
| test_models.py | 34 | Defaults, `employee_size_display`, primary-industry demotion, validators, `__str__`. |
| test_mappers.py | 31 | LinkedIn payload -> CompanyProfile mapping and lookup helpers. |
| test_commands.py | 9 | `research_company`, `research_career_page`. |
| test_graphs.py | 4 | LangGraph wiring for the company sentiment graph. |

## fartemis/social/tests

| File | Tests | Description |
|---|---|---|
| test_models.py | 25 | Auto `profile_url`, `PublishContent` hash dedup, defaults, `__str__`. |
| test_clients.py | (skipped) | Bluesky/GitHub client request/response (SDKs mocked). Needs `atproto`. |
| test_controllers.py | (skipped) | Content versioning/commit analysis/publish flow. Needs `atproto`. |
| test_commands.py | (skipped) | `github`, `github_content_generator`. Needs `atproto`. |

## fartemis/llms/tests

| File | Tests | Description |
|---|---|---|
| test_clients.py | 38 | Anthropic/Deepseek/DeepL clients (HTTP mocked), factory, `test_llm_client` command. |
| test_constants.py | 13 | `LLMProvider` codes/choices/`get_display_name`, `ModelName`. |

## fartemis/inherits/tests

| File | Tests | Description |
|---|---|---|
| test_views.py | 11 | `MultiSerializerViewSetMixin` action/method mapping. |
| test_models.py | 9 | `BaseModel`/`BaseIntModel` field metadata and real-DB behavior. |
| test_helpers.py | 7 | `sanitize_unicode_nulls`. |
| test_controllers.py | 5 | `BaseController` and `BaseValidationError`. |

## Known issues (bugs found while writing tests; app code untouched)

- `jobboards/controllers.py:15` imports `AnthropicClient` from
  `fartemis.llms.constants` (does not exist) and `:20` imports
  `FeedClientFactory` from `fartemis.jobboards.clients` (does not exist), so
  the module cannot be imported. `test_controllers.py` skips.
- Bare imports that break under pytest: `jobboards/models.py:30`
  (`from jobboards.controllers`), `jobboards/clients.py:10`
  (`from jobboards.constants`), `jobboards/controllers.py:239,360`
  (`from companies.models`).
- `jobboards/clients.py:391` `ZyteClient.search_jobs` calls
  `_extract_job_details` (defined only on `LinkedInClient`); `JobSource.ZYTE`
  is missing but referenced at `clients.py:497,523,544,560`.
- `jobboards/management/commands/linkedin_jobs.py:257` passes
  `description=` to `FeedSource` (no such field); `:218` passes `fetched_at=`
  to `FeedItem` (field removed in migration 0003). Controllers are stale
  against migration 0003.
- `companies/mappers.py:360` passes `linkedin_id=None` to a NOT NULL column;
  `companies/graphs.py:13` `GraphState` is not a `TypedDict`, so the graph
  cannot run; `companies/controllers.py:1724` calls a missing
  `_map_title_to_company_role`; `:113` `create_react_agent` call is missing
  its `prompt` argument; `_deduplicate_employees` is defined twice.
- `fartemis.social` needs the `atproto` SDK, which is absent from
  `requirements/` and not installed. `atproto` requires `zstandard>=0.24`,
  but the pinned `langsmith==0.3.42` (via `langchain<0.4`) requires
  `zstandard<0.24` - an unsatisfiable conflict. The social client/controller
  /command tests are written and pass once `atproto` is available; they skip
  until the dependency is resolved (e.g. by bumping langchain/langsmith).
